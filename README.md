# Conference Tracker

A tracker of computer science venues (conferences, journals and workshops,
plus the engineering venues CS researchers often publish at) that helps a
researcher decide where and when to submit: deadlines, rank, acceptance rate,
time to decision, where the next edition meets, and whether software can be
the contribution, each with its source. It is a static site
built from plain YAML files, one per venue, so every change is a reviewable
diff.

**Status:** working, not yet public. The site has a deadline dashboard, a
venue explorer, a deadline list, a year timeline, a planner for after a
rejection, a compare view, a page per venue, calendar feeds and a personal
watchlist (see `docs/site.md`). Data comes from the CORE rankings,
ccf-deadlines, WikiCFP, Wikidata and venues' own pages.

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
- Opens on a dashboard: how many submission deadlines fall in the next 7, 30
  and 90 days, and a card per venue due in the next 60 days with its rank,
  countdown, acceptance rate and trend, typical time to decision, the month
  its deadline usually falls in, and where its next edition meets. The
  explorer shows every venue the same way, sorted by rank, next deadline,
  acceptance rate or name, or as the table by area. Figures are worked out
  as `docs/site.md` describes; none is blended into a score.
- Compares up to four venues side by side (`#compare=icml,neurips`).
- Refreshes deadlines in one command, `conftrack scrape`: it seeds from
  ccf-deadlines, looks unchecked dates up on venues' own pages, then fills
  dates still missing or estimated from WikiCFP. A WikiCFP date is written as
  23:59:59 Anywhere on Earth by assumption and cites its WikiCFP page; it
  never replaces a date from the venue's page or ccf-deadlines. WikiCFP is
  read at most once every five seconds and only where its `robots.txt`
  allows. A weekly GitHub Action (`.github/workflows/scrape.yml`) runs it and
  opens a pull request for review; it never pushes to `main` (see
  `docs/data-sources/wikicfp.md`). It has not yet run against the live sites.
- Covers journals (rolling submission, time to first decision where the
  journal states it, open special issues), workshops co-located with top
  conferences (listed on their host's page), engineering venues (circuits,
  control, signal processing, transportation) and venues where software is
  the contribution (JOSS, JORS, MLSys). A venue's tracks (tool and demo,
  artifact evaluation, datasets and benchmarks, industry) are listed with
  their pages, and "Accepts software" filters for venues where a tool,
  framework or dataset can itself be the paper (see
  `docs/data-sources/venues-beyond-core.md`).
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
- No ranks other than CORE. CCF ranks stay private until CCF agrees to their
  reuse, and Google Scholar's h5-index is not collected (see `docs/site.md`).
- Journals, workshops and engineering venues were researched by hand on
  2026-12-11 and are a first set, not a complete list.

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q                                   # unit, functional and doctests
node --test tests/js/*.test.mjs                    # browser filtering, grouping, countdowns and time zones
uv run conftrack validate data/venues
uv run conftrack check-sources data/venues --base-ref origin/main   # your venue changes: sources, re-verification, CORE fields
uv run conftrack scrape data/venues data/sources/ccf-deadlines --report data/work/scrape-report.md   # refresh deadlines; WikiCFP fills gaps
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
| `docs/site.md`           | The views, and how each figure on the site is worked out   |
| `CONTRIBUTING.md`        | How to add a venue or update a deadline, and the checks    |
| `docs/resubmit.md`       | Which venues the resubmit view lists, and from which date  |

## Contributing

Corrections and new venues are welcome, as a pull request or through the
"Add a venue" and "Update a deadline" issue forms. Every date and link needs
the page it was read on and the day it was read; CI checks this on every pull
request with `conftrack check-sources`. See `CONTRIBUTING.md`.

## Data and licensing

The code is MIT licensed (see `LICENSE`). The deadline data is published
under CC BY-SA 3.0, with credit to WikiCFP, because part of it is read from
WikiCFP, whose content carries that license (decision 6 of the licensing
record below). **CORE's ranks are not covered by either license.** Conference ranks come from the ICORE (formerly CORE) Conference
Rankings, which CORE offers as unrestricted downloads but under no published
license. The site credits CORE as the source, links to its portal and its
rank descriptions, and publishes ranks derived from the exports, never the
exports themselves. Website links come from ccf-deadlines (MIT) and Wikidata
(CC0), and deadlines from ccf-deadlines; their notices are in `THIRD_PARTY_LICENSES.md`. See
`docs/adr/0001-data-sources-and-licensing.md`.

Rankings are shown with their edition, following CORE's reporting guidelines:
"ICORE2026 A\*", not "A\*". A rank applies only to main-track full papers.
