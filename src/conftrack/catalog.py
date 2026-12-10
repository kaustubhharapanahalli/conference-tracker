"""The catalog of venues that have no website yet, and importing links typed into it (card #5).

The site lists only venues with a checked link. Every other venue goes into a
CSV catalog that can be searched and sorted in any spreadsheet. A ``url`` typed
into a row is written to that venue by :func:`add_links`. Regenerating the
catalog keeps what was typed, so it is safe to refresh it after a new
``find-sites`` or ``check-links`` run.
"""

from __future__ import annotations

import copy
import csv
import re
from pathlib import Path
from typing import Any, Iterable

CATALOG_COLUMNS = ["id", "acronym", "name", "rank", "edition", "hints", "url", "note"]
"""Columns of the catalog CSV. ``url`` and ``note`` are for the reader to fill in."""

_TIER = {"A*": 0, "A": 1, "B": 2, "C": 3}
_HTTP = re.compile(r"^https?://[^\s/]+\.[^\s]+$")


def has_link(venue: dict[str, Any]) -> bool:
    """Whether a venue has a homepage or an edition with a URL.

    Examples:
        >>> has_link({"homepage": {"url": "https://x.org"}}), has_link({"editions": [{"year": 2026}]})
        (True, False)
    """
    return bool(venue.get("homepage")) or any(e.get("url") for e in venue.get("editions", []))


def _core_rank(venue: dict[str, Any]) -> dict[str, Any]:
    ranks = [r for r in venue.get("ranks", []) if r.get("system") == "core"]
    return next((r for r in ranks if r.get("current")), ranks[0] if ranks else {})


def _hints(vid: str, candidates: dict, checks: dict) -> str:
    """Links found earlier but not used: weak matches and strong ones that failed their check."""
    out = []
    for c in candidates.get(vid, []):
        if c.get("strength") == "weak":
            out.append((c["url"], "weak match"))
    for c in checks.get(vid, []):
        if c["status"] != "ok":
            out.append((c["url"], f"{c['status']} {c['http']}" if c.get("http") else c["status"]))
    seen, parts = set(), []
    for url, why in out:
        if url not in seen:
            seen.add(url)
            parts.append(f"{url} ({why})")
    return "; ".join(parts)


def catalog_rows(
    venues: Iterable[dict[str, Any]],
    candidates: dict[str, list[dict[str, Any]]],
    checks: dict[str, list[dict[str, Any]]],
    previous: Iterable[dict[str, str]] = (),
) -> list[dict[str, str]]:
    """Build catalog rows for every venue without a link.

    Rows are ordered by current ICORE2026 rank first, then tier (A*, A, B, C,
    other), then acronym, so the most-wanted gaps are at the top.

    Args:
        venues: Venue records.
        candidates: The ``venues`` mapping of a ``find-sites`` output (may be empty).
        checks: The ``venues`` mapping of a ``check-links`` output (may be empty).
        previous: Rows of an earlier catalog; their ``url`` and ``note`` are kept.

    Returns:
        One dict per venue, keys in :data:`CATALOG_COLUMNS` order.
    """
    kept = {r["id"]: r for r in previous}
    rows = []
    for v in venues:
        if has_link(v):
            continue
        r = _core_rank(v)
        old = kept.get(v["id"], {})
        rows.append(
            {
                "id": v["id"],
                "acronym": v.get("acronym") or "",
                "name": v["name"],
                "rank": r.get("value", ""),
                "edition": r.get("edition", ""),
                "hints": _hints(v["id"], candidates, checks),
                "url": (old.get("url") or "").strip(),
                "note": old.get("note") or "",
            }
        )

    def key(row):
        current = 0 if row["edition"] == "ICORE2026" else 1
        return (current, _TIER.get(row["rank"], 9), row["acronym"].lower(), row["id"])

    return sorted(rows, key=key)


def write_catalog(path: Path, rows: list[dict[str, str]]) -> None:
    """Write catalog rows as UTF-8 CSV with a header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CATALOG_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def read_catalog(path: Path) -> list[dict[str, str]]:
    """Read a catalog CSV; a missing file reads as no rows."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def add_links(
    venues: list[dict[str, Any]], rows: Iterable[dict[str, str]], entered_on: str
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Write links typed into catalog rows as each venue's ``homepage``.

    A typed link is its own source, so ``source_url`` equals ``url`` and
    ``verified`` is the date it was entered. Venues that already have a link
    are left alone and reported. Blank rows are skipped.

    Args:
        venues: Venue records; not modified.
        rows: Catalog rows with ``id`` and ``url``.
        entered_on: Date the links were entered, ``YYYY-MM-DD``.

    Returns:
        Updated copies of the venues, and a report with sorted lists
        ``added``, ``skipped_has_link`` and ``unknown_id``.

    Raises:
        ValueError: If a typed URL is not an http(s) URL. Nothing is written
            in that case, so one bad row cannot leave a half-applied file set.
    """
    typed = {}
    for r in rows:
        url = (r.get("url") or "").strip()
        if not url:
            continue
        if not _HTTP.match(url):
            raise ValueError(f"row {r.get('id')}: {url!r} is not an http(s) URL")
        typed[r["id"]] = url
    by_id = {v["id"]: v for v in venues}
    report: dict[str, list[str]] = {"added": [], "skipped_has_link": [], "unknown_id": sorted(i for i in typed if i not in by_id)}
    out = []
    for v in venues:
        v = copy.deepcopy(v)
        url = typed.get(v["id"])
        if url:
            if has_link(v):
                report["skipped_has_link"].append(v["id"])
            else:
                v["homepage"] = {"url": url, "source_url": url, "verified": entered_on}
                report["added"].append(v["id"])
        out.append(v)
    return out, {k: sorted(x) for k, x in report.items()}
