"""Validate venue records against the JSON Schema plus the rules it cannot express.

The schema (``venue.schema.json``) fixes field names and types. The checks here
cover what JSON Schema cannot: deadlines in chronological order (compared in
absolute time, since they carry different UTC offsets), a deadline citing
WikiCFP if and only if it is marked ``basis: wikicfp``, an edition ending after
it starts, at most one *current* CORE rank, one edition per year, a workshop's
host (``parent``) being a venue that is not itself a workshop, and uniqueness
of ids across the whole collection.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime
from functools import cache
from importlib import resources
from typing import Any, Iterable
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

from conftrack.taxonomy import Taxonomy


_WIKICFP_HOSTS = {"www.wikicfp.com", "wikicfp.com"}


class VenueInvalid(ValueError):
    """Raised when a venue record, or a collection of them, is invalid."""


@cache
def _validator() -> Draft202012Validator:
    text = resources.files("conftrack").joinpath("venue.schema.json").read_text()
    schema = json.loads(text)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _parse_due(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def validate_venue(venue: dict[str, Any]) -> None:
    """Validate one venue record.

    Args:
        venue: The record, as loaded from its YAML file.

    Raises:
        VenueInvalid: Naming the venue and every problem found.
    """
    vid = venue.get("id", "<no id>")
    errors = sorted(_validator().iter_errors(venue), key=lambda e: list(e.path))
    if errors:
        msgs = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors]
        raise VenueInvalid(f"{vid}: " + "; ".join(msgs))

    problems: list[str] = []

    current = [r for r in venue.get("ranks", []) if r["system"] == "core" and r.get("current")]
    if len(current) > 1:
        problems.append(f"{len(current)} CORE ranks marked current; at most one allowed")

    if "parent" in venue and venue["type"] != "workshop":
        problems.append(f"parent is only for workshops, not a {venue['type']}")

    nodes = Counter(c["node"] for c in venue.get("categories", []))
    for node, n in sorted(nodes.items()):
        if n > 1:
            problems.append(f"category {node} listed {n} times")

    years = Counter(ed["year"] for ed in venue.get("editions", []))
    for year, n in sorted(years.items()):
        if n > 1:
            problems.append(f"{n} editions for year {year}; at most one allowed")

    for ed in venue.get("editions", []):
        year = ed["year"]
        if "start" in ed and "end" in ed and date.fromisoformat(ed["end"]) < date.fromisoformat(ed["start"]):
            problems.append(f"edition {year}: end {ed['end']} is before start {ed['start']}")
        acc = ed.get("acceptance")
        if acc and acc["accepted"] > acc["submitted"]:
            problems.append(f"edition {year}: {acc['accepted']} accepted is more than {acc['submitted']} submitted")
        for d in ed.get("deadlines", []):
            on_wikicfp = urlsplit(d.get("source_url", "")).hostname in _WIKICFP_HOSTS
            if d.get("basis") == "wikicfp" and not on_wikicfp:
                problems.append(f"edition {year}: {d['kind']} has basis wikicfp but its source_url is not a wikicfp.com page")
            elif on_wikicfp and d.get("basis") != "wikicfp":
                problems.append(f"edition {year}: {d['kind']} cites wikicfp.com without basis: wikicfp, so it would read as the venue's own page")
        dues = [(d["kind"], _parse_due(d["due"])) for d in ed.get("deadlines", [])]
        for (k1, t1), (k2, t2) in zip(dues, dues[1:]):
            if t2 < t1:
                problems.append(f"edition {year}: deadlines out of order ({k2} {t2.isoformat()} before {k1} {t1.isoformat()})")

    if problems:
        raise VenueInvalid(f"{vid}: " + "; ".join(problems))


def validate_collection(venues: Iterable[dict[str, Any]], taxonomy: Taxonomy | None = None) -> None:
    """Validate every venue and the collection-wide uniqueness rules.

    Args:
        venues: All venue records.
        taxonomy: If given, every category must name one of its nodes.

    Raises:
        VenueInvalid: On the first invalid venue, on duplicate ids or CORE ids,
            on a workshop whose host is missing or is a workshop, or on a
            category node the taxonomy does not have.
    """
    venues = list(venues)
    for v in venues:
        validate_venue(v)
        if taxonomy is not None:
            unknown = [c["node"] for c in v.get("categories", []) if c["node"] not in taxonomy]
            if unknown:
                raise VenueInvalid(f"{v['id']}: unknown category node(s) {', '.join(unknown)}")
    by_id = {v["id"]: v for v in venues}
    for v in venues:
        if "parent" in v:
            host = by_id.get(v["parent"])
            if host is None:
                raise VenueInvalid(f"{v['id']}: parent {v['parent']} is not a venue")
            if host["type"] == "workshop":
                raise VenueInvalid(f"{v['id']}: parent {v['parent']} is itself a workshop")
    dup_ids = [k for k, n in Counter(v["id"] for v in venues).items() if n > 1]
    if dup_ids:
        raise VenueInvalid(f"duplicate venue ids: {', '.join(sorted(dup_ids))}")
    core_ids = Counter(v["core"]["id"] for v in venues if "core" in v)
    dup_core = [str(k) for k, n in core_ids.items() if n > 1]
    if dup_core:
        raise VenueInvalid(f"duplicate core ids: {', '.join(sorted(dup_core))}")
