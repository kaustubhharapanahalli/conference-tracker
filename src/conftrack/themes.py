"""Cross-cutting research themes, read from each venue's call for papers (card #23).

A theme cuts across the taxonomy's areas: autonomous-vehicle work goes to
robotics, vision, systems and AI venues alike. The vocabulary in
``data/themes.yaml`` gives each theme its ``keywords`` and two lists of
taxonomy nodes:

- ``core_nodes``: carrying one means the venue is about the theme;
- ``related_nodes``: carrying one means the venue is a usual home for it.

A venue gets a theme at one of two levels:

- ``named``: its call for papers names one of the theme's keywords (in a
  topics-list bullet, or :data:`MIN_HITS` times on the page), or it carries a
  core node;
- ``related``: it carries a related node, and the call does not name the theme.

The extractor reuses the polite fetching and page parsing of
:mod:`conftrack.categories`. Only theme ids, vocabulary terms and node ids are
stored, never page text (decision 7 in
``docs/adr/0001-data-sources-and-licensing.md``). Proposals go to a work file
for review; :func:`apply_themes` writes them into venues and never touches an
entry a person made (``basis: hand``).
"""

from __future__ import annotations

import copy
import csv
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import yaml

from conftrack.catalog import _TIER, _core_rank
from conftrack.categories import _Blocks, _normalize, by_host, find_cfp_links, polite_getter, topic_items
from conftrack.linkcheck import Fetcher
from conftrack.taxonomy import Taxonomy

MIN_HITS = 2
"""Page-wide keyword hits that name a theme when no topics-list bullet does.
One passing mention (a keynote title, an example in a sentence) is too weak."""

MAX_VIA = 4
"""At most this many terms or node ids in an entry's ``via``."""

LEVELS = ("named", "related")
BASES = ("cfp-keywords", "nodes", "hand")

_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_KEYS = {"id", "name", "keywords", "core_nodes", "related_nodes", "ignore_near"}
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")


class ThemeError(ValueError):
    """Raised when the theme vocabulary is malformed."""


@dataclass(frozen=True)
class Theme:
    """One theme of the vocabulary."""

    id: str
    name: str
    keywords: tuple[str, ...]
    """Lower-case phrases that name the theme in call-for-papers text."""
    core_nodes: tuple[str, ...] = ()
    """Taxonomy nodes whose venues are about the theme."""
    related_nodes: tuple[str, ...] = ()
    """Taxonomy nodes whose venues are a usual home for the theme."""
    ignore_near: tuple[str, ...] = ()
    """Words that void the theme's hits in the same sentence of a page (not
    of a topics bullet): a policy on authors using LLM tools names no topic."""


def parse_themes(raw: list[dict[str, Any]], tax: Taxonomy | None = None) -> list[Theme]:
    """Check a list of theme mappings and build the vocabulary.

    A keyword may serve several themes (V2X is a vehicle and a wireless topic),
    but only once per theme.

    Args:
        raw: Mappings with ``id``, ``name``, ``keywords`` and optional
            ``core_nodes``, ``related_nodes`` and ``ignore_near``.
        tax: If given, every node must be one of its ids.

    Returns:
        The themes, in file order.

    Raises:
        ThemeError: On an unknown key, a malformed or duplicate id, an empty
            name, no keywords, a blank or repeated keyword, a node the taxonomy
            lacks, or a node listed as both core and related.

    Examples:
        >>> parse_themes([{"id": "av", "name": "AV", "keywords": ["V2X"]}])[0].keywords
        ('v2x',)
    """
    if not isinstance(raw, list):
        raise ThemeError("expected a list of themes")
    out: list[Theme] = []
    ids: set[str] = set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ThemeError(f"theme {i}: not a mapping")
        extra = set(item) - _KEYS
        if extra:
            raise ThemeError(f"theme {i}: unknown key(s) {sorted(extra)}")
        tid = item.get("id")
        if not isinstance(tid, str) or not _SLUG.match(tid):
            raise ThemeError(f"theme {i}: id {tid!r} is not a lower-case hyphenated slug")
        if tid in ids:
            raise ThemeError(f"duplicate theme id {tid!r}")
        ids.add(tid)
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ThemeError(f"theme {tid!r}: missing name")
        words = item.get("keywords")
        if not isinstance(words, list) or not words:
            raise ThemeError(f"theme {tid!r}: needs a non-empty keywords list")
        keywords: list[str] = []
        seen: set[str] = set()
        for kw in words:
            if not isinstance(kw, str) or not kw.strip():
                raise ThemeError(f"theme {tid!r}: keyword {kw!r} is blank or not text")
            kw = " ".join(kw.lower().split())
            if _normalize(kw) in seen:
                raise ThemeError(f"theme {tid!r}: keyword {kw!r} listed twice")
            seen.add(_normalize(kw))
            keywords.append(kw)
        lists: dict[str, tuple[str, ...]] = {}
        for field in ("core_nodes", "related_nodes"):
            nodes = item.get(field) or []
            if not isinstance(nodes, list) or not all(isinstance(n, str) for n in nodes):
                raise ThemeError(f"theme {tid!r}: {field} must be a list of node ids")
            if tax is not None:
                unknown = [n for n in nodes if n not in tax]
                if unknown:
                    raise ThemeError(f"theme {tid!r}: {field} names unknown node(s) {', '.join(unknown)}")
            lists[field] = tuple(dict.fromkeys(nodes))
        ignore = item.get("ignore_near") or []
        if not isinstance(ignore, list) or not all(isinstance(w, str) and w.strip() for w in ignore):
            raise ThemeError(f"theme {tid!r}: ignore_near must be a list of non-blank words")
        both = set(lists["core_nodes"]) & set(lists["related_nodes"])
        if both:
            raise ThemeError(f"theme {tid!r}: node(s) {', '.join(sorted(both))} listed as both core and related")
        out.append(
            Theme(
                tid,
                name.strip(),
                tuple(keywords),
                lists["core_nodes"],
                lists["related_nodes"],
                tuple(" ".join(w.lower().split()) for w in ignore),
            )
        )
    return out


