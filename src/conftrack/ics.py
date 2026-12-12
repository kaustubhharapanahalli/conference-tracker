"""Calendar feeds (card #9): venue deadlines as iCalendar files, built with the site.

One feed per venue holds every deadline kind; one feed per taxonomy area holds
the abstract and full-paper deadlines of the venues in that area or below it
that have a current CORE rank, which is what the site shows by default.

Choices made for calendar clients, with the rule each follows (RFC 5545):

- Times are written in UTC (``DTSTART:20270123T115959Z``). Each deadline
  already names one instant through its offset, so no ``VTIMEZONE`` is needed,
  and clients show it in the reader's own zone.
- A deadline is an instant, so an event has ``DTSTART`` and no ``DTEND``
  (3.6.1: it then ends at its start). It is ``TRANSPARENT``: it does not
  block time.
- ``UID`` is venue, year, kind and the deadline's position among that kind in
  its edition. It does not contain the date, so when a date moves, a
  subscribed calendar updates the event rather than adding a second one.
- ``DTSTAMP`` is the build date, not the time of the run, so the same data
  always gives the same bytes.
- Estimated dates are ``STATUS:TENTATIVE`` and say so in the title.
"""

from __future__ import annotations

import re
from pathlib import Path
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from conftrack.taxonomy import Taxonomy

PRODID = "-//conftrack//Conference Tracker//EN"

# Labels as the site shows them (site/countdown.js), in round order.
KIND_LABELS = {
    "abstract": "Abstract",
    "paper": "Full paper",
    "supplementary": "Supplementary",
    "rebuttal-start": "Rebuttal opens",
    "rebuttal-end": "Rebuttal closes",
    "notification": "Notification",
    "camera-ready": "Camera-ready",
    "other": "Other",
}
SUBMISSION_KINDS = ("abstract", "paper")

_DUE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})$")
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def escape(text: str) -> str:
    r"""Escape a TEXT value (RFC 5545, 3.3.11).

    Examples:
        >>> escape("Cycle 1; abstract, AoE")
        'Cycle 1\\; abstract\\, AoE'
    """
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line: str) -> list[str]:
    """Split a content line into parts of at most 75 octets (RFC 5545, 3.1).

    Continuation parts start with one space. A multi-octet character is never
    split across parts.

    Examples:
        >>> fold("SUMMARY:ICML")
        ['SUMMARY:ICML']
        >>> [len(p) for p in fold("X:" + "a" * 100)]
        [75, 28]
    """
    parts: list[str] = []
    current, size, limit = "", 0, 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            parts.append(current)
            current, size, limit = " ", 1, 75
        current += ch
        size += n
    parts.append(current)
    return parts


def _instant(due: str) -> datetime:
    if not _DUE.match(due):
        raise ValueError(f"deadline time needs an explicit UTC offset: {due!r}")
    return datetime.fromisoformat(due.replace("Z", "+00:00"))


def _zone_name(minutes: int) -> str:
    if minutes == -720:
        return "AoE"
    if minutes == 0:
        return "UTC"
    a = abs(minutes)
    mm = f":{a % 60:02d}" if a % 60 else ""
    return f"UTC{'−' if minutes < 0 else '+'}{a // 60}{mm}"


def stated(due: str, label: str | None = None) -> str:
    """A deadline on the venue's own wall clock, as the site shows it.

    Examples:
        >>> stated("2027-01-22T23:59:59-12:00")
        'Fri 22 Jan 2027, 23:59 AoE'
        >>> stated("2026-12-25T17:00:00-08:00", "PT")
        'Fri 25 Dec 2026, 17:00 PT (UTC−8)'
    """
    t = _instant(due)
    offset = t.utcoffset()
    zone = _zone_name(round(offset.total_seconds() / 60) if offset else 0)
    if label and not re.match(r"^(AoE|UTC.*)$", label) and zone != "AoE":
        zone = f"{label} ({zone})"
    return f"{_WEEKDAYS[t.weekday()]} {t.day} {_MONTHS[t.month - 1]} {t.year}, {t:%H:%M} {zone}"


FEED_HISTORY = timedelta(days=365)
"""Editions whose deadlines all fell longer than this before the build are left out of feeds."""


