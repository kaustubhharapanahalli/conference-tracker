# Conference Tracker

A ranked, categorized tracker of computer science venues (conferences, and in
time journals and workshops) with submission deadlines. It is a static site
built from plain YAML files, one per venue, so every change is a reviewable
diff.

**Status:** early. The data model, the importer for the CORE conference
rankings, categories for linked venues, deadlines, a venue browser and a
deadline countdown view, a year timeline, calendar feeds, a personal
watchlist, a resubmit view and a history page per venue exist.

## What it does today

- Imports the CORE portal's CSV export (2,264 venues) into `data/venues/`, one
  YAML file per venue, keeping every rank with the CORE edition it came from
  (`ICORE2026`, `CORE2023`, …).
- Validates every venue against a JSON Schema plus checks the schema cannot
  express (one current CORE rank, deadlines in time order, unique ids, every
  category a node of `data/taxonomy.yaml`).
- Builds `site/data/venues.json` and serves a venue browser: venues grouped by
  top-level area and ranked within each group (current rank first, then A\*,
  A, B, C, then acronym), with search by acronym or title and filters for
  area, rank, type and rank edition. With `--linked-only` (as CI builds it) the
  site lists only venues that have a website link. Venues with only a legacy
  CORE rank are hidden unless you ask for them.
- Records each venue's website and latest edition link where an open source
  has one and the page passes a check (see `docs/data-sources/websites.md`).
- Records deadlines for the 289 venues ccf-deadlines covers, with explicit UTC
  offsets, and shows each venue's next abstract or paper deadline. For current
  A\* and A venues each date is looked for on the venue's own call for papers;
  a date found there cites that page. Dates not yet announced are estimated
  from the previous edition (two years back for a venue held every other
  year) and marked so (see `docs/data-sources/deadlines.md`).
- Lists every upcoming deadline in time order (the "Upcoming deadlines" view,
  or `#deadlines` in the address), with a countdown, the time as the venue
  states it (Anywhere on Earth, AoE, unless the venue says otherwise) and the
  same instant in your own time zone or UTC. Kinds can be chosen (abstract and
  full paper by default; rebuttal, notification and camera-ready on request)
  and estimated dates left out. The list follows the venue filters above.
- Builds iCalendar (.ics) feeds with the site: one per venue with all its
  deadlines from the past year on, and one per area with its venues' abstract and full-paper
  deadlines. The page links to them (see `docs/calendar-feeds.md`).
- Keeps a personal watchlist in your browser, with no account: star venues
  and watch areas (a watched area includes its sub-areas), then show only the
  watchlist in any view. "Copy a link to my watchlist" puts it in the
  address to share; opening such a link shows that watchlist without changing
  your own, and offers to add it (see `docs/watchlist.md`).
