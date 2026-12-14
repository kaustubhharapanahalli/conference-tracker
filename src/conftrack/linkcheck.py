"""Check website candidates and write the ones that work into venues (card #5).

``find-sites`` proposes links from ccf-deadlines and Wikidata. Those sources go
stale: domains lapse, a series moves, a parked page still answers 200. So a
link reaches a venue file only if it

1. was a *strong* candidate (names agree, see :mod:`conftrack.sites`),
2. is allowed by the site's ``robots.txt`` for our user agent,
3. loads with a status below 400, and
4. mentions the venue, by acronym or by name, on the page it loads.

Each written link carries ``source_url`` (the ccf-deadlines file or Wikidata
item it came from) and ``verified`` (the date it passed the check). Links
already in a venue are never replaced: a disagreement is reported instead.

The fetcher is a plain callable, so tests run offline with canned pages and the
real run uses :func:`http_fetcher`.
"""

from __future__ import annotations

import copy
import html
import http.client
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from conftrack.sites import acronym_key, normalize_name

USER_AGENT = "conftrack-research/0.1"
"""Generic, personal-data-free agent name sent with every request."""

CCFDDL_BLOB = "https://github.com/ccfddl/ccf-deadlines/blob/main/"
_MAX_BYTES = 1_000_000
_PARKED = re.compile(r"ww\d+\.")  # parking services answer lapsed domains on ww1., ww16., ...


@dataclass(frozen=True)
class Page:
    """What a fetch returned: HTTP status, the URL after redirects, and body text."""

    status: int
    final_url: str
    text: str


Fetcher = Callable[[str], Page]
"""Fetch a URL. Returns a :class:`Page` for any HTTP answer; raises ``OSError`` if the host cannot be reached."""


@dataclass(frozen=True)
class LinkCheck:
    """The outcome of checking one URL.

    ``status`` is one of ``ok``, ``no-mention``, ``parked`` (redirected to a
    domain-parking host such as ``ww16.``), ``http-error``, ``unreachable`` or
    ``disallowed``.
    """

    url: str
    status: str
    http: int | None = None
    final_url: str | None = None


def http_fetcher(timeout: float = 15.0) -> Fetcher:
    """Return a fetcher that uses urllib with :data:`USER_AGENT` and a timeout.

    Error statuses (404, 500, ...) come back as a :class:`Page`, not an
    exception, so they are reported with their code. Bodies are capped at 1 MB.
    """

    def fetch(url: str) -> Page:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read(_MAX_BYTES)
                charset = r.headers.get_content_charset() or "utf-8"
                return Page(r.status, r.geturl(), body.decode(charset, errors="replace"))
        except urllib.error.HTTPError as e:
            return Page(e.code, url, "")
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise OSError(str(e)) from e
        except http.client.HTTPException as e:  # e.g. IncompleteRead: a reply cut off mid-body
            raise OSError(f"{type(e).__name__}: {e}") from e

    return fetch


def _robots_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/robots.txt"


def _robots(url: str, fetch: Fetcher) -> RobotFileParser | None:
    """Fetch and parse robots.txt; ``None`` means "no rules" (missing or unreachable)."""
    try:
        page = fetch(_robots_url(url))
    except OSError:
        return None
    rp = RobotFileParser()
    if page.status in (401, 403):
        rp.disallow_all = True
    elif page.status >= 400:
        return None
    else:
        rp.parse(page.text.splitlines())
    return rp