def _utc(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _website(venue: dict[str, Any], edition: dict[str, Any]) -> str | None:
    if edition.get("url"):
        return edition["url"]
    eds = sorted((e for e in venue.get("editions", []) if e.get("url")), key=lambda e: e["year"])
    if eds:
        return eds[-1]["url"]
    return (venue.get("homepage") or {}).get("url")


def venue_events(venue: dict[str, Any], generated: str, kinds: tuple[str, ...] | None = None) -> list[list[str]]:
    """Return one event per deadline of a venue, as unfolded content lines.

    Editions whose deadlines all fell more than `FEED_HISTORY` before
    ``generated`` are left out: they are kept for the venue page's history.

    Args:
        venue: A validated venue record.
        generated: Build date (ISO 8601), used as every event's ``DTSTAMP``.
        kinds: Deadline kinds to keep; all when omitted.

    Returns:
        A list of events, each a list of ``NAME:value`` lines without
        ``BEGIN``/``END``, in the venue file's order.

    Raises:
        ValueError: If a deadline has an unknown kind or a time without an
            offset. The schema rejects both; this guards the feed on its own.
    """
    stamp = _utc(datetime.fromisoformat(generated).replace(tzinfo=timezone.utc))
    name = venue.get("acronym") or venue["name"]
    events = []
    horizon = datetime.fromisoformat(generated).replace(tzinfo=timezone.utc) - FEED_HISTORY
    for ed in venue.get("editions", []):
        # Past editions are imported for the venue page's history; a feed
        # keeps only the last year, so subscribing does not flood a calendar.
        dues = [datetime.fromisoformat(d["due"]) for d in ed.get("deadlines", [])]
        if dues and all(t.tzinfo is not None and t < horizon for t in dues):  # no offset: refused below
            continue
        seen: Counter[str] = Counter()
        for d in ed.get("deadlines", []):
            kind = d["kind"]
            if kind not in KIND_LABELS:
                raise ValueError(f"{venue['id']}: unknown deadline kind {kind!r}")
            seen[kind] += 1
            if kinds and kind not in kinds:
                continue
            title = f"{name} {ed['year']}: {KIND_LABELS[kind]} deadline"
            if d.get("label"):
                title += f" ({d['label']})"
            if d.get("estimated"):
                title += " (estimated)"
                how = "Estimated from the previous edition's date; not announced yet."
            elif d.get("basis") == "wikicfp":
                how = "From WikiCFP (CC BY-SA 3.0); not yet found on the venue's own page."
            elif d.get("source_url"):
                how = "Found on the venue's own page."
            else:
                how = "From ccf-deadlines; not yet found on the venue's own page."
            description = "\n".join(
                [
                    f"{venue['name']} {ed['year']}.",
                    f"As stated: {stated(d['due'], d.get('timezone_label'))}.",
                    how,
                    f"Source: {d.get('source_url') or ed['source_url']}",
                    "Check the venue's own page before you submit.",
                ]
            )
            lines = [
                f"UID:{venue['id']}-{ed['year']}-{kind}-{seen[kind]}@conftrack",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{_utc(_instant(d['due']))}",
                f"SUMMARY:{escape(title)}",
                f"DESCRIPTION:{escape(description)}",
                f"STATUS:{'TENTATIVE' if d.get('estimated') else 'CONFIRMED'}",
                "TRANSP:TRANSPARENT",
            ]
            url = _website(venue, ed)
            if url:
                lines.append(f"URL:{url}")
            events.append(lines)
    return events


def calendar(name: str, events: list[list[str]]) -> str:
    """Return a complete iCalendar file, events in time order, CRLF line ends.

    Raises:
        ValueError: If there are no events (RFC 5545 requires at least one
            component) or two events share a UID (clients would merge them).
    """
    if not events:
        raise ValueError(f"{name}: no events; a calendar needs at least one")
    uid = lambda e: next(x for x in e if x.startswith("UID:"))  # noqa: E731
    start = lambda e: next(x for x in e if x.startswith("DTSTART:"))  # noqa: E731
    dupes = [u for u, n in Counter(map(uid, events)).items() if n > 1]
    if dupes:
        raise ValueError(f"{name}: duplicate UID {dupes[0]}")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"NAME:{escape(name)}",
        f"X-WR-CALNAME:{escape(name)}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]
    for e in sorted(events, key=lambda e: (start(e), uid(e))):
        lines += ["BEGIN:VEVENT", *e, "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "".join(part + "\r\n" for line in lines for part in fold(line))


def _current(venue: dict[str, Any]) -> bool:
    return any(r.get("system") == "core" and r.get("current") for r in venue.get("ranks", []))


def build_feeds(venues: list[dict[str, Any]], taxonomy: Taxonomy | None, generated: str) -> dict[str, str]:
    """Build every feed: ``venues/<id>.ics`` and ``areas/<node>.ics``.

    A venue or area with no deadlines gets no feed. An area's feed covers its
    sub-areas and, like the site's default view, only venues with a current
    CORE rank.

    Args:
        venues: Validated venue records, as published.
        taxonomy: The category tree; without one, only venue feeds are built.
        generated: Build date (ISO 8601).

    Returns:
        Path relative to the feed directory -> file text. The same input
        gives the same output, whatever order the venues come in.
    """
    feeds: dict[str, str] = {}
    by_area: dict[str, list[list[str]]] = {}
    for v in sorted(venues, key=lambda v: v["id"]):
        events = venue_events(v, generated)
        if not events:
            continue
        feeds[f"venues/{v['id']}.ics"] = calendar(f"{v.get('acronym') or v['name']} deadlines", events)
        if taxonomy is None or not _current(v):
            continue
        nodes = [c["node"] for c in v.get("categories", []) if c["node"] in taxonomy]
        submissions = venue_events(v, generated, SUBMISSION_KINDS)
        for area in taxonomy.expand(nodes) if submissions else []:
            by_area.setdefault(area, []).extend(submissions)
    for area, events in by_area.items():
        feeds[f"areas/{area}.ics"] = calendar(f"{taxonomy.get(area).name}: submission deadlines", events)
    return dict(sorted(feeds.items()))


def write_feeds(root: Path, feeds: dict[str, str]) -> None:
    """Write feeds under ``root`` and delete ``.ics`` files there no longer built.

    Only ``.ics`` files in the feed folders are deleted, so nothing else placed
    under ``root`` is touched. Files are written with CRLF line ends intact.
    """
    for folder in ("venues", "areas"):
        for old in (root / folder).glob("*.ics"):
            if f"{folder}/{old.name}" not in feeds:
                old.unlink()
    for rel, text in feeds.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