- Lays the next twelve months of deadlines out month by month (the "Year
  timeline" view, or `#timeline`), for planning which venue to aim a paper at.
  Each deadline sits in the month the venue states it in. It follows the same
  filters, kinds and watchlist as the deadline list, and says how many
  deadlines fall after the twelfth month (see `docs/timeline.md`).
- After a rejection, lists where to resubmit (the "Resubmit after a
  rejection" view, or `#view=resubmit&venue=<id>`): venues in the rejecting
  venue's categories, their sibling categories and the categories below them,
  with an abstract or paper deadline within one to twelve months (three by
  default) of its notification date, or of a date you type. Each venue is
  listed once, at its first such deadline (see `docs/resubmit.md`).
- Gives each venue a page (`#venue=<id>`, linked from its acronym) with its
  editions by year: key deadlines, place, and the acceptance rate with the
  counts behind it, each linked to the page that first published it and to
  the ccf-deadlines file it was read from (see `docs/data-sources/history.md`).

## What it does not do (yet)

- Deadlines are a guide, not the authority. Check the venue's own page before
  you submit; a date without its own source was not found there, and an
  estimated date has not been announced.
- Calendar feeds can be downloaded, but not subscribed to until the site has a
  public address.
- A watchlist stays in one browser. It does not sync between devices, except
  by its link, and has no calendar feed of its own.
- Categories cover only the 179 linked venues whose call for papers gave a
  proposal. They are read by a program, not checked by hand, and a venue file
  says which method found each one (`basis`).
- No ranks other than CORE.

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q                                   # unit, functional and doctests
node --test tests/js/*.test.mjs                    # browser filtering, grouping, countdowns and time zones
uv run conftrack validate data/venues
uv run conftrack build-site data/venues site/data/venues.json --linked-only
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

Website links are found, checked and written in three steps; the first two
inputs and the network check are described in `docs/data-sources/websites.md`:

```bash
uv run conftrack find-sites data/venues --ccfddl data/sources/ccf-deadlines \
  --wikidata data/sources/wikidata/conference-series.json --out data/work/site-candidates.yaml
uv run conftrack check-links data/venues data/work/site-candidates.yaml --out data/work/link-checks.yaml
uv run conftrack apply-links data/venues data/work/site-candidates.yaml data/work/link-checks.yaml \
  --reject data/link-rejects.yaml
```

Deadlines are seeded, checked and applied in three steps, described in
`docs/data-sources/deadlines.md`:

```bash
uv run conftrack seed-deadlines data/venues data/sources/ccf-deadlines
uv run conftrack check-deadlines data/venues --out data/work/deadline-checks.yaml
uv run conftrack apply-deadline-checks data/venues data/work/deadline-checks.yaml
```

Past editions, places and acceptance counts are added from the same
checkout (see `docs/data-sources/history.md`):

```bash
uv run conftrack seed-history data/venues data/sources/ccf-deadlines
```

Venues still without a link go into a catalog you can search in any
spreadsheet. Type a link into a row's `url` column, then import it:

```bash
uv run conftrack catalog data/venues --out data/work/missing-links.csv \
  --candidates data/work/site-candidates.yaml --checks data/work/link-checks.yaml
uv run conftrack add-links data/venues data/work/missing-links.csv
```

The `hints` column lists links found earlier but not used (weak matches, and
links that failed the check). Regenerating the catalog keeps anything typed
into `url` and `note`. `add-links` never replaces a link a venue already has.

Categories are proposed from each linked venue's call for papers, reviewed,
then written (see `docs/data-sources/categories.md`):

```bash
uv run conftrack extract-categories data/venues \
  --out data/work/category-proposals.yaml --review data/work/category-review.csv
uv run conftrack apply-categories data/venues data/work/category-proposals.yaml
```

## Layout

| Path                     | What it holds                                              |
| ------------------------ | ---------------------------------------------------------- |
| `data/sources/`          | Upstream exports, kept locally, never committed            |
| `data/taxonomy.yaml`     | Category tree venues are tagged with                       |
| `data/work/`             | Review files built from sources, never committed           |
| `data/venues/`           | One `<id>.yaml` per venue: the source of truth             |
| `src/conftrack/`         | Importer, schema, validator, site-data builder, CLI        |
| `site/`                  | Static site (HTML, CSS, JavaScript; no build step)         |
| `tests/`                 | Unit and functional tests, fixtures; `js/` for the browser |
| `docs/adr/`              | Architecture decision records                              |
| `docs/data-sources/`     | Where each upstream file came from, and its quirks         |
| `docs/calendar-feeds.md` | What the .ics feeds contain and why                        |
| `docs/watchlist.md`      | How the watchlist is stored and shared                     |
| `docs/timeline.md`       | Which month a deadline goes in, and where the year starts  |
| `docs/resubmit.md`       | Which venues the resubmit view lists, and from which date  |

## Data and licensing

The code is MIT licensed (see `LICENSE`). **The data is not covered by that
license.** Conference ranks come from the ICORE (formerly CORE) Conference
Rankings, which CORE offers as unrestricted downloads but under no published
license. The site credits CORE as the source, links to its portal and its
rank descriptions, and publishes ranks derived from the exports, never the
exports themselves. Website links come from ccf-deadlines (MIT) and Wikidata
(CC0), and deadlines from ccf-deadlines; their notices are in `THIRD_PARTY_LICENSES.md`. See
`docs/adr/0001-data-sources-and-licensing.md`.

Rankings are shown with their edition, following CORE's reporting guidelines:
"ICORE2026 A\*", not "A\*". A rank applies only to main-track full papers.
