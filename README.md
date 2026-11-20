# Conference Tracker

A ranked, categorized tracker of computer science venues (conferences, and in
time journals and workshops) with submission deadlines. It is a static site
built from plain YAML files, one per venue, so every change is a reviewable
diff.

**Status:** early. The data model, the importer for the CORE conference
rankings, and a skeleton venue list exist. Categories, deadlines, countdowns,
calendar export and the watchlist are planned, not built.

## What it does today

- Imports the CORE portal's CSV export (2,264 venues) into `data/venues/`, one
  YAML file per venue, keeping every rank with the CORE edition it came from
  (`ICORE2026`, `CORE2023`, …).
- Validates every venue against a JSON Schema plus checks the schema cannot
  express (one current CORE rank, deadlines in time order, unique ids).
- Builds `site/data/venues.json` and serves a searchable table. Venues with only
  a legacy CORE rank are hidden unless you ask for them.

## What it does not do (yet)

- No deadlines are recorded. Nothing on the site should be read as a deadline.
- No subject categories beyond the Fields of Research (FoR) codes CORE provides.
- No ranks other than CORE.

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q                                   # unit, functional and doctests
uv run conftrack validate data/venues
uv run conftrack build-site data/venues site/data/venues.json
python3 -m http.server 8000 -d site                # open http://localhost:8000
```

`data/venues/` is committed, so a fresh clone can validate and build without
CORE's files. To refresh the ranks, download the "All" export from the
[ICORE portal](http://portal.core.edu.au/conf-ranks) by hand, save it as
`data/sources/core/exports/core-all.csv` (git ignores that folder), and run:

```bash
uv run conftrack import-core data/sources/core/exports/core-all.csv data/venues
```

Re-running `import-core` is safe. It matches venues by CORE id, rewrites only
the fields CORE owns, and keeps anything added by hand (categories, tracks,
editions, other ranks). Venues that leave the CSV are reported, never deleted.

## Layout

| Path             | What it holds                                       |
| ---------------- | --------------------------------------------------- |
| `data/sources/`  | Upstream exports, kept locally, never committed     |
| `data/venues/`   | One `<id>.yaml` per venue: the source of truth      |
| `src/conftrack/` | Importer, schema, validator, site-data builder, CLI |
| `site/`          | Static site (HTML, CSS, JavaScript; no build step)  |
| `tests/`         | Unit and functional tests, fixtures                 |
| `docs/adr/`      | Architecture decision records                       |

## Data and licensing

The code is MIT licensed (see `LICENSE`). **The data is not covered by that
license.** Conference ranks come from the ICORE (formerly CORE) Conference
Rankings, which CORE offers as unrestricted downloads but under no published
license. The site credits CORE as the source, links to its portal and its
rank descriptions, and publishes ranks derived from the exports, never the
exports themselves. See `docs/adr/0001-data-sources-and-licensing.md`.

Rankings are shown with their edition, following CORE's reporting guidelines:
"ICORE2026 A\*", not "A\*". A rank applies only to main-track full papers.