def load_themes(path: Path, tax: Taxonomy | None = None) -> list[Theme]:
    """Read and check the vocabulary file.

    Args:
        path: A YAML file with a top-level ``themes`` list.
        tax: If given, node ids are checked against it.

    Raises:
        ThemeError: If the file has no ``themes`` list, or any check in
            :func:`parse_themes` fails.
    """
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("themes"), list):
        raise ThemeError(f"{path}: expected a mapping with a 'themes' list")
    return parse_themes(data["themes"], tax)


@lru_cache(maxsize=8)
def _matcher(themes: tuple[Theme, ...]) -> tuple[re.Pattern[str], dict[str, list[tuple[str, str]]]]:
    """One regex over every keyword, longest first, and phrase -> [(theme, keyword)]."""
    owner: dict[str, list[tuple[str, str]]] = {}
    for t in themes:
        for kw in t.keywords:
            owner.setdefault(_normalize(kw), []).append((t.id, kw))
    phrases = sorted(owner, key=lambda p: (-len(p), p))
    alt = "|".join(re.escape(p).replace(r"\ ", " ") for p in phrases) or r"(?!)"
    return re.compile(rf"(?<![a-z0-9])({alt})(?:e?s)?(?![a-z0-9])"), owner


@lru_cache(maxsize=8)
def _voids(themes: tuple[Theme, ...]) -> dict[str, re.Pattern[str]]:
    """Theme id -> regex of its ``ignore_near`` words, for themes that have any."""
    out = {}
    for t in themes:
        if t.ignore_near:
            alt = "|".join(re.escape(_normalize(w)).replace(r"\ ", " ") for w in sorted(t.ignore_near, key=len, reverse=True))
            out[t.id] = re.compile(rf"(?<![a-z0-9])({alt})(?:e?s)?(?![a-z0-9])")
    return out


def _score_plain(texts: Iterable[str], themes: Iterable[Theme], ignore: bool) -> dict[str, dict[str, int]]:
    themes = tuple(themes)
    pattern, owner = _matcher(themes)
    voids = _voids(themes) if ignore else {}
    hits: dict[str, dict[str, int]] = {}
    for text in texts:
        sentence = _normalize(text)
        voided = {tid for tid, rx in voids.items() if rx.search(sentence)}
        for m in pattern.finditer(sentence):
            for tid, kw in owner[m.group(1)]:
                if tid in voided:
                    continue
                hits.setdefault(tid, {}).setdefault(kw, 0)
                hits[tid][kw] += 1
    return hits


