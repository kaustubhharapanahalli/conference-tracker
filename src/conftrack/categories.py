"""Propose a venue's categories from its own call for papers (card #5).

For each venue with a checked link, the extractor

1. reads the newest edition's page (else the homepage), if ``robots.txt``
   allows it,
2. follows the page's call-for-papers link on the same site,
3. if that page has a "topics of interest" list, lets each bullet vote for
   one node, matched by the bullet's heading first (``cfp-topics``),
4. otherwise counts the taxonomy's keywords in the page's visible text
   (``cfp-keywords``), and
5. proposes the most specific nodes with enough support.

Only node ids, the taxonomy's own keywords and the page addresses go into
venue files, so no call-for-papers wording is committed (see decision 7 in
``docs/adr/0001-data-sources-and-licensing.md``). The headings of bullets that
matched no node are kept in the local, gitignored proposals file only, to show
where the taxonomy has gaps.

Proposals are written to a work file for review. :func:`apply_categories`
writes accepted ones into venues with the call for papers as ``source_url``,
and never touches categories a person entered (``basis: hand``).
"""

from __future__ import annotations

import copy
import csv
import re
import time
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from conftrack.catalog import _TIER, _core_rank
from conftrack.linkcheck import USER_AGENT, Fetcher, Page, _robots
from conftrack.taxonomy import Taxonomy

MIN_HITS = 3
"""A node needs at least this many keyword hits. Two proved too weak on the
2026-12-10 run: they tagged ACL with robotics and ICRA with HCI."""

MIN_SHARE = 0.2
"""A node needs at least this share of the strongest node's hits."""

LIMIT = 5
"""At most this many nodes per venue."""

