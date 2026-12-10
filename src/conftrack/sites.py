"""Find each venue's website in two openly licensed sources.

Categories are read from a conference's own call for papers, so the first step
is knowing where that call lives. CORE's export carries no websites, so this
module looks them up in:

* **ccf-deadlines** (https://github.com/ccfddl/ccf-deadlines, MIT License): one
  YAML file per conference with a link to each year's site. Gives the current
  edition's page, which is where the call for papers is.
* **Wikidata** (https://www.wikidata.org, CC0): conference-series items with an
  "official website" (P856). Gives the series homepage, which usually links to
  the current edition.

Both are matched by acronym, and acronyms collide: two unrelated conferences can
share one. So an acronym match alone is only a *weak* candidate. It becomes
*strong* when the names also agree, or, for ccf-deadlines, when the names
roughly agree and the CORE rank ccf-deadlines records equals ours. Weak
candidates are kept for review, never used unreviewed.

Nothing here touches the network; the source files are fetched separately and
read from disk, so a run is repeatable.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

import yaml

CCFDDL_URL = "https://github.com/ccfddl/ccf-deadlines"

# Words that say what kind of event or publisher it is, not which one.
_BOILERPLATE = {
    "the", "of", "on", "in", "for", "and", "a", "an",
    "international", "intl", "int", "conference", "conf", "symposium", "symp",
    "annual", "ieee", "acm", "ifip", "usenix",
}  # fmt: skip
_STRONG_NAME = 0.75  # name agreement alone
_STRONG_WITH_RANK = 0.5  # name agreement when the CORE ranks also agree


class SourceFormatError(ValueError):
    """Raised when a source file is not in the layout this module expects."""


@dataclass(frozen=True)
class CcfEntry:
    """One conference from ccf-deadlines."""

    title: str
    description: str
    core_rank: str | None
    dblp: str | None
    editions: list[tuple[int, str]]
    ref: str


@dataclass(frozen=True)
class WikidataItem:
    """One Wikidata conference series, merged from its SPARQL result rows."""

    item: str
    label: str | None
    short: str | None
    sites: list[str] = field(default_factory=list)
    dblp: str | None = None


@dataclass(frozen=True)
class SiteCandidate:
    """A possible website for a venue, with where it came from and how sure we are."""

    venue_id: str
    source: str
    url: str
    year: int | None
    strength: str
    similarity: float
    ref: str


def normalize_name(name: str) -> str:
    """Reduce a venue name to the words that identify it.

    Lower-cases, turns punctuation into spaces, and drops years, ordinals and
    boilerplate words such as "International" and "Conference".

    Examples:
        >>> normalize_name("Proc. 3rd Intl. Conf. on Data & Code, 2026")
        'proc data code'
    """
    s = name.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    words = [w for w in s.split() if w not in _BOILERPLATE and not re.fullmatch(r"\d+(st|nd|rd|th)?", w)]
    return " ".join(words)


def acronym_key(acronym: str) -> str:
    """Reduce an acronym to a comparison key.

    Upper-cases, drops punctuation and spaces, then drops a leading publisher
    prefix (IEEE, ACM, or both), so "USENIX-Security" meets "USENIX Security",
    "SP" meets "S&P" and "CGO" meets "IEEE/ACM CGO". A key that would become
    empty is left whole. Variants this joins are only candidates: the name
    check in :func:`find_sites` still decides whether they are the same venue.

    Examples:
        >>> acronym_key("IEEE/ACM CGO")
        'CGO'
    """
    key = re.sub(r"[^A-Z0-9]+", "", acronym.upper())
    stripped = re.sub(r"^(IEEEACM|ACMIEEE|IEEE|ACM)", "", key)
    return stripped or key


def name_similarity(a: str, b: str) -> float:
    """Return how alike two venue names are, from 0 to 1, after normalizing both.

    Examples:
        >>> name_similarity("ACM Conference on Code", "International Conference on Code")
        1.0
    """
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def load_ccfddl(root: Path) -> list[CcfEntry]:
    """Read every conference file under ``root/conference/<area>/*.yml``.

    Args:
        root: A checkout of the ccf-deadlines repository.

    Returns:
        Entries in path order, each with its editions sorted by year.

    Raises:
        SourceFormatError: If ``root`` has no ``conference`` folder, or a file
            is not a list of conference mappings.
    """
    root = Path(root)
    conf = root / "conference"
    if not conf.is_dir():
        raise SourceFormatError(f"{root}: no 'conference' folder; is this a ccf-deadlines checkout?")
    out = []
    for path in sorted(conf.glob("*/*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise SourceFormatError(f"{path}: expected a list of conferences")
        for e in data:
            if not isinstance(e, dict) or "title" not in e:
                raise SourceFormatError(f"{path}: entry without a title")
            editions = sorted(
                (int(c["year"]), str(c["link"])) for c in e.get("confs") or [] if c.get("year") and c.get("link")
            )
            out.append(
                CcfEntry(
                    title=str(e["title"]).strip(),
                    description=str(e.get("description") or "").strip(),
                    core_rank=(e.get("rank") or {}).get("core"),
                    dblp=e.get("dblp"),
                    editions=editions,
                    ref=path.relative_to(root).as_posix(),
                )
            )
    return out


