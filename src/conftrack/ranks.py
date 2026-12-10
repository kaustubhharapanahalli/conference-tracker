"""Normalize the free-text rank labels found in the CORE portal export.

The CORE CSV carries about sixty distinct spellings for a handful of rank
kinds: the tiers ``A*``/``A``/``B``/``C``, national and regional venues
(``National: USA``, ``National(Spain)``, ``Regional - Baltic``), Australasian
venues, and bookkeeping labels such as ``Unranked`` or ``Journal Published``.

Every label maps to a canonical ``value`` and a ``kind`` so the site can filter
on them, and the original text is kept in ``raw``. A label that matches none of
the known patterns raises :class:`UnknownRankLabel` instead of falling back to a
default: a new spelling in a future CORE export must be looked at by a person,
not silently bucketed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TIERS = ("A*", "A", "B", "C")

# Spelling fixes and expansions for country names in "National: <country>".
# Keys are lower-case. Anything not listed is title-cased (or kept if already
# an all-caps abbreviation such as USA or UK).
_COUNTRY_FIXES = {
    "s. korea": "South Korea",
    "czecholslovakia": "Czechoslovakia",
}


class UnknownRankLabel(ValueError):
    """Raised when a CORE rank label matches no known pattern."""


@dataclass(frozen=True)
class CoreRank:
    """A normalized CORE rank label.

    Attributes:
        value: Canonical label, e.g. ``"A*"``, ``"National"``, ``"Unranked"``.
        kind: One of ``tier``, ``national``, ``regional``, ``australasian``,
            ``unranked``, ``journal-published``, ``multiconference``,
            ``other`` or ``unspecified``.
        raw: The label exactly as it appeared in the source.
        country: Country (for ``national``) or region (for ``regional``), if
            the label names one.
        note: Qualifier after ``unranked:``, e.g. ``"merged"``.
    """

    value: str
    kind: str
    raw: str
    country: str | None = None
    note: str | None = None


def _country(text: str) -> str:
    t = text.strip()
    fixed = _COUNTRY_FIXES.get(t.lower())
    if fixed:
        return fixed
    if t.isupper():
        return t
    return t.title()


_NATIONAL = re.compile(r"^national\s*(?:[:(]\s*|\s+)(?P<c>[^)]+?)\)?$", re.IGNORECASE)
_REGIONAL = re.compile(r"^regional\s*(?:[:\-]\s*)(?P<r>.+)$", re.IGNORECASE)
_AUSTRALASIAN = re.compile(r"^australasian(?:\s+(?P<t>[BC]))?$", re.IGNORECASE)
_UNRANKED = re.compile(r"^unranked(?:\s*:\s*(?P<n>.+))?$", re.IGNORECASE)


def normalize_core_rank(raw: str) -> CoreRank:
    """Map one CORE rank label to its canonical form.

    Args:
        raw: The rank cell from the CORE CSV export.

    Returns:
        The normalized rank, with the original text in ``raw``.

    Raises:
        UnknownRankLabel: If the label matches no known pattern.

    Examples:
        >>> normalize_core_rank("National: S. Korea").country
        'South Korea'
    """
    label = raw.strip()
    low = label.lower()

    if label in TIERS:
        return CoreRank(label, "tier", raw)
    if label == "":
        return CoreRank("Unspecified", "unspecified", raw)
    if low == "national":
        return CoreRank("National", "national", raw)
    if low in ("regional", "national/regional"):
        return CoreRank("Regional", "regional", raw)
    if m := _NATIONAL.match(label):
        return CoreRank("National", "national", raw, country=_country(m["c"]))
    if m := _REGIONAL.match(label):
        return CoreRank("Regional", "regional", raw, country=m["r"].strip())
    if m := _AUSTRALASIAN.match(label):
        value = "Australasian" + (f" {m['t'].upper()}" if m["t"] else "")
        return CoreRank(value, "australasian", raw)
    if m := _UNRANKED.match(label):
        return CoreRank("Unranked", "unranked", raw, note=m["n"].strip() if m["n"] else None)
    if low == "journal published":
        return CoreRank("Journal Published", "journal-published", raw)
    if low == "multiconference":
        return CoreRank("Multiconference", "multiconference", raw)
    # "TBR" is "to be ranked": CSE venues added in 2023 for the 2026 round
    # (CORE's "CSE conferences to be ranked next round"; see docs/data-sources/core.md). "L" has no
    # explanation on record. Both kept verbatim.
    if label in ("TBR", "L"):
        return CoreRank(label, "other", raw)
    raise UnknownRankLabel(f"unrecognised CORE rank label: {raw!r}")