def score_themes(html: str, themes: Iterable[Theme]) -> dict[str, dict[str, int]]:
    """Count theme keyword hits in a page's visible text.

    Matching is the same as :func:`conftrack.categories.score_text`: case and
    hyphens ignored, a plural ``s``/``es`` allowed, word boundaries needed, the
    longest phrase winning where phrases overlap. A phrase in two themes counts
    for both. The page is read block by block and sentence by sentence; a
    theme's hits in a sentence holding one of its ``ignore_near`` words are
    dropped.

    Args:
        html: Page HTML or plain text.
        themes: The vocabulary.

    Returns:
        ``{theme_id: {keyword: hits}}`` for themes with at least one hit.

    Examples:
        >>> t = parse_themes([{"id": "av", "name": "AV", "keywords": ["self-driving"]}])
        >>> score_themes("<p>Self driving cars</p>", t)
        {'av': {'self-driving': 1}}
    """
    parser = _Blocks()
    parser.feed(html)
    sentences = [s for b in parser.blocks for s in _SENTENCE_END.split(" ".join("".join(b["text"]).split()))]
    return _score_plain(sentences, themes, ignore=True)


def topic_themes(html: str, themes: Iterable[Theme]) -> set[str]:
    """Themes named in a bullet of the page's topics list.

    Args:
        html: Page HTML.
        themes: The vocabulary.

    Returns:
        Ids of themes with a keyword in some bullet's heading or details
        (see :func:`conftrack.categories.topic_items`).
    """
    themes = tuple(themes)
    found: set[str] = set()
    for head, detail in topic_items(html):
        found.update(_score_plain([f"{head} ; {detail}"], themes, ignore=False))
    return found