def _tokens(text: str) -> list[str]:
    """Upper-case word keys of a page: tags stripped, entities decoded, punctuation inside words dropped."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    out = []
    for raw in re.split(r"[\s/(),:;|\[\]{}<>\"']+", text):
        key = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
        key = re.sub(r"(19|20)\d\d$", "", key) or key  # "ESPD2026" -> "ESPD"
        if key:
            out.append(key)
    return out


def mentions(text: str, names: list[str]) -> bool:
    """Whether a page names the venue.

    A name matches if its acronym key equals one to three adjacent words of
    the page (so "S&P" matches "SP" and "USENIX Security" matches
    "USENIX-Security"), or if the venue's normalized full name appears in the
    page's normalized text.

    Examples:
        >>> mentions("<h1>IEEE S&amp;P 2026</h1>", ["SP"])
        True
        >>> mentions("Space exploration", ["SP"])
        False
    """
    toks = _tokens(text)
    grams = {"".join(toks[i : i + n]) for n in (1, 2, 3) for i in range(len(toks) - n + 1)}
    flat = f" {normalize_name(html.unescape(re.sub(r'<[^>]+>', ' ', text)))} "
    for name in names:
        if not name:
            continue
        if acronym_key(name) in grams:
            return True
        norm = normalize_name(name)
        if len(norm.split()) >= 3 and f" {norm} " in flat:
            return True
    return False


_FETCH_ROBOTS: Any = object()


def check_url(
    url: str, names: list[str], fetch: Fetcher, robots: RobotFileParser | None = _FETCH_ROBOTS, agent: str = USER_AGENT
) -> LinkCheck:
    """Check one URL: robots.txt first, then the page itself.

    Args:
        url: The link to check.
        names: Acronym and full name of the venue the page should mention.
        fetch: A :data:`Fetcher`.
        robots: Pre-fetched robots rules for the host; fetched here when omitted.
        agent: User agent the robots rules are read for.

    Returns:
        A :class:`LinkCheck`. A disallowed page is never fetched.
    """
    rp = _robots(url, fetch) if robots is _FETCH_ROBOTS else robots
    if rp is not None and not rp.can_fetch(agent, url):
        return LinkCheck(url, "disallowed")
    try:
        page = fetch(url)
    except OSError:
        return LinkCheck(url, "unreachable")
    if page.status >= 400:
        return LinkCheck(url, "http-error", page.status, page.final_url)
    if _PARKED.match(urlsplit(page.final_url).netloc.lower()):
        return LinkCheck(url, "parked", page.status, page.final_url)
    status = "ok" if mentions(page.text, names) else "no-mention"
    return LinkCheck(url, status, page.status, page.final_url)


def check_candidates(
    candidates: dict[str, list[dict[str, Any]]],
    venues: list[dict[str, Any]],
    fetch: Fetcher,
    workers: int = 1,
    delay: float = 0.0,
) -> dict[str, list[dict[str, Any]]]:
    """Check every distinct strong candidate URL; weak ones are never requested.

    Requests to one host run one at a time, ``delay`` seconds apart, and
    ``robots.txt`` is read once per host. Different hosts run on up to
    ``workers`` threads.

    Args:
        candidates: The ``venues`` mapping of a ``find-sites`` output.
        venues: Venue records, for the names a page must mention.
        fetch: A :data:`Fetcher`.
        workers: Hosts checked in parallel.
        delay: Seconds between two requests to the same host.

    Returns:
        ``{venue_id: [{url, status, http, final_url}, ...]}`` sorted by venue
        and URL, so the same inputs and pages give the same result.
    """
    by_id = {v["id"]: v for v in venues}
    jobs: dict[str, list[tuple[str, str, list[str]]]] = {}
    for vid in sorted(candidates):
        v = by_id.get(vid, {})
        names = [n for n in (v.get("acronym"), v.get("name")) if n]
        for url in sorted({c["url"] for c in candidates[vid] if c.get("strength") == "strong"}):
            jobs.setdefault(urlsplit(url).netloc.lower(), []).append((vid, url, names))

    def run_host(items: list[tuple[str, str, list[str]]]) -> list[tuple[str, LinkCheck]]:
        rp = _robots(items[0][1], fetch)
        out = []
        for i, (vid, url, names) in enumerate(items):
            if i and delay:
                time.sleep(delay)
            out.append((vid, check_url(url, names, fetch, robots=rp)))
        return out

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = [r for chunk in pool.map(run_host, [jobs[h] for h in sorted(jobs)]) for r in chunk]

    checks: dict[str, list[dict[str, Any]]] = {}
    for vid, c in results:
        checks.setdefault(vid, []).append({"url": c.url, "status": c.status, "http": c.http, "final_url": c.final_url})
    return {vid: sorted(checks[vid], key=lambda c: c["url"]) for vid in sorted(checks)}


def _source_url(cand: dict[str, Any]) -> str:
    """Public link to where a candidate came from."""
    if cand["source"] == "ccf-deadlines":
        return CCFDDL_BLOB + cand["ref"]
    return re.sub(r"^http://", "https://", cand["ref"])


def _check_date(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"check date must be YYYY-MM-DD, got {value!r}")
    date.fromisoformat(value)
    return value


def apply_links(
    venues: list[dict[str, Any]],
    candidates: dict[str, list[dict[str, Any]]],
    checks: dict[str, list[dict[str, Any]]],
    checked_on: str,
    rejected: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[dict[str, Any]], dict[str, list]]:
    """Write checked links into copies of the venues.

    The Wikidata series site becomes ``homepage``; the latest ccf-deadlines
    edition link becomes that year's entry in ``editions``. Only strong
    candidates whose check is ``ok`` are used. Existing links are kept: if they
    match, their ``verified`` date is refreshed (only when this tool wrote
    them); if they differ, the case is reported as a conflict. Two different
    working links for the same slot are reported as ambiguous and skipped.

    Args:
        venues: Venue records; not modified.
        candidates: The ``venues`` mapping of a ``find-sites`` output.
        checks: Output of :func:`check_candidates`.
        checked_on: Date the checks ran, ``YYYY-MM-DD``.
        rejected: URLs reviewed as wrong; never written, even if they passed.

    Returns:
        The updated venues and a report with sorted lists ``homepage_added``,
        ``edition_added``, ``reverified``, ``conflicts``, ``ambiguous``,
        ``failed`` and ``rejected``.

    Raises:
        ValueError: If ``checked_on`` is not a ``YYYY-MM-DD`` date.
    """
    checked_on = _check_date(checked_on)
    report: dict[str, set] = {k: set() for k in ("homepage_added", "edition_added", "reverified", "conflicts", "ambiguous", "failed", "rejected")}
    out = []
    for venue in venues:
        v = copy.deepcopy(venue)
        vid = v["id"]
        status = {c["url"]: c["status"] for c in checks.get(vid, [])}
        strong = [c for c in candidates.get(vid, []) if c.get("strength") == "strong" and c["url"] in status]
        for c in strong:
            if status[c["url"]] != "ok":
                report["failed"].add((vid, c["url"], status[c["url"]]))
        good = [c for c in strong if status[c["url"]] == "ok" and c["url"] not in rejected]
        report["rejected"].update((vid, c["url"]) for c in strong if c["url"] in rejected)

        homes = sorted({c["url"]: c for c in good if c["source"] == "wikidata"}.values(), key=lambda c: c["url"])
        if len(homes) > 1:
            report["ambiguous"].add(vid)
        elif homes:
            c = homes[0]
            new = {"url": c["url"], "source_url": _source_url(c), "verified": checked_on}
            old = v.get("homepage")
            if old is None:
                v["homepage"] = new
                report["homepage_added"].add(vid)
            elif old["url"] != new["url"]:
                report["conflicts"].add((vid, "homepage", old["url"], new["url"]))
            elif old["source_url"] == new["source_url"] and old["verified"] != checked_on:
                old["verified"] = checked_on
                report["reverified"].add(vid)

        eds = [c for c in good if c["source"] == "ccf-deadlines" and c.get("year")]
        if eds:
            year = max(c["year"] for c in eds)
            latest = sorted({c["url"]: c for c in eds if c["year"] == year}.values(), key=lambda c: c["url"])
            if len(latest) > 1:
                report["ambiguous"].add(vid)
            else:
                c = latest[0]
                new = {"year": year, "url": c["url"], "source_url": _source_url(c), "verified": checked_on}
                editions = v.setdefault("editions", [])
                old = next((e for e in editions if e["year"] == year), None)
                if old is None:
                    editions.append(new)
                    editions.sort(key=lambda e: e["year"])
                    report["edition_added"].add(vid)
                elif old.get("url") != new["url"]:
                    report["conflicts"].add((vid, f"edition {year}", old.get("url"), new["url"]))
                elif old["source_url"] == new["source_url"] and old["verified"] != checked_on:
                    old["verified"] = checked_on
                    report["reverified"].add(vid)
        out.append(v)
    return out, {k: sorted(s, key=lambda x: tuple(str(p) for p in x) if isinstance(x, tuple) else (x,)) for k, s in report.items()}
