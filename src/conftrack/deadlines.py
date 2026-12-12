"""Seed venue deadlines from ccf-deadlines and check them on each venue's own pages (card #7).

Two steps, kept apart so a person can review between them:

1. :func:`seed_deadlines` copies the dated timeline of each edition whose link
   came from ccf-deadlines (MIT; see ``docs/adr/0001-data-sources-and-licensing.md``)
   into the venue file. Every time gets an explicit UTC offset. When the newest
   edition has no dated deadline, or all of them have passed, the next one is
   projected from the year before and marked ``estimated``.
2. :func:`check_deadlines` opens the venue's call for papers and edition page
   (respecting ``robots.txt``) and looks for each date. :func:`apply_checks`
   then gives every date that was found its own ``source_url`` and
   ``verified`` date. Dates not found keep ccf-deadlines as their source.

Only dates and links are written; no page text is copied.
"""

from __future__ import annotations

import copy
import re
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import yaml

from conftrack.linkcheck import USER_AGENT, Fetcher, _robots

CCF_BLOB = "https://github.com/ccfddl/ccf-deadlines/blob/main"

#: ccf-deadlines timeline keys, in the order they fall within one round.
_KINDS = (
    ("abstract_deadline", "abstract"),
    ("deadline", "paper"),
    ("rebuttal_deadline", "rebuttal-end"),
    ("decision_deadline", "notification"),
)
_ZONES = {"PT": ZoneInfo("America/Los_Angeles")}
_FIXED = re.compile(r"^UTC(?:([+-])(\d{1,2}))?$")


class UnknownTimezone(ValueError):
    """A ccf-deadlines time zone this module does not know how to convert."""


