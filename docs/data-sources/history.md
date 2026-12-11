---
type: Reference
title: Past editions and acceptance rates
description: Where each venue's past editions, places and acceptance counts come from, what is left out and why, and how to refresh them.
resource: docs/data-sources/history.md
tags: [conference-tracker, data-sources, history, acceptance-rates, provenance]
timestamp: 2026-12-11T12:00:00+00:00
---

# Past editions and acceptance rates

Card #12 ("Resubmit-next view and venue history pages") gives each venue a page
listing its editions by year: the key deadlines, where it was held, and how
many papers it accepted. `conftrack seed-history` fills these in. The code is
`src/conftrack/history.py`.

## Where they come from

Both come from [ccf-deadlines](https://github.com/ccfddl/ccf-deadlines), under
the MIT license (its notice is in `THIRD_PARTY_LICENSES.md`). Why every
acceptance row may be used, and why each keeps its own source, is recorded
under 'Acceptance rates' in `docs/adr/0001-data-sources-and-licensing.md`.

- **Past editions** are read from the same series file
  (`conference/<area>/<name>.yml`) that `seed-deadlines` reads for the current
  edition (see `docs/data-sources/deadlines.md`). A venue is touched only if
  one of its editions already cites that file.
- **Acceptance counts** are read from the file of the same name under
  `accept_rates/`. Each row names the page it was first published on; that
  page is kept as `source_url` and the ccf-deadlines file as `via_url`.

An edition added this way looks like this (from `data/venues/neurips.yaml`):

```yaml
- year: 2024
  url: https://neurips.cc/Conferences/2024
  location: Vancouver, Canada
  source_url: https://github.com/ccfddl/ccf-deadlines/blob/main/conference/AI/nips.yml
  verified: "2026-12-11"
  deadlines: [...] # as seed-deadlines writes them
  acceptance:
    submitted: 15671
    accepted: 4037
    source_url: <the page the row cites>
    via_url: https://github.com/ccfddl/ccf-deadlines/blob/main/accept_rates/AI/nips.yml
```

## Rules

- Only editions whose dates have all passed are added. Current and next
  editions are `seed-deadlines`' work.
- A past edition with no dates (only TBD) is not added. `seed-deadlines` would
  otherwise estimate dates for a year that is over.
- A place is copied only into an edition that has none, and never replaces one.
  ccf-deadlines' placeholders for an unknown place (`TBD`, `TBA`, `N/A`,
  `None`, empty) are not places, so they are not copied.
- An acceptance row is used only if it names a source, its counts are whole
  numbers with at most as many accepted as submitted (the validator checks this
  again), and the venue has an edition for its year.
- Re-running changes nothing unless ccf-deadlines changed.

## How the site uses them

The venue page (`#venue=<id>`) lists editions newest first. A rate is shown
with the counts it comes from, e.g. "25.8% (4,037 of 15,671)", and links to
both `source_url` and `via_url`. Sources count differently (main track only,
or every track), and the page says so above the table.

Calendar feeds leave out editions more than a year past (see
`docs/calendar-feeds.md`).

## The run of 2026-12-11

Run against ccf-deadlines at commit `e5d1c0d`:

| Result                                                 | Count |
| ------------------------------------------------------ | ----: |
| Venues changed                                         |   290 |
| Past editions added                                    | 1,518 |
| Existing editions given a place or acceptance counts   |   288 |
| Past editions with no dates, not added                 |    27 |
| Acceptance rows for a year with no edition, not used   |    15 |
| Acceptance rows naming no source, not used (SOSP 2025) |     1 |
| Acceptance rows with impossible counts                 |     0 |

Afterwards the venue files held 1,999 editions, 1,805 of them with a place
and 984 with acceptance counts. Of the 1,227 acceptance rows in ccf-deadlines,
229 are in files that no edition of ours cites, so they were not read.

## Refreshing

```bash
git -C data/sources/ccf-deadlines pull
uv run conftrack seed-deadlines data/venues data/sources/ccf-deadlines
uv run conftrack seed-history data/venues data/sources/ccf-deadlines
uv run conftrack validate data/venues
```

The command prints what it added and lists every row it left out, with the
reason.
