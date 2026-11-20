"""Command-line entry point: ``uv run conftrack <command>``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import json
from datetime import date

from conftrack.build import build_site_data
from conftrack.core_import import CURRENT_EDITION, CoreImportError, import_core
from conftrack.schema import VenueInvalid, validate_collection
from conftrack.store import VenueFileError, load_venues


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    p = argparse.ArgumentParser(prog="conftrack", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    imp = sub.add_parser("import-core", help="import the CORE CSV export into venue YAML files")
    imp.add_argument("csv", type=Path)
    imp.add_argument("venues_dir", type=Path)
    imp.add_argument("--current-edition", default=CURRENT_EDITION)

    val = sub.add_parser("validate", help="validate every venue file in a directory")
    val.add_argument("venues_dir", type=Path)

    bld = sub.add_parser("build-site", help="validate venues and write the site's JSON data file")
    bld.add_argument("venues_dir", type=Path)
    bld.add_argument("out", type=Path)
    bld.add_argument("--generated", default=None, help="build date; defaults to today")

    args = p.parse_args(argv)
    try:
        if args.command == "import-core":
            r = import_core(args.csv, args.venues_dir, args.current_edition)
            print(
                f"created {len(r.created)}, updated {len(r.updated)}, "
                f"unchanged {len(r.unchanged)}, orphaned {len(r.orphaned)}"
            )
            for vid in r.orphaned:
                print(f"  orphaned (no longer in the CSV, kept): {vid}")
        elif args.command == "validate":
            venues = load_venues(args.venues_dir)
            validate_collection(venues)
            print(f"{len(venues)} venues valid")
        elif args.command == "build-site":
            venues = load_venues(args.venues_dir)
            validate_collection(venues)
            data = build_site_data(venues, args.generated or date.today().isoformat())
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"wrote {data['count']} venues to {args.out}")
    except (CoreImportError, VenueInvalid, VenueFileError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