def load_wikidata(path: Path) -> list[WikidataItem]:
    """Read a Wikidata SPARQL JSON result and merge its rows per item.

    The query returns one row per combination of optional values, so an item
    with two websites appears twice; rows are merged by item URI.

    Raises:
        SourceFormatError: If the file is not a SPARQL JSON result.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        rows = data["results"]["bindings"]
    except (KeyError, TypeError):
        raise SourceFormatError(f"{path}: not a SPARQL JSON result") from None
    merged: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = row["item"]["value"]
        m = merged.setdefault(item, {"label": None, "short": None, "sites": set(), "dblp": None})
        for key in ("label", "short", "dblp"):
            if key in row and m[key] is None:
                m[key] = row[key]["value"].strip()
        if "site" in row:
            m["sites"].add(row["site"]["value"].strip())
    return [
        WikidataItem(item=k, label=v["label"], short=v["short"], sites=sorted(v["sites"]), dblp=v["dblp"])
        for k, v in sorted(merged.items())
    ]


def _current_rank(venue: dict[str, Any]) -> str | None:
    for r in venue.get("ranks", []):
        if r.get("system") == "core" and r.get("current"):
            return str(r.get("value"))
    return None


def _strength(sim: float, ranks_agree: bool) -> str:
    if sim >= _STRONG_NAME or (ranks_agree and sim >= _STRONG_WITH_RANK):
        return "strong"
    return "weak"


def find_sites(
    venues: Iterable[dict[str, Any]],
    ccf: Iterable[CcfEntry],
    wikidata: Iterable[WikidataItem],
) -> list[SiteCandidate]:
    """Match venues to website candidates by acronym, graded by name and rank.

    Args:
        venues: Venue records; those without an acronym are skipped.
        ccf: Entries from :func:`load_ccfddl`.
        wikidata: Items from :func:`load_wikidata`.

    Returns:
        Candidates sorted by venue, source, strength (strong first) and URL, so
        the output does not depend on input order.
    """
    ccf_by: dict[str, list[CcfEntry]] = {}
    for e in ccf:
        ccf_by.setdefault(acronym_key(e.title), []).append(e)
    wd_by: dict[str, list[WikidataItem]] = {}
    for w in wikidata:
        if w.short:
            wd_by.setdefault(acronym_key(w.short), []).append(w)

    out: set[SiteCandidate] = set()
    for v in venues:
        acr = acronym_key(v.get("acronym") or "")
        if not acr:
            continue
        rank = _current_rank(v)
        for e in ccf_by.get(acr, []):
            if not e.editions:
                continue
            year, link = e.editions[-1]
            sim = name_similarity(v["name"], e.description)
            agree = rank is not None and e.core_rank == rank
            out.add(SiteCandidate(v["id"], "ccf-deadlines", link, year, _strength(sim, agree), round(sim, 2), e.ref))
        for w in wd_by.get(acr, []):
            sim = name_similarity(v["name"], w.label or "")
            for site in w.sites:
                out.add(SiteCandidate(v["id"], "wikidata", site, None, _strength(sim, False), round(sim, 2), w.item))
    order = {"strong": 0, "weak": 1}
    return sorted(out, key=lambda c: (c.venue_id, c.source, order[c.strength], c.url))


SOURCES = {
    "ccf-deadlines": {"url": CCFDDL_URL, "license": "MIT"},
    "wikidata": {"url": "https://www.wikidata.org", "license": "CC0-1.0"},
}


def candidates_document(candidates: Iterable[SiteCandidate]) -> dict[str, Any]:
    """Arrange candidates as the review file: sources, counts, then per-venue lists.

    Carries no run date, so re-running on the same inputs writes identical bytes.

    Examples:
        >>> c = SiteCandidate("x", "wikidata", "https://x.org/", None, "strong", 1.0, "Q1")
        >>> candidates_document([c])["summary"]
        {'venues': 1, 'with_strong': 1, 'weak_only': 0}
    """
    per: dict[str, list[dict[str, Any]]] = {}
    for c in candidates:
        per.setdefault(c.venue_id, []).append(
            {"source": c.source, "url": c.url, "year": c.year, "strength": c.strength, "similarity": c.similarity, "ref": c.ref}
        )
    strong = sum(1 for cs in per.values() if any(c["strength"] == "strong" for c in cs))
    return {
        "sources": SOURCES,
        "summary": {"venues": len(per), "with_strong": strong, "weak_only": len(per) - strong},
        "venues": dict(sorted(per.items())),
    }
