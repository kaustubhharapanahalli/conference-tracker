"""Import the CORE portal CSV export into one YAML file per venue.

The export has no header row and nine columns per row::

    id, title, acronym, source edition, rank, Yes/No flag, FoR code 1, FoR code 2, FoR code 3

The Yes/No column is checked for format but not stored: its meaning is not
documented anywhere CORE publishes (see ``docs/data-sources/core.md``).

Re-importing is safe. A venue is matched to its existing file by CORE id, not by
file name, and only the fields CORE owns are rewritten: ``name``, ``acronym``,
``for_codes``, ``core`` and the ``core`` entries of ``ranks``. Anything added by
hand or by other importers (categories, tracks, editions, other rank systems)
is kept. Venues that disappear from the CSV are reported, never deleted.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Iterable

from conftrack.ranks import UnknownRankLabel, normalize_core_rank
from conftrack.schema import validate_collection
from conftrack.store import load_venues, write_venue

CURRENT_EDITION = "ICORE2026"
# Names the public page, never our local copy: venue files are committed.
CORE_SOURCE = "ICORE Conference Rankings, http://portal.core.edu.au/conf-ranks"
CORE_OWNED = ("name", "acronym", "for_codes", "core")


class CoreImportError(ValueError):
    """Raised when the CORE export cannot be imported faithfully."""


@dataclass(frozen=True)
class CoreRow:
    """One parsed row of the CORE export."""

    core_id: int
    title: str
    acronym: str | None
    edition: str
    rank_raw: str
    flag_yes_no: str
    for_codes: list[str] = field(default_factory=list)


def slugify(text: str, max_len: int = 60) -> str:
    """Make a lower-case, hyphen-separated ASCII slug.

    Args:
        text: Any text, e.g. an acronym or title.
        max_len: Longest slug returned; cut at a hyphen boundary.

    Returns:
        The slug, possibly empty if ``text`` has no ASCII letters or digits.

    Examples:
        >>> slugify("IEEE InfoVis")
        'ieee-infovis'
    """
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rsplit("-", 1)[0] if "-" in slug[:max_len] else slug[:max_len]
    return slug


def parse_core_csv(fh: IO[str]) -> list[CoreRow]:
    """Parse the CORE export, refusing anything that does not look like it.

    Args:
        fh: Open text handle on the CSV.

    Returns:
        One :class:`CoreRow` per line, in file order.

    Raises:
        CoreImportError: On a wrong column count, a non-integer or duplicate
            id, an empty title, a flag other than Yes/No, or an unknown rank.
    """
    out: list[CoreRow] = []
    seen: set[int] = set()
    for lineno, cells in enumerate(csv.reader(fh), start=1):
        if len(cells) != 9:
            raise CoreImportError(f"line {lineno}: expected 9 columns, found {len(cells)}")
        raw_id, title, acronym, edition, rank, flag, *codes = (c.strip() for c in cells)
        try:
            core_id = int(raw_id)
        except ValueError:
            raise CoreImportError(f"line {lineno}: id {raw_id!r} is not an integer") from None
        if core_id in seen:
            raise CoreImportError(f"line {lineno}: duplicate core id {core_id}")
        seen.add(core_id)
        if not title:
            raise CoreImportError(f"line {lineno} (core id {core_id}): empty title")
        if flag not in ("Yes", "No"):
            raise CoreImportError(f"line {lineno} (core id {core_id}): column 6 is {flag!r}, expected Yes/No")
        try:
            normalize_core_rank(rank)
        except UnknownRankLabel as e:
            raise CoreImportError(f"line {lineno} (core id {core_id}): {e}") from None
        out.append(CoreRow(core_id, title, acronym or None, edition, rank, flag, [c for c in codes if c]))
    return out


def assign_ids(rows: Iterable[CoreRow]) -> dict[int, str]:
    """Choose a venue id for every row.

    The slug of the acronym is used, or of the title when there is no acronym.
    When two or more rows would share a slug, every one of them gets
    ``-core<id>`` appended, so no venue silently owns a contested name and the
    result does not depend on row order.

    Args:
        rows: Parsed CORE rows.

    Returns:
        Mapping of CORE id to venue id.
    """
    rows = list(rows)
    base = {r.core_id: slugify(r.acronym or "") or slugify(r.title) or f"core{r.core_id}" for r in rows}
    counts = Counter(base.values())
    return {cid: (f"{s}-core{cid}" if counts[s] > 1 else s) for cid, s in base.items()}


def _core_rank(row: CoreRow, current_edition: str) -> dict[str, Any]:
    r = normalize_core_rank(row.rank_raw)
    rank: dict[str, Any] = {
        "system": "core",
        "value": r.value,
        "kind": r.kind,
        "edition": row.edition,
        "current": row.edition == current_edition,
        "raw": r.raw,
    }
    if r.country:
        rank["country"] = r.country
    if r.note:
        rank["note"] = r.note
    rank["source"] = CORE_SOURCE
    return rank


def row_to_venue(row: CoreRow, venue_id: str, current_edition: str = CURRENT_EDITION) -> dict[str, Any]:
    """Build the CORE-owned part of a venue record from one row.

    Args:
        row: The parsed row.
        venue_id: Id chosen by :func:`assign_ids`.
        current_edition: CORE edition treated as current.

    Returns:
        A venue dict with ``id``, ``name``, ``acronym``, ``type``, optional
        ``for_codes``, ``core`` (the CORE id) and one CORE rank.
    """
    venue: dict[str, Any] = {
        "id": venue_id,
        "name": row.title,
        "acronym": row.acronym,
        "type": "conference",
    }
    if row.for_codes:
        venue["for_codes"] = list(row.for_codes)
    venue["core"] = {"id": row.core_id}
    venue["ranks"] = [_core_rank(row, current_edition)]
    return venue


def _merge(existing: dict[str, Any], fresh: dict[str, Any]) -> dict[str, Any]:
    """Overlay CORE-owned fields of ``fresh`` onto ``existing``, keeping the rest."""
    merged = dict(existing)
    for key in CORE_OWNED:
        if key in fresh:
            merged[key] = fresh[key]
        else:
            merged.pop(key, None)
    other_ranks = [r for r in existing.get("ranks", []) if r.get("system") != "core"]
    merged["ranks"] = fresh["ranks"] + other_ranks
    return merged


@dataclass
class ImportReport:
    """What an import did. ``orphaned`` lists venue ids no longer in the CSV."""

    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    orphaned: list[str] = field(default_factory=list)


def import_core(csv_path: Path, venues_dir: Path, current_edition: str = CURRENT_EDITION) -> ImportReport:
    """Import the CORE export into ``venues_dir``, merging with existing files.

    Every resulting record is validated before anything is written, so a bad
    import leaves the directory untouched.

    Args:
        csv_path: The CORE CSV export.
        venues_dir: Directory of ``<id>.yaml`` venue files.
        current_edition: CORE edition treated as current.

    Returns:
        An :class:`ImportReport`.

    Raises:
        CoreImportError: If the CSV is malformed, or if an existing file with
            a different CORE id already uses an id this import needs.
    """
    with open(csv_path, encoding="utf-8", newline="") as fh:
        rows = parse_core_csv(fh)
    ids = assign_ids(rows)

    venues_dir.mkdir(parents=True, exist_ok=True)
    existing = load_venues(venues_dir)
    by_core: dict[int, dict[str, Any]] = {}
    by_id = {v["id"]: v for v in existing}
    for v in existing:
        if "core" in v:
            by_core[v["core"]["id"]] = v

    report = ImportReport()
    planned: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for row in rows:
        fresh = row_to_venue(row, ids[row.core_id], current_edition)
        old = by_core.get(row.core_id)
        if old is not None:
            fresh["id"] = old["id"]  # an existing file keeps its id
            planned.append((_merge(old, fresh), old))
        else:
            clash = by_id.get(fresh["id"])
            if clash is not None:
                raise CoreImportError(
                    f"id {fresh['id']!r} for core id {row.core_id} is already used by "
                    f"{clash.get('core', {}).get('id', 'a non-CORE venue')}"
                )
            planned.append((fresh, None))

    untouched = [v for v in existing if "core" not in v or v["core"]["id"] not in {r.core_id for r in rows}]
    validate_collection([new for new, _ in planned] + untouched)

    for new, old in planned:
        if old is None:
            write_venue(venues_dir, new)
            report.created.append(new["id"])
        elif new != old:
            write_venue(venues_dir, new)
            report.updated.append(new["id"])
        else:
            report.unchanged.append(new["id"])
    report.orphaned = sorted(v["id"] for v in untouched if "core" in v)
    return report


def group_counts(venues: Iterable[dict[str, Any]]) -> dict[str, Counter]:
    """Count CORE rank values per edition, for reports and sanity checks."""
    out: dict[str, Counter] = defaultdict(Counter)
    for v in venues:
        for r in v.get("ranks", []):
            if r["system"] == "core":
                out[r["edition"]][r["value"]] += 1
    return dict(out)