def utc_offset(tz: str, local: datetime) -> str:
    """The UTC offset, as ``+HH:MM``, of a ccf-deadlines time zone at a local time.

    Args:
        tz: ``AoE``, ``UTC``, ``UTC+N``/``UTC-N``, or ``PT`` (Pacific Time,
            whose offset depends on daylight saving).
        local: The wall-clock time the deadline is stated in.

    Returns:
        The offset, e.g. ``-12:00`` for Anywhere on Earth.

    Raises:
        UnknownTimezone: For any other name. Guessing an offset would shift a
            deadline by hours without any sign that it happened.

    Examples:
        >>> utc_offset("AoE", datetime(2026, 1, 1))
        '-12:00'
        >>> utc_offset("PT", datetime(2026, 7, 1))
        '-07:00'
    """
    if tz == "AoE":
        return "-12:00"
    if tz in _ZONES:
        off = _ZONES[tz].utcoffset(local)
        minutes = int(off.total_seconds() // 60)
        sign = "-" if minutes < 0 else "+"
        return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"
    m = _FIXED.match(tz)
    if not m:
        raise UnknownTimezone(f"unknown time zone {tz!r}")
    sign, hours = m.group(1) or "+", int(m.group(2) or 0)
    return f"{sign if hours else '+'}{hours:02d}:00"


def _parse_local(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError as e:
        raise ValueError(f"bad ccf-deadlines date {value!r}") from e


def timeline_deadlines(conf: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Convert one ccf-deadlines edition's timeline to venue deadlines.

    Args:
        conf: One entry of a series' ``confs`` list.

    Returns:
        ``(deadlines, tbd)``: deadlines in time order, each with ``kind``,
        ``due`` (ISO 8601 with offset), ``timezone_label`` and, when the round
        has a comment, ``label``; and the number of ``TBD`` dates skipped.

    Raises:
        ValueError: On a date that is neither ``TBD`` nor ``YYYY-MM-DD HH:MM:SS``.
        UnknownTimezone: See :func:`utc_offset`.
    """
    tz = str(conf.get("timezone") or "")
    out: list[tuple[datetime, int, dict[str, Any]]] = []
    tbd = 0
    for rnd in conf.get("timeline") or []:
        for i, (key, kind) in enumerate(_KINDS):
            raw = rnd.get(key)
            if raw is None:
                continue
            if str(raw).strip().upper() == "TBD":
                tbd += 1
                continue
            local = _parse_local(str(raw))
            off = utc_offset(tz, local)
            d: dict[str, Any] = {"kind": kind}
            if rnd.get("comment"):
                d["label"] = str(rnd["comment"])
            d["due"] = local.strftime("%Y-%m-%dT%H:%M:%S") + off
            d["timezone_label"] = tz
            out.append((datetime.fromisoformat(d["due"]), i, d))
    out.sort(key=lambda t: (t[0], t[1]))
    return [d for _, _, d in out], tbd


@cache
def _load(path: Path) -> list[dict[str, Any]]:
    return yaml.safe_load(path.read_text()) or []


def _ccf_path(root: Path, source_url: str) -> Path | None:
    if not source_url.startswith(CCF_BLOB + "/"):
        return None
    return root / source_url[len(CCF_BLOB) + 1 :]


def edition_gap(series: dict[str, Any]) -> int:
    """Years between a series' editions: 2 for a steady every-other-year history, else 1.

    Some venues run every other year (ECCV in even years, ICCV in odd ones).
    Estimating such a venue from "last year" invents an edition that will not
    happen and leaves the real one without dates. Only an unbroken history of
    at least three editions two years apart counts; anything else (two
    editions, or gaps of one and two mixed) is treated as yearly, since a
    single skipped year is more often a cancellation than a change of rhythm.

    Args:
        series: One series of a ccf-deadlines file, with its ``confs`` list.

    Returns:
        1 or 2.

    Examples:
        >>> edition_gap({"confs": [{"year": 2022}, {"year": 2024}, {"year": 2026}]})
        2
        >>> edition_gap({"confs": [{"year": 2025}, {"year": 2026}]})
        1
    """
    years = sorted({c.get("year") for c in series.get("confs") or [] if isinstance(c.get("year"), int)})
    gaps = {b - a for a, b in zip(years, years[1:])}
    return 2 if len(years) >= 3 and gaps == {2} else 1


def _series_for(series: list[dict[str, Any]], year: int, link: str | None) -> dict[str, Any] | None:
    """The series holding ``year``, preferring the one whose edition link matches."""
    for s in series:
        confs = {c.get("year"): c for c in s.get("confs") or []}
        if year in confs and (link is None or confs[year].get("link") == link or len(series) == 1):
            return s
    return None


def _conf_for(series: list[dict[str, Any]], year: int, link: str | None) -> tuple[dict | None, dict | None]:
    """The edition for ``year`` (preferring the one whose link matches) and the one before it.

    "Before" is one series gap back: two years for a venue held every other year.
    """
    s = _series_for(series, year, link)
    if s is None:
        return None, None
    confs = {c.get("year"): c for c in s.get("confs") or []}
    return confs[year], confs.get(year - edition_gap(s))


def _shift_year(due: str, years: int = 1) -> str:
    t = datetime.fromisoformat(due)
    try:
        t2 = t.replace(year=t.year + years)
    except ValueError:  # 29 February
        t2 = t.replace(year=t.year + years, day=28)
    return t2.isoformat(timespec="seconds")


def _estimate(prev: list[dict[str, Any]], years: int = 1) -> list[dict[str, Any]]:
    return [{**d, "due": _shift_year(d["due"], years), "estimated": True} for d in prev]


def _passed(deadlines: list[dict[str, Any]], today: date) -> bool:
    """Submission is over: every abstract and paper date is past (every date, if there are none).

    Estimated dates never count: an estimate is not projected again.
    """
    if not deadlines or any(d.get("estimated") for d in deadlines):
        return False
    subs = [d for d in deadlines if d["kind"] in ("abstract", "paper")] or deadlines
    return all(datetime.fromisoformat(d["due"]).date() < today for d in subs)


def _on_venue_page(d: dict[str, Any]) -> bool:
    """Found on the venue's own page: a ``source_url`` that is not a WikiCFP event page."""
    return "source_url" in d and d.get("basis") != "wikicfp"


def _checked(deadlines: Iterable[dict[str, Any]]) -> bool:
    return any(_on_venue_page(d) for d in deadlines)


def _projected(ed: dict[str, Any]) -> bool:
    own = ed.get("deadlines") or []
    return bool(own) and all(d.get("estimated") for d in own)


def seed_deadlines(
    venues: list[dict[str, Any]], ccf_root: Path, today: date
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Copy deadlines from a ccf-deadlines checkout into venues.

    Only editions whose ``source_url`` points into ccf-deadlines are touched.
    An edition with a checked deadline (one carrying its own ``source_url``)
    is never overwritten. An estimate never replaces an edition that exists.

    Estimates step by the series' gap (:func:`edition_gap`): a venue held
    every other year is estimated from two years before and projected two
    years on. An edition this module projected earlier (every deadline
    estimated, and no ccf-deadlines entry for its year) is projected afresh on
    each run; if it no longer falls on the venue's cadence it is dropped.

    Args:
        venues: Venue records; not modified.
        ccf_root: A checkout of the ccf-deadlines repository.
        today: Written as the edition's ``verified`` date, and the date
            against which "all deadlines have passed" is judged.

    Returns:
        ``(updated, report)``. ``updated`` holds changed venues only. ``report``
        lists venue ids under ``seeded``, ``estimated``, ``unchanged``,
        ``kept_checked``, ``missing`` (file or edition year not found) and
        ``no_dates`` (only TBD, and nothing earlier to estimate from), and
        under ``dropped`` each projected edition removed, as ``"<id> <year>"``
        (reported beside the venue's status, not instead of it).
    """
    keys = ("seeded", "estimated", "unchanged", "kept_checked", "missing", "no_dates", "dropped")
    report: dict[str, list[str]] = {k: [] for k in keys}
    updated = []
    for v in sorted(venues, key=lambda v: v["id"]):
        eds = v.get("editions") or []
        ccf_eds = [e for e in eds if _ccf_path(ccf_root, e.get("source_url", ""))]
        if not ccf_eds:
            continue
        new = copy.deepcopy(v)
        status = "unchanged"
        gap = 1
        # Set aside this module's own projections; they are rebuilt below.
        old_projections: dict[int, dict[str, Any]] = {}
        for ed in [e for e in new["editions"] if _ccf_path(ccf_root, e.get("source_url", ""))]:
            path = _ccf_path(ccf_root, ed["source_url"])
            series = _load(path) if path and path.exists() else []
            if _projected(ed) and _series_for(series, ed["year"], None) is None:
                old_projections[ed["year"]] = ed
        new["editions"] = [e for e in new["editions"] if all(e is not o for o in old_projections.values())]
        new_eds = new["editions"]
        for ed in [e for e in new_eds if _ccf_path(ccf_root, e.get("source_url", ""))]:
            path = _ccf_path(ccf_root, ed["source_url"])
            if not path or not path.exists():
                status = "missing"
                continue
            s = _series_for(_load(path), ed["year"], ed.get("url"))
            if s is not None:
                gap = edition_gap(s)
            if _checked(ed.get("deadlines") or []):
                status = "kept_checked"
                continue
            conf, prev = _conf_for(_load(path), ed["year"], ed.get("url"))
            if conf is None and any(d.get("basis") == "wikicfp" for d in ed.get("deadlines") or []):
                continue  # a projection WikiCFP has since dated: not ccf-deadlines' to refresh
            if conf is None:
                status = "missing"
                continue
            dl, _ = timeline_deadlines(conf)
            if not dl:
                dl = _estimate(timeline_deadlines(prev)[0], ed["year"] - prev["year"]) if prev else []
                if not dl:
                    status = "no_dates"
                    continue
            if dl != ed.get("deadlines"):
                ed["deadlines"] = dl
                ed["verified"] = today.isoformat()
                status = "estimated" if any(d.get("estimated") for d in dl) else "seeded"
        # Project the next edition, one gap on, when the newest one is over.
        newest = max(new_eds, key=lambda e: e["year"]) if new_eds else None
        target = newest["year"] + gap if newest else None
        if (
            newest
            and _ccf_path(ccf_root, newest.get("source_url", ""))
            and _passed(newest.get("deadlines") or [], today)
            and target not in {e["year"] for e in new_eds}
        ):
            # Prefer ccf-deadlines' own entry for that year; estimate only if it has no dates.
            path = _ccf_path(ccf_root, newest["source_url"])
            conf, _ = _conf_for(_load(path), target, None) if path and path.exists() else (None, None)
            dl = timeline_deadlines(conf)[0] if conf else []
            if not dl:
                base = [{k: x for k, x in d.items() if k not in ("source_url", "verified", "basis")} for d in newest["deadlines"]]
                dl = _estimate(base, gap)
            nxt: dict[str, Any] = {"year": target}
            if conf and conf.get("link"):
                nxt["url"] = str(conf["link"])
            nxt.update(source_url=newest["source_url"], verified=today.isoformat(), deadlines=dl)
            old = old_projections.pop(target, None)
            if old is not None and {**old, "verified": None} == {**nxt, "verified": None}:
                nxt = old  # the same projection: keep the date it was first made
            else:
                status = "estimated" if any(d.get("estimated") for d in dl) else "seeded"
            new_eds.append(nxt)
        report["dropped"] += [f"{v['id']} {year}" for year in sorted(old_projections)]
        new_eds.sort(key=lambda e: e["year"])
        report[status].append(v["id"])
        if new != v:
            updated.append(new)
    return updated, report


# --- checking against the venue's own pages ----------------------------------

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def _month_re(m: int) -> str:
    full = _MONTHS[m - 1]
    alts = [full, full[:3]] + (["sept"] if m == 9 else [])
    return "(?:" + "|".join(sorted(set(alts), key=len, reverse=True)) + r")\.?"


def _norm(text: str) -> str:
    return " ".join(text.lower().replace(",", " ").split())


def date_on_page(day: date, text: str) -> bool:
    """Whether a page's visible text states ``day``.

    Matches ``November 14 2025``, ``Nov. 14th``, ``14 November 2025``,
    ``2025-11-14`` and ``2025/11/14``. A written date followed by a different
    year does not match; one with no year does.

    Examples:
        >>> date_on_page(date(2025, 11, 14), "Deadline: Nov 14th, 2025 (AoE)")
        True
        >>> date_on_page(date(2025, 11, 14), "Deadline: Nov 14, 2024")
        False
    """
    t = _norm(text)
    if re.search(rf"\b{day.year}[-/]{day.month:02d}[-/]{day.day:02d}\b", t):
        return True
    mon, d = _month_re(day.month), rf"0?{day.day}(?:st|nd|rd|th)?(?!\d)"
    year_after = r"(?:\s+(\d{4})\b)?"
    for pat in (rf"\b{mon}\s+{d}{year_after}", rf"(?<!\d){d}\s+(?:of\s+)?{mon}(?![a-z]){year_after}"):
        for m in re.finditer(pat, t):
            if m.group(1) is None or int(m.group(1)) == day.year:
                return True
    return False


def _visible_text(html: str) -> str:
    from conftrack.categories import _Visible

    p = _Visible()
    p.feed(html)
    return " ".join(p.parts)


def _to_check(v: dict[str, Any]) -> tuple[int, list[str]] | None:
    """The newest edition with unchecked, non-estimated deadlines (WikiCFP's included), and those dues."""
    for ed in sorted(v.get("editions") or [], key=lambda e: -e["year"]):
        dues = [d["due"] for d in ed.get("deadlines") or [] if not d.get("estimated") and not _on_venue_page(d)]
        if dues:
            return ed["year"], dues
    return None


def _pages(v: dict[str, Any], year: int) -> list[str]:
    urls = [c["source_url"] for c in v.get("categories") or []]
    urls += [e["url"] for e in v.get("editions") or [] if e["year"] == year and e.get("url")]
    return list(dict.fromkeys(urls))


def check_deadlines(
    venues: list[dict[str, Any]], fetch: Fetcher, workers: int = 1, delay: float = 0.0
) -> dict[str, dict[str, Any]]:
    """Look for each venue's unchecked deadlines on its own pages.

    The pages are the call for papers recorded with the venue's categories,
    then the edition's page. Requests to one host run one at a time, ``delay``
    seconds apart; a page ``robots.txt`` disallows is not fetched.

    Args:
        venues: Venue records to check.
        fetch: A :data:`conftrack.linkcheck.Fetcher`.
        workers: Hosts read in parallel.
        delay: Seconds between two requests to one host.

    Returns:
        ``{venue_id: {year, page, found, missing, status, pages}}`` sorted by
        id. ``page`` is the page on which the most dates were found, ``found``
        the dues found there, ``pages`` each page's fetch status. ``status``
        is ``all-found``, ``some-found``, ``none-found`` or ``unread``.
    """
    jobs: dict[str, list[tuple[str, int, list[str], list[str]]]] = {}
    for v in sorted(venues, key=lambda v: v["id"]):
        todo = _to_check(v)
        if not todo:
            continue
        pages = _pages(v, todo[0])
        if pages:
            jobs.setdefault(urlsplit(pages[0]).netloc.lower(), []).append((v["id"], *todo, pages))

    def one(vid: str, year: int, dues: list[str], pages: list[str], robots: dict, first: list[bool]) -> dict[str, Any]:
        statuses: dict[str, str] = {}
        best: tuple[str | None, list[str]] = (None, [])
        for url in pages:
            host = urlsplit(url).netloc.lower()
            if host not in robots:
                robots[host] = _robots(url, fetch)
            rp = robots[host]
            if rp is not None and not rp.can_fetch(USER_AGENT, url):
                statuses[url] = "disallowed"
                continue
            if delay and not first[0]:
                time.sleep(delay)
            first[0] = False
            try:
                page = fetch(url)
            except OSError:
                statuses[url] = "unreachable"
                continue
            if page.status >= 400:
                statuses[url] = "http-error"
                continue
            statuses[url] = "ok"
            text = _visible_text(page.text)
            found = [d for d in dues if date_on_page(datetime.fromisoformat(d).date(), text)]
            if len(found) > len(best[1]):
                best = (url, found)
            if len(found) == len(dues):
                break
        page, found = best
        if "ok" not in statuses.values():
            status = "unread"
        else:
            status = "all-found" if len(found) == len(dues) else "some-found" if found else "none-found"
        return {
            "year": year,
            "page": page,
            "found": found,
            "missing": [d for d in dues if d not in found],
            "status": status,
            "pages": statuses,
        }

    def run_host(items: list[tuple[str, int, list[str], list[str]]]) -> list[tuple[str, dict[str, Any]]]:
        robots: dict = {}
        first = [True]
        return [(vid, one(vid, year, dues, pages, robots, first)) for vid, year, dues, pages in items]

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = [r for chunk in pool.map(run_host, [jobs[h] for h in sorted(jobs)]) for r in chunk]
    return dict(sorted(results))


def apply_checks(
    venues: list[dict[str, Any]], checks: dict[str, dict[str, Any]], when: str
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Mark the deadlines a check found with the page they were found on.

    Args:
        venues: Venue records; not modified.
        checks: Output of :func:`check_deadlines`, after review.
        when: Date written as ``verified``.

    Returns:
        ``(updated, report)``: changed venues only, and venue ids under
        ``checked`` and ``skipped`` (none of its found dates is in the venue's
        edition for that year, e.g. the data changed since the check).
    """
    report: dict[str, list[str]] = {"checked": [], "skipped": []}
    updated = []
    for v in sorted(venues, key=lambda v: v["id"]):
        c = checks.get(v["id"])
        if not c or not c.get("page") or not c.get("found"):
            continue
        new = copy.deepcopy(v)
        hit = False
        for ed in new.get("editions") or []:
            if ed["year"] != c["year"]:
                continue
            for d in ed.get("deadlines") or []:
                if d["due"] in c["found"] and not d.get("estimated"):
                    d["source_url"], d["verified"] = c["page"], when
                    d.pop("basis", None)  # a WikiCFP date now found on the venue's own page
                    hit = True
        if hit:
            report["checked"].append(v["id"])
            updated.append(new)
        else:
            report["skipped"].append(v["id"])
    return updated, report