_CFP_TEXT = [
    re.compile(r"\bcall\s+for\s+(papers?|contributions|submissions|research\s+papers)\b", re.I),
    re.compile(r"\bcfp\b", re.I),
    re.compile(r"\bcalls?\b", re.I),
]
_CFP_HREF = [
    re.compile(r"call[-_ ]?for[-_ ]?(papers?|contributions|submissions)", re.I),
    re.compile(r"cfp", re.I),
    re.compile(r"/calls?(?:[/.\-_]|$)", re.I),
]
_TOPICS = re.compile(
    r"\btopics?\b|\bareas?\s+of\s+interest\b|\bresearch\s+areas\b|\bnot\s+limited\s+to\b|\bscope\b", re.I
)
_HEAD_SPLIT = re.compile(r"\s*(?:\(|:|\s[-\u2013\u2014]\s)\s*")
_BLOCK_TAGS = {"p", "div", "br", "section", "article", "header", "footer", "table", "tr", "td", "th", "dl", "dt", "dd", "form"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_TWO_PART_SUFFIX = re.compile(r"^(ac|co|com|edu|gov|net|or|org)$")


class _Anchors(HTMLParser):
    """Collect ``(href, text)`` for every link."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href") or ""
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


class _Visible(HTMLParser):
    """Collect visible text: tag names and attributes are dropped, as are scripts and styles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


class _Blocks(HTMLParser):
    """Split a page into text, heading and list-item blocks, in page order.

    A list item's block holds only its own text; nested items are blocks of
    their own with a greater ``depth``.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict[str, Any]] = []
        self._depth = 0
        self._items: list[dict[str, Any]] = []
        self._loose: dict[str, Any] | None = None
        self._skip = 0
        self._heading = 0

    def _flush(self) -> None:
        self._loose = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag in ("ul", "ol"):
            self._depth += 1
            self._flush()
        elif tag == "li":
            self._flush()
            block = {"kind": "li", "depth": self._depth, "text": []}
            self.blocks.append(block)
            self._items.append(block)
        elif tag in _HEADINGS:
            self._heading += 1
            self._flush()
        elif tag in _BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        elif tag in ("ul", "ol"):
            self._depth = max(0, self._depth - 1)
            self._flush()
        elif tag == "li" and self._items:
            self._items.pop()
            self._flush()
        elif tag in _HEADINGS:
            self._heading = max(0, self._heading - 1)
            self._flush()
        elif tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._items and self._items[-1]["depth"] == self._depth:
            self._items[-1]["text"].append(data)
            return
        if self._loose is None:
            self._loose = {"kind": "heading" if self._heading else "text", "depth": self._depth, "text": []}
            self.blocks.append(self._loose)
        self._loose["text"].append(data)


def _split_head(text: str) -> tuple[str, str]:
    """``"RL (a, b)"`` -> ``("RL", "a, b")``; also splits at a colon or a dash."""
    parts = _HEAD_SPLIT.split(text, maxsplit=1)
    head = parts[0].strip()
    detail = parts[1].strip().rstrip(")").strip() if len(parts) > 1 else ""
    return head, detail


def topic_items(html: str) -> list[tuple[str, str]]:
    """Read the "topics of interest" list(s) of a call for papers.

    A list counts if it follows, within two blocks, a heading or paragraph
    that says "topics", "areas of interest", "research areas", "scope" or "not
    limited to". The list ends at the next heading or paragraph. Text in list
    items (menus, for instance) never starts a list.

    Args:
        html: The page's HTML.

    Returns:
        ``[(heading, details)]`` per top-level bullet, in page order, each
        once. The heading is the text before a parenthesis, colon or dash;
        the details are the rest plus any nested bullets, joined by "; ".

    Examples:
        >>> topic_items("<p>Topics include:</p><ul><li>Databases (indexing)</li></ul>")
        [('Databases', 'indexing')]
    """
    parser = _Blocks()
    parser.feed(html)
    blocks = [
        dict(b, text=" ".join("".join(b["text"]).split()))
        for b in parser.blocks
    ]
    blocks = [b for b in blocks if b["text"] or b["kind"] == "li"]
    items: list[tuple[str, str]] = []
    for i, b in enumerate(blocks):
        if b["kind"] == "li" or len(b["text"]) > 400 or not _TOPICS.search(b["text"]):
            continue
        j, gap = i + 1, 0
        while j < len(blocks) and blocks[j]["kind"] != "li" and gap < 2:
            j, gap = j + 1, gap + 1
        if j >= len(blocks) or blocks[j]["kind"] != "li":
            continue
        base = blocks[j]["depth"]
        found: list[list[Any]] = []
        while j < len(blocks) and blocks[j]["kind"] == "li" and blocks[j]["depth"] >= base:
            if blocks[j]["depth"] == base:
                head, detail = _split_head(blocks[j]["text"])
                found.append([head, [detail] if detail else []])
            elif found and blocks[j]["text"]:
                found[-1][1].append(blocks[j]["text"])
            j += 1
        for head, details in found:
            item = (head, "; ".join(details))
            if head and item not in items:
                items.append(item)
    return items


def propose_from_topics(
    items: list[tuple[str, str]], tax: Taxonomy, limit: int = LIMIT, min_share: float = MIN_SHARE
) -> tuple[list[dict[str, Any]], list[str]]:
    """Let each topic bullet vote, and propose the nodes the list supports.

    A bullet is matched by its heading, with ``topic_words`` allowed. Its
    details are used only when the heading matches nothing, so
    "reinforcement learning (..., robotics)" is a vote for reinforcement
    learning, not robotics. A bullet's one vote is split between the nodes it
    names, in proportion to their hits, so no node wins a bullet by taxonomy
    order.

    A node's support is its own votes plus its descendants'. A node is
    proposed when:

    - its support is at least 1, or 2 in a list of 5 or more matched bullets,
      so one stray bullet does not make an area;
    - its support is at least ``min_share`` of the strongest proposed node's;
    - it is not a top-level area supported only by its children (robotics
      plus vision is not evidence of AI in general).

    An ancestor of a proposed node is dropped as implied, unless the support
    its proposed descendants do not explain (its own votes, plus those of
    children too weak to propose) reaches the 2-vote floor and
    ``min_share``. An architecture venue with a memory track keeps computer
    architecture beside memory and storage, and a machine learning venue whose
    bullets spread over many sub-areas keeps machine learning beside the one
    sub-area strong enough to show.

    Args:
        items: Output of :func:`topic_items`.
        tax: Taxonomy with keywords.
        limit: Maximum nodes returned.
        min_share: Minimum support as a fraction of the strongest node's.

    Returns:
        ``([{node, items, keywords}], unmatched_headings)``, where ``items``
        is the support, rounded to 2 decimals. Nodes are ordered by support,
        ties by where they first appear on the page.

    Examples:
        >>> from conftrack.taxonomy import parse_taxonomy
        >>> t = parse_taxonomy([{"id": "db", "name": "DB", "keywords": ["database"]},
        ...                     {"id": "ir", "name": "IR", "keywords": ["search"]}])
        >>> got, _ = propose_from_topics([("Database search", ""), ("Databases", "")], t)
        >>> [(p["node"], p["items"]) for p in got]
        [('db', 1.5)]
    """
    eps = 1e-9
    own: dict[str, float] = {}
    kws: dict[str, set[str]] = {}
    first: dict[str, int] = {}
    unmatched: list[str] = []
    matched = 0
    for pos, (head, detail) in enumerate(items):
        hits = score_text(head, tax, topics=True) or score_text(detail, tax, topics=True)
        if not hits:
            unmatched.append(head[:80])
            continue
        matched += 1
        total = sum(sum(h.values()) for h in hits.values())
        for node, h in hits.items():
            own[node] = own.get(node, 0.0) + sum(h.values()) / total
            for n in [node, *tax.ancestors(node)]:
                kws.setdefault(n, set()).update(h)
                first.setdefault(n, pos)
    support: dict[str, float] = {}
    for node, v in own.items():
        for n in [node, *tax.ancestors(node)]:
            support[n] = support.get(n, 0.0) + v
    need = 2 if matched >= 5 else 1
    cand = {
        n
        for n, s in support.items()
        if s + eps >= need and (tax.get(n).parent is not None or own.get(n, 0) + eps >= need)
    }
    top = max((support[n] for n in cand), default=0.0)
    kept = {n for n in cand if support[n] + eps >= min_share * top}
    strong = max(2, need)

    def unexplained(a: str) -> float:
        # Support not carried by a kept descendant shown below `a`: its own
        # votes plus those of children too weak to show.
        # A descendant counts once, through its topmost kept ancestor below
        # `a`, so a kept chain is not subtracted twice.
        explained = 0.0
        for n in kept:
            up = tax.ancestors(n)
            if a in up and not any(b in kept for b in up[: up.index(a)]):
                explained += support[n]
        return support[a] - explained

    implied = {
        a
        for n in kept
        for a in tax.ancestors(n)
        if not (unexplained(a) + eps >= strong and unexplained(a) + eps >= min_share * top)
    }
    nodes = sorted(kept - implied, key=lambda n: (-support[n], first[n]))[:limit]
    def num(x: float) -> float | int:
        x = round(x, 2)
        return int(x) if x.is_integer() else x

    return [{"node": n, "items": num(support[n]), "keywords": sorted(kws[n])} for n in nodes], unmatched


def _site(host: str) -> str:
    """The registrable part of a host name, roughly: ``conf.example.org`` -> ``example.org``.

    Handles two-part suffixes such as ``ac.uk`` and ``com.au``.
    """
    labels = host.lower().split(":")[0].split(".")
    if len(labels) >= 3 and len(labels[-1]) == 2 and _TWO_PART_SUFFIX.match(labels[-2]):
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def find_cfp_links(html: str, base: str) -> list[str]:
    """List the call-for-papers links on a page, best first.

    A link counts if its text or its address says "call for papers", "CFP" or
    "calls", and it stays on the same site (subdomains included). Links that
    say "papers" rank above a bare "calls".

    Args:
        html: The page's HTML.
        base: The page's final URL, for resolving relative links.

    Returns:
        Absolute http(s) URLs without fragments, each once, best first.

    Examples:
        >>> find_cfp_links('<a href="cfp.html">CFP</a>', "https://x.org/2027/")
        ['https://x.org/2027/cfp.html']
    """
    parser = _Anchors()
    parser.feed(html)
    home = _site(urlsplit(base).netloc)
    ranked: dict[str, int] = {}
    for href, text in parser.links:
        url = urldefrag(urljoin(base, href.strip()))[0]
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or _site(parts.netloc) != home:
            continue
        ranks = [i for i, p in enumerate(_CFP_TEXT) if p.search(text)]
        ranks += [i for i, p in enumerate(_CFP_HREF) if p.search(parts.path + "?" + parts.query)]
        if ranks and url.rstrip("/") != base.rstrip("/"):
            ranked[url] = min(ranked.get(url, 99), min(ranks))
    return sorted(ranked, key=lambda u: ranked[u])  # stable: page order within a rank


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[-_‐-―]", " ", text.lower()).split())


@lru_cache(maxsize=8)
def _matcher(tax: Taxonomy, topics: bool) -> tuple[re.Pattern[str], dict[str, tuple[str, str]]]:
    """One regex over every keyword (plus topic words if asked), longest first, and phrase -> (node, keyword)."""
    owner: dict[str, tuple[str, str]] = {}
    for node in tax.nodes():
        for kw in node.keywords + (node.topic_words if topics else ()):
            owner.setdefault(_normalize(kw), (node.id, kw))
    phrases = sorted(owner, key=lambda p: (-len(p), p))
    alt = "|".join(re.escape(p).replace(r"\ ", " ") for p in phrases) or r"(?!)"
    return re.compile(rf"(?<![a-z0-9])({alt})(?:e?s)?(?![a-z0-9])"), owner


def score_text(html: str, tax: Taxonomy, topics: bool = False) -> dict[str, dict[str, int]]:
    """Count taxonomy keyword hits in a page's visible text.

    Matching ignores case and hyphens, allows a plural ``s`` or ``es``, and
    needs word boundaries. Where phrases overlap the longest wins, so "graph
    neural networks" counts once, for the graph node.

    Args:
        html: Page HTML or plain text.
        tax: Taxonomy whose nodes carry ``keywords``.
        topics: Also match ``topic_words``; only for the text of one bullet.

    Returns:
        ``{node_id: {keyword: hits}}`` for nodes with at least one hit.

    Examples:
        >>> from conftrack.taxonomy import parse_taxonomy
        >>> t = parse_taxonomy([{"id": "db", "name": "DB", "keywords": ["database"]}])
        >>> score_text("<p>Databases</p>", t)
        {'db': {'database': 1}}
    """
    parser = _Visible()
    parser.feed(html)
    text = _normalize(" ".join(parser.parts))
    pattern, owner = _matcher(tax, topics)
    hits: dict[str, dict[str, int]] = {}
    for m in pattern.finditer(text):
        node, kw = owner[m.group(1)]
        hits.setdefault(node, {}).setdefault(kw, 0)
        hits[node][kw] += 1
    return hits


def propose(
    hits: dict[str, dict[str, int]],
    tax: Taxonomy,
    limit: int = LIMIT,
    min_hits: int = MIN_HITS,
    min_share: float = MIN_SHARE,
) -> list[dict[str, Any]]:
    """Turn keyword hits into proposed nodes.

    A node is kept if it has at least ``min_hits`` hits and at least
    ``min_share`` of the strongest node's. A kept node whose descendant is also
    kept is dropped, since the descendant implies it.

    Args:
        hits: Output of :func:`score_text`.
        tax: The taxonomy.
        limit: Maximum nodes returned.
        min_hits: Minimum hits per node.
        min_share: Minimum fraction of the top node's hits.

    Returns:
        ``[{node, hits, keywords}]``, most hits first, ties in taxonomy order.
    """
    order = {n.id: i for i, n in enumerate(tax.nodes())}
    totals = {n: sum(k.values()) for n, k in hits.items() if n in order}
    if not totals:
        return []
    floor = max(min_hits, min_share * max(totals.values()))
    kept = {n for n, t in totals.items() if t >= floor}
    implied = {a for n in kept for a in tax.ancestors(n)}
    nodes = sorted(kept - implied, key=lambda n: (-totals[n], order[n]))[:limit]
    return [{"node": n, "hits": totals[n], "keywords": sorted(hits[n])} for n in nodes]


def _page_url(venue: dict[str, Any]) -> str | None:
    """Newest edition page with a link, else the homepage."""
    eds = sorted((e for e in venue.get("editions", []) if e.get("url")), key=lambda e: e["year"])
    if eds:
        return eds[-1]["url"]
    return (venue.get("homepage") or {}).get("url")


def polite_getter(
    fetch: Fetcher, robots: dict[str, RobotFileParser | None], delay: float
) -> Callable[[str], Page | str]:
    """Return a ``get(url)`` that obeys ``robots.txt`` and spaces its requests.

    Each host's ``robots.txt`` is read once into ``robots`` and checked for
    :data:`~conftrack.linkcheck.USER_AGENT`. Every request after the first
    waits ``delay`` seconds.

    Args:
        fetch: A :data:`conftrack.linkcheck.Fetcher`.
        robots: Shared cache of robots rules by host; filled as hosts are met.
        delay: Seconds to wait before every request but the first.

    Returns:
        A function giving the :class:`~conftrack.linkcheck.Page`, or the
        status ``"disallowed"``, ``"unreachable"`` or ``"http-error"``.
    """
    first = [True]

    def get(url: str) -> Page | str:
        host = urlsplit(url).netloc.lower()
        if host not in robots:
            robots[host] = _robots(url, fetch)
        rp = robots[host]
        if rp is not None and not rp.can_fetch(USER_AGENT, url):
            return "disallowed"
        if delay and not first[0]:
            time.sleep(delay)
        first[0] = False
        try:
            page = fetch(url)
        except OSError:
            return "unreachable"
        return "http-error" if page.status >= 400 else page

    return get


def by_host(
    venues: list[dict[str, Any]],
    one: Callable[[dict[str, Any], str, dict[str, RobotFileParser | None]], dict[str, Any]],
    workers: int = 1,
    delay: float = 0.0,
) -> dict[str, dict[str, Any]]:
    """Run ``one(venue, page_url, robots)`` for every linked venue, politely.

    Venues are grouped by the host of their page (see :func:`_page_url`).
    Each host's venues run one at a time, ``delay`` seconds apart, sharing one
    ``robots`` cache; up to ``workers`` hosts run in parallel.

    Args:
        venues: Venue records; those without a link are skipped.
        one: Reads one venue's pages and returns its result.
        workers: Hosts read in parallel.
        delay: Seconds between two venues of one host.

    Returns:
        ``{venue_id: result}`` sorted by venue id.
    """
    jobs: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for v in sorted(venues, key=lambda v: v["id"]):
        url = _page_url(v)
        if url:
            jobs.setdefault(urlsplit(url).netloc.lower(), []).append((v, url))

    def run_host(items: list[tuple[dict[str, Any], str]]) -> list[tuple[str, dict[str, Any]]]:
        robots: dict[str, RobotFileParser | None] = {}
        out = []
        for i, (v, url) in enumerate(items):
            if i and delay:
                time.sleep(delay)
            out.append((v["id"], one(v, url, robots)))
        return out

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = [r for chunk in pool.map(run_host, [jobs[h] for h in sorted(jobs)]) for r in chunk]
    return dict(sorted(results))


def _extract_one(
    page_url: str, tax: Taxonomy, fetch: Fetcher, robots: dict[str, RobotFileParser | None], delay: float
) -> dict[str, Any]:
    """Read one venue's page and call for papers; see :func:`extract_categories`."""
    get = polite_getter(fetch, robots, delay)
    out: dict[str, Any] = {
        "page": page_url,
        "cfp_url": None,
        "status": None,
        "method": None,
        "proposals": [],
        "unmatched_topics": [],
    }

    def read(html: str) -> None:
        # A list is trusted only if at least half its bullets matched a node;
        # otherwise it is likely not a topics list (journal names, dates).
        items = topic_items(html)
        props, unmatched = propose_from_topics(items, tax)
        out["unmatched_topics"] = unmatched
        if props and 2 * len(unmatched) <= len(items):
            out["method"], out["proposals"] = "topics", props
        else:
            out["method"], out["proposals"] = "keywords", propose(score_text(html, tax), tax)

    page = get(page_url)
    if isinstance(page, str):
        out["status"] = page
        return out
    for cfp_url in find_cfp_links(page.text, page.final_url or page_url)[:1]:
        cfp = get(cfp_url)
        if isinstance(cfp, str):
            out["status"] = f"cfp-{cfp}"
            return out
        out["cfp_url"], out["status"] = cfp_url, "ok"
        read(cfp.text)
        return out
    out["status"] = "no-cfp"
    read(page.text)
    return out


def extract_categories(
    venues: list[dict[str, Any]], tax: Taxonomy, fetch: Fetcher, workers: int = 1, delay: float = 0.0
) -> dict[str, dict[str, Any]]:
    """Propose categories for every venue that has a link.

    Status per venue: ``ok`` (call for papers read), ``no-cfp`` (no
    call-for-papers link; proposals come from the page itself and are for
    review only), ``disallowed``, ``unreachable`` or ``http-error`` (the page),
    or the same three prefixed ``cfp-`` (the call for papers).

    Venues are grouped by host. Each host's ``robots.txt`` is read once, its
    requests run one at a time ``delay`` seconds apart, and up to ``workers``
    hosts run in parallel.

    Args:
        venues: Venue records; those without a link are skipped.
        tax: Taxonomy with keywords.
        fetch: A :data:`conftrack.linkcheck.Fetcher`.
        workers: Hosts read in parallel.
        delay: Seconds between two requests in one host's queue.

    Returns:
        ``{venue_id: {page, cfp_url, status, method, proposals,
        unmatched_topics}}`` sorted by venue id. ``method`` is ``topics`` or
        ``keywords``. Page text appears only as the headings of topic bullets
        that matched no node.
    """
    return by_host(venues, lambda _v, url, robots: _extract_one(url, tax, fetch, robots, delay), workers, delay)


def apply_categories(
    venues: list[dict[str, Any]], proposals: dict[str, dict[str, Any]], tax: Taxonomy, applied_on: str
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Write proposals read from a call for papers into venues.

    Only proposals with status ``ok`` are applied. A venue with any category
    entered by hand is left alone. Keyword categories written earlier are
    replaced, so re-running after a taxonomy change keeps venues current.

    Args:
        venues: Venue records (not modified).
        proposals: Output of :func:`extract_categories`, possibly edited.
        tax: The taxonomy every proposed node must belong to.
        applied_on: ``YYYY-MM-DD``, written as each category's ``verified``.

    Returns:
        The updated venues, and a report with keys ``updated``, ``reverified``,
        ``kept_hand`` and ``skipped`` (no ``ok`` proposal), each a list of ids.

    Raises:
        ValueError: On a bad date or a node not in the taxonomy. Nothing is
            written in that case.
    """
    try:
        date.fromisoformat(applied_on)
    except ValueError:
        raise ValueError(f"apply date {applied_on!r} is not YYYY-MM-DD") from None
    for vid, p in sorted(proposals.items()):
        for node in (q["node"] for q in p.get("proposals", [])):
            if node not in tax:
                raise ValueError(f"{vid}: proposed node {node!r} is not in the taxonomy")

    report: dict[str, list[str]] = {"updated": [], "reverified": [], "kept_hand": [], "skipped": []}
    out = []
    for v in venues:
        v = copy.deepcopy(v)
        p = proposals.get(v["id"])
        if p is None:
            out.append(v)
            continue
        old = v.get("categories", [])
        if any(c.get("basis") == "hand" for c in old):
            report["kept_hand"].append(v["id"])
        elif p.get("status") != "ok" or not p.get("proposals"):
            report["skipped"].append(v["id"])
        else:
            basis = "cfp-topics" if p.get("method") == "topics" else "cfp-keywords"
            new = [
                {"node": q["node"], "source_url": p["cfp_url"], "verified": applied_on, "basis": basis}
                for q in p["proposals"]
            ]
            same = [{**c, "verified": None} for c in old] == [{**c, "verified": None} for c in new]
            if old != new:
                report["reverified" if same else "updated"].append(v["id"])
                v["categories"] = new
        out.append(v)
    return out, report


REVIEW_COLUMNS = ["id", "acronym", "name", "rank", "status", "method", "proposed", "keywords", "unmatched_topics", "cfp_url", "page"]


def review_rows(venues: list[dict[str, Any]], found: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """One review row per extracted venue, best-ranked first.

    Args:
        venues: Venue records, for acronym, name and rank.
        found: Output of :func:`extract_categories`.

    Returns:
        Rows keyed by :data:`REVIEW_COLUMNS`. ``proposed`` reads like
        ``"graph-learning (12); computer-vision (4)"``: bullets voting for
        the node (method ``topics``) or keyword hits (method ``keywords``).
    """
    rows = []
    for v in venues:
        f = found.get(v["id"])
        if f is None:
            continue
        r = _core_rank(v)
        rows.append(
            {
                "id": v["id"],
                "acronym": v.get("acronym") or "",
                "name": v["name"],
                "rank": r.get("value", ""),
                "status": f["status"],
                "method": f.get("method") or "",
                "proposed": "; ".join(f"{p['node']} ({p.get('items', p.get('hits'))})" for p in f["proposals"]),
                "keywords": "; ".join(k for p in f["proposals"] for k in p["keywords"]),
                "unmatched_topics": "; ".join(f.get("unmatched_topics") or []),
                "cfp_url": f["cfp_url"] or "",
                "page": f["page"],
            }
        )
    return sorted(rows, key=lambda r: (_TIER.get(r["rank"], 9), r["acronym"].lower(), r["id"]))


def write_review(path: Path, rows: list[dict[str, str]]) -> None:
    """Write review rows as UTF-8 CSV with a header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_COLUMNS)
        w.writeheader()
        w.writerows(rows)