def looks_binary(text: str, sample: int = 4000, share: float = 0.02) -> bool:
    """Whether fetched text is really a binary file, such as a PDF.

    The fetcher decodes every body as text, so a PDF call for papers arrives
    as noise in which short keywords ("5g", "uav") turn up by chance.

    Args:
        text: The decoded body.
        sample: How many leading characters to inspect.
        share: Fraction of replacement or control characters that marks it binary.

    Returns:
        True for a ``%PDF`` header or too many undecodable characters.

    Examples:
        >>> looks_binary("%PDF-1.7"), looks_binary("<p>Call for papers</p>")
        (True, False)
    """
    head = text[:sample]
    if head.lstrip().startswith("%PDF"):
        return True
    bad = sum(1 for ch in head if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\t\n\r\f"))
    return bool(head) and bad > share * len(head)


def _carried(categories: list[dict[str, Any]], tax: Taxonomy | None) -> dict[str, str]:
    """Node id -> source_url for each node a venue carries, ancestors included."""
    out: dict[str, str] = {}
    for c in categories:
        chain = [c["node"]]
        if tax is not None and c["node"] in tax:
            chain += tax.ancestors(c["node"])
        for n in chain:
            out.setdefault(n, c["source_url"])
    return out


def propose_themes(
    themes: Iterable[Theme],
    categories: list[dict[str, Any]],
    tax: Taxonomy | None,
    hits: dict[str, dict[str, int]] | None = None,
    in_topics: Iterable[str] = (),
    cfp_url: str | None = None,
    min_hits: int = MIN_HITS,
) -> list[dict[str, Any]]:
    """Decide each theme's level for one venue.

    Per theme, the first rule that holds wins:

    1. the call names it (a topics bullet, or ``min_hits`` hits): ``named``,
       basis ``cfp-keywords``, ``via`` the matched terms, most hits first;
    2. the venue carries a core node: ``named``, basis ``nodes``;
    3. the venue carries a related node: ``related``, basis ``nodes``.

    A venue carries a node if one of its categories is that node or below it.
    Node entries cite the call for papers the category was read from.

    Args:
        themes: The vocabulary.
        categories: The venue's ``categories`` entries.
        tax: The taxonomy, for ancestors; ``None`` matches nodes exactly.
        hits: Output of :func:`score_themes` on the call for papers.
        in_topics: Output of :func:`topic_themes` on the same page.
        cfp_url: The call for papers read. Without one, ``hits`` are ignored.
        min_hits: Page-wide hits that name a theme outside a topics list.

    Returns:
        ``[{theme, level, via, basis, source_url}]`` in vocabulary order.
    """
    hits = hits if cfp_url else {}
    in_topics = set(in_topics) if cfp_url else set()
    carried = _carried(categories, tax)
    out: list[dict[str, Any]] = []
    for t in themes:
        h = (hits or {}).get(t.id) or {}
        if h and (t.id in in_topics or sum(h.values()) >= min_hits):
            via = sorted(h, key=lambda k: (-h[k], k))[:MAX_VIA]
            out.append({"theme": t.id, "level": "named", "via": via, "basis": "cfp-keywords", "source_url": cfp_url})
            continue
        for level, nodes in (("named", t.core_nodes), ("related", t.related_nodes)):
            got = [n for n in nodes if n in carried]
            if got:
                via = got[:MAX_VIA]
                out.append({"theme": t.id, "level": level, "via": via, "basis": "nodes", "source_url": carried[via[0]]})
                break
    return out


def _extract_one(
    venue: dict[str, Any], page_url: str, themes: tuple[Theme, ...], tax: Taxonomy | None,
    fetch: Fetcher, robots: dict, delay: float,
) -> dict[str, Any]:
    """Read one venue's page and call for papers; see :func:`extract_themes`."""
    get = polite_getter(fetch, robots, delay)
    out: dict[str, Any] = {"page": page_url, "cfp_url": None, "status": None, "hits": {}, "in_topics": [], "proposals": []}

    def read(html: str) -> None:
        out["hits"] = {t: dict(sorted(h.items())) for t, h in sorted(score_themes(html, themes).items())}
        out["in_topics"] = sorted(topic_themes(html, themes))

    page = get(page_url)
    if isinstance(page, str):
        out["status"] = page
    elif looks_binary(page.text):
        out["status"] = "not-html"
    else:
        cfps = find_cfp_links(page.text, page.final_url or page_url)[:1]
        if cfps:
            cfp = get(cfps[0])
            if isinstance(cfp, str):
                out["status"] = f"cfp-{cfp}"
            elif looks_binary(cfp.text):
                out["status"] = "cfp-not-html"
            else:
                out["cfp_url"], out["status"] = cfps[0], "ok"
                read(cfp.text)
        else:
            out["status"] = "no-cfp"
            read(page.text)  # for review only: not applied
    out["proposals"] = propose_themes(
        themes, venue.get("categories") or [], tax, out["hits"], out["in_topics"], out["cfp_url"]
    )
    return out


def extract_themes(
    venues: list[dict[str, Any]],
    themes: Iterable[Theme],
    tax: Taxonomy | None,
    fetch: Fetcher,
    workers: int = 1,
    delay: float = 0.0,
) -> dict[str, dict[str, Any]]:
    """Propose themes for every venue that has a link.

    Pages are found and read as in
    :func:`conftrack.categories.extract_categories`: ``robots.txt`` obeyed,
    one request at a time per host ``delay`` seconds apart, up to ``workers``
    hosts in parallel. Status per venue is ``ok`` (call for papers read),
    ``no-cfp`` (page read, for review only), ``disallowed``, ``unreachable``,
    ``http-error``, ``not-html`` (a PDF or other binary file, not read), or
    the last four prefixed ``cfp-``. Whatever the status,
    themes implied by the venue's categories are proposed.

    Args:
        venues: Venue records; those without a link are skipped.
        themes: The vocabulary.
        tax: The taxonomy, for node ancestors.
        fetch: A :data:`conftrack.linkcheck.Fetcher`.
        workers: Hosts read in parallel.
        delay: Seconds between two requests to one host.

    Returns:
        ``{venue_id: {page, cfp_url, status, hits, in_topics, proposals}}``
        sorted by venue id. ``hits`` holds vocabulary terms and counts only.
    """
    themes = tuple(themes)
    return by_host(
        venues, lambda v, url, robots: _extract_one(v, url, themes, tax, fetch, robots, delay), workers, delay
    )


def _check_proposal(vid: str, p: dict[str, Any], ids: set[str]) -> None:
    if p.get("theme") not in ids:
        raise ValueError(f"{vid}: proposed theme {p.get('theme')!r} is not in the vocabulary")
    if p.get("level") not in LEVELS:
        raise ValueError(f"{vid}: theme {p['theme']}: level {p.get('level')!r} is not one of {', '.join(LEVELS)}")
    if p.get("basis") not in ("cfp-keywords", "nodes"):
        raise ValueError(f"{vid}: theme {p['theme']}: basis {p.get('basis')!r} cannot be proposed")
    via = p.get("via")
    if not isinstance(via, list) or len(via) > MAX_VIA:
        raise ValueError(f"{vid}: theme {p['theme']}: via must be a list of at most {MAX_VIA}")


def apply_themes(
    venues: list[dict[str, Any]], proposals: dict[str, dict[str, Any]], themes: Iterable[Theme], applied_on: str
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Write theme proposals into venues.

    For each venue in ``proposals``:

    - entries with ``basis: hand`` are kept, and no proposal replaces them;
    - if the call for papers was read (status ``ok``), every other entry is
      replaced by the proposals;
    - otherwise earlier ``cfp-keywords`` entries are kept as they are, and
      ``nodes`` entries are replaced by the node proposals;
    - an entry equal to the one already stored, ``verified`` aside, keeps
      its old ``verified`` date, so re-applying is a no-op.

    Args:
        venues: Venue records (not modified).
        proposals: Output of :func:`extract_themes`, possibly edited.
        themes: The vocabulary every proposal must belong to.
        applied_on: ``YYYY-MM-DD``, written as ``verified`` on new entries.

    Returns:
        The updated venues, and a report with keys ``updated``,
        ``unchanged``, ``kept_hand`` and ``not_read`` (call not read), each a
        list of venue ids.

    Raises:
        ValueError: On a bad date, or a proposal with a theme not in the
            vocabulary, an unknown level or basis, too long a ``via``, or a
            theme proposed twice for one venue. Nothing is written then.
    """
    try:
        date.fromisoformat(applied_on)
    except ValueError:
        raise ValueError(f"apply date {applied_on!r} is not YYYY-MM-DD") from None
    order = {t.id: i for i, t in enumerate(themes)}
    for vid, p in sorted(proposals.items()):
        seen: set[str] = set()
        for q in p.get("proposals") or []:
            _check_proposal(vid, q, set(order))
            if q["theme"] in seen:
                raise ValueError(f"{vid}: theme {q['theme']} proposed twice")
            seen.add(q["theme"])

    report: dict[str, list[str]] = {"updated": [], "unchanged": [], "kept_hand": [], "not_read": []}
    out = []
    for v in venues:
        v = copy.deepcopy(v)
        p = proposals.get(v["id"])
        if p is None:
            out.append(v)
            continue
        old = v.get("themes") or []
        old_by = {e["theme"]: e for e in old}
        hand = [e for e in old if e.get("basis") == "hand"]
        taken = {e["theme"] for e in hand}
        if hand:
            report["kept_hand"].append(v["id"])
        read = p.get("status") == "ok"
        if not read:
            report["not_read"].append(v["id"])
            kept = [e for e in old if e.get("basis") == "cfp-keywords" and e["theme"] not in taken]
            taken |= {e["theme"] for e in kept}
        else:
            kept = []
        new = list(hand) + kept
        for q in p.get("proposals") or []:
            if q["theme"] in taken or (not read and q["basis"] != "nodes"):
                continue
            entry = {
                "theme": q["theme"],
                "level": q["level"],
                "via": list(q["via"]),
                "source_url": q["source_url"],
                "verified": applied_on,
                "basis": q["basis"],
            }
            prev = old_by.get(q["theme"])
            if prev is not None and {**prev, "verified": None} == {**entry, "verified": None}:
                entry["verified"] = prev["verified"]
            new.append(entry)
        new.sort(key=lambda e: order.get(e["theme"], len(order)))
        if new != old:
            report["updated"].append(v["id"])
            if new:
                v["themes"] = new
            else:
                v.pop("themes", None)
        else:
            report["unchanged"].append(v["id"])
        out.append(v)
    return out, report


REVIEW_COLUMNS = ["id", "acronym", "name", "rank", "status", "named", "related", "terms", "cfp_url", "page"]


def review_rows(venues: list[dict[str, Any]], found: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """One review row per extracted venue, best-ranked first.

    Args:
        venues: Venue records, for acronym, name and rank.
        found: Output of :func:`extract_themes`.

    Returns:
        Rows keyed by :data:`REVIEW_COLUMNS`. ``named`` and ``related`` list
        theme ids; ``terms`` reads like ``"av: autonomous driving (3)"`` for
        every keyword hit on the page read, applied or not.
    """
    rows = []
    for v in venues:
        f = found.get(v["id"])
        if f is None:
            continue
        r = _core_rank(v)
        props = f.get("proposals") or []
        rows.append(
            {
                "id": v["id"],
                "acronym": v.get("acronym") or "",
                "name": v["name"],
                "rank": r.get("value", ""),
                "status": f["status"],
                "named": "; ".join(p["theme"] for p in props if p["level"] == "named"),
                "related": "; ".join(p["theme"] for p in props if p["level"] == "related"),
                "terms": "; ".join(
                    f"{t}: " + ", ".join(f"{k} ({n})" for k, n in h.items()) for t, h in (f.get("hits") or {}).items()
                ),
                "cfp_url": f.get("cfp_url") or "",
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
