"""Read and write venue YAML files (one file per venue, named ``<id>.yaml``).

Output is deterministic: a fixed top-level key order, block style, UTF-8, and a
trailing newline, so re-running an importer on unchanged input produces a
byte-identical tree and a clean ``git diff``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

KEY_ORDER = (
    "id",
    "name",
    "acronym",
    "type",
    "parent",
    "publisher",
    "homepage",
    "categories",
    "themes",
    "for_codes",
    "core",
    "ranks",
    "tracks",
    "journal",
    "special_issues",
    "editions",
)


class VenueFileError(ValueError):
    """Raised when a venue file cannot be read as a venue."""


def _ordered(venue: dict[str, Any]) -> dict[str, Any]:
    known = {k: venue[k] for k in KEY_ORDER if k in venue}
    extra = {k: venue[k] for k in sorted(venue) if k not in known}
    return {**known, **extra}


def dump_venue(venue: dict[str, Any]) -> str:
    """Serialize one venue to YAML text in canonical form."""
    return yaml.safe_dump(_ordered(venue), sort_keys=False, allow_unicode=True, width=100, default_flow_style=False)


def write_venue(venues_dir: Path, venue: dict[str, Any]) -> Path:
    """Write ``venue`` to ``venues_dir/<id>.yaml`` and return the path."""
    path = venues_dir / f"{venue['id']}.yaml"
    path.write_text(dump_venue(venue), encoding="utf-8")
    return path


def load_venues(venues_dir: Path) -> list[dict[str, Any]]:
    """Load every ``*.yaml`` venue file, sorted by file name.

    Raises:
        VenueFileError: If a file is not a mapping, or its ``id`` does not
            match its file name.
    """
    venues = []
    for path in sorted(venues_dir.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise VenueFileError(f"{path}: not a YAML mapping")
        if data.get("id") != path.stem:
            raise VenueFileError(f"{path}: id {data.get('id')!r} does not match file name {path.stem!r}")
        venues.append(data)
    return venues
