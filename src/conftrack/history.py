"""Past editions and acceptance rates from ccf-deadlines (card #12).

`seed_deadlines` keeps a venue's current and next edition. This module fills
in the editions before them, so a venue page can show how its deadlines,
location and acceptance rate changed from year to year.

Two files of a ccf-deadlines checkout are read per venue: its series file
(``conference/<area>/<name>.yml``), the same file `seed_deadlines` uses, and
the acceptance file of the same name (``accept_rates/<area>/<name>.yml``).
Each acceptance row names where its counts were first published; that page is
kept as the row's ``source_url``, and the ccf-deadlines file as its
``via_url`` (see 'Acceptance rates' in
``docs/adr/0001-data-sources-and-licensing.md``).
"""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

from conftrack.deadlines import (
    CCF_BLOB,
    UnknownTimezone,
    _ccf_path,
    _load,
    _passed,
    _series_for,
    timeline_deadlines,
)

PLACEHOLDERS = {"", "tbd", "tba", "n/a", "none"}
"""Places ccf-deadlines uses for "not yet known". They are not locations."""

REPORT_KEYS = ("added", "updated", "no_dates", "bad_timezone", "acceptance_unplaced", "acceptance_unsourced", "acceptance_invalid")


def _place(conf: dict[str, Any]) -> str | None:
    place = str(conf.get("place") or "").strip()
    return None if place.lower() in PLACEHOLDERS else place


def _acceptance_rows(root: Path, series_path: Path, title: str) -> list[dict[str, Any]]:
    rel = series_path.relative_to(root / "conference")
    path = root / "accept_rates" / rel
    if not path.exists():
        return []
    for s in _load(path):
        if str(s.get("title")) == title:
            return [dict(r, via_url=f"{CCF_BLOB}/accept_rates/{rel.as_posix()}") for r in s.get("accept_rates") or []]
    return []


def _valid_counts(row: dict[str, Any]) -> bool:
    sub, acc = row.get("submitted"), row.get("accepted")
    ints = isinstance(sub, int) and isinstance(acc, int) and not isinstance(sub, bool) and not isinstance(acc, bool)
    return ints and sub >= 1 and 0 <= acc <= sub


def seed_history(
    venues: list[dict[str, Any]], ccf_root: Path, today: date
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Add past editions, locations and acceptance counts from ccf-deadlines.

    For each venue with an edition sourced from a ccf-deadlines series file:

    - every past edition in that series (all its dates passed by ``today``)
      that the venue lacks is added, with its link, place and deadlines, as
      `seed_deadlines` would write them;
    - an edition without a location gets the series' place for its year; a
      location already there is never replaced;
    - an edition gets the acceptance counts for its year, if the row names
      its source and the counts are possible.

    Nothing is added for future editions; those are `seed_deadlines`' work.

    Args:
        venues: Venue records; not modified.
        ccf_root: A checkout of the ccf-deadlines repository.
        today: Written as ``verified`` on what is added, and the date against
            which "all dates have passed" is judged.

    Returns:
        ``(updated, report)``: changed venues only, and lists of
        ``"<id> <year>"`` under ``added`` (new past editions), ``updated``
        (location or acceptance added to an edition), ``no_dates`` (a past
        edition with only TBD dates, not added: `seed_deadlines` would
        otherwise estimate dates for it), ``bad_timezone`` (a zone that
        cannot be turned into a UTC offset), ``acceptance_unplaced`` (counts
        for a year with no edition), ``acceptance_unsourced`` (a row naming no
        source) and ``acceptance_invalid`` (more accepted than submitted, or
        not whole numbers).

    Examples:
        >>> seed_history([], Path("."), date(2026, 12, 11))
        ([], {'added': [], 'updated': [], 'no_dates': [], 'bad_timezone': [], 'acceptance_unplaced': [], 'acceptance_unsourced': [], 'acceptance_invalid': []})
    """
    report: dict[str, list[str]] = {k: [] for k in REPORT_KEYS}
    updated = []
    for v in sorted(venues, key=lambda v: v["id"]):
        ccf_eds = [e for e in v.get("editions") or [] if _ccf_path(ccf_root, e.get("source_url", ""))]
        if not ccf_eds:
            continue
        # The newest edition the series file actually lists: seed_deadlines'
        # estimate for next year shares the file but is not in it yet.
        series = anchor = path = None
        for e in sorted(ccf_eds, key=lambda e: e["year"], reverse=True):
            p = _ccf_path(ccf_root, e["source_url"])
            if p is not None and p.exists():
                series = _series_for(_load(p), e["year"], e.get("url"))
                if series is not None:
                    anchor, path = e, p
                    break
        if series is None:
            continue
        new = copy.deepcopy(v)
        eds = {e["year"]: e for e in new["editions"]}
        changed: set[int] = set()

        for conf in sorted(series.get("confs") or [], key=lambda c: c["year"]):
            year = int(conf["year"])
            ed = eds.get(year)
            if ed is None:
                try:
                    dl, _ = timeline_deadlines(conf)
                except UnknownTimezone:
                    report["bad_timezone"].append(f"{v['id']} {year}")
                    continue
                if not dl:
                    if year < today.year:
                        report["no_dates"].append(f"{v['id']} {year}")
                    continue
                if not _passed(dl, today):
                    continue
                ed = {"year": year}
                if conf.get("link"):
                    ed["url"] = str(conf["link"])
                if _place(conf):
                    ed["location"] = _place(conf)
                ed.update(source_url=anchor["source_url"], verified=today.isoformat(), deadlines=dl)
                eds[year] = ed
                new["editions"].append(ed)
                report["added"].append(f"{v['id']} {year}")
            elif ed.get("source_url") == anchor["source_url"] and "location" not in ed and _place(conf):
                ed["location"] = _place(conf)
                changed.add(year)

        for row in _acceptance_rows(ccf_root, path, str(series.get("title"))):
            key = f"{v['id']} {row.get('year')}"
            ed = eds.get(row.get("year"))
            if not row.get("source"):
                report["acceptance_unsourced"].append(key)
            elif not _valid_counts(row):
                report["acceptance_invalid"].append(key)
            elif ed is None:
                report["acceptance_unplaced"].append(key)
            else:
                acc = {"submitted": row["submitted"], "accepted": row["accepted"], "source_url": str(row["source"]), "via_url": row["via_url"]}
                if ed.get("acceptance") != acc:
                    ed["acceptance"] = acc
                    changed.add(ed["year"])

        added = {int(k.rsplit(" ", 1)[1]) for k in report["added"] if k.rsplit(" ", 1)[0] == v["id"]}
        report["updated"] += [f"{v['id']} {y}" for y in sorted(changed - added)]
        new["editions"].sort(key=lambda e: e["year"])
        if new != v:
            updated.append(new)
    for k in REPORT_KEYS:
        report[k].sort()
    return updated, report
