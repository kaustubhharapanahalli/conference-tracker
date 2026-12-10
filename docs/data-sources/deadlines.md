---
type: Reference
title: Deadline sources and how they are checked
description: Where each venue's deadlines come from, how a date is checked against the venue's own page, what "estimated" means, and how to refresh them.
resource: docs/data-sources/deadlines.md
tags: [conference-tracker, data-sources, deadlines, provenance]
timestamp: 2026-12-10T18:00:00+00:00
---

# Deadline sources and how they are checked

Card #7 ("Seed and verify deadlines for A\* and A venues in core areas") fills
`editions[].deadlines` in the venue files. Every date has one of three
standings, and the site shows which one in each date's tooltip.

| Standing           | How to tell in the file               | Meaning                                                                                   |
| ------------------ | ------------------------------------- | ----------------------------------------------------------------------------------------- |
| Checked            | the deadline has its own `source_url` | The date was found on that page, the venue's own, on its `verified` day                   |
| From ccf-deadlines | no `source_url` on the deadline       | Copied from ccf-deadlines (the edition's `source_url`), not yet found on the venue's page |
| Estimated          | `estimated: true`                     | Last year's date moved forward one year; the venue has not announced it                   |

## Where the dates come from

[ccf-deadlines](https://github.com/ccfddl/ccf-deadlines) is a community list of
deadlines under the MIT license. It is the deadline seed chosen in the licensing
decision record (see 'Decision' in `docs/adr/0001-data-sources-and-licensing.md`);
its notice is in `THIRD_PARTY_LICENSES.md`. A venue is seeded only if one of its
editions already links to ccf-deadlines, which is how website links were found
(see `docs/data-sources/websites.md`).

The conversion rules, from `src/conftrack/deadlines.py`:

- Timeline keys map to deadline kinds: `abstract_deadline` to `abstract`,
  `deadline` to `paper`, `rebuttal_deadline` to `rebuttal-end`,
  `decision_deadline` to `notification`. A round's `comment` becomes the
  deadline's `label` (for example, a second submission cycle).
- Every time gets an explicit UTC offset. Anywhere on Earth (AoE) is `-12:00`;
  `UTC±N` is that fixed offset; `PT` (Pacific Time) is `-08:00` or `-07:00`
  depending on daylight saving on that date. The original zone name is kept in
  `timezone_label`. Any other zone name stops the run with an error rather than
  guessing an offset.
- Dates given as `TBD` are skipped. If an edition has no dated deadline at all,
  its dates are estimated from the year before.
- Once every abstract and paper deadline of the newest edition has passed, the
  next year's edition is added: with ccf-deadlines' own dates if it has them,
  otherwise estimated. An estimate is never projected again, and real dates
  replace an estimate on the next run.
- A venue with any checked deadline is not re-seeded, so a refresh never
  overwrites a date found on the venue's own page.

## How a date is checked

`check-deadlines` reads, for each venue, the newest edition whose dates are
neither checked nor estimated. It opens the call-for-papers pages recorded with
the venue's categories, then the edition's own page, and looks for each date in
the page's visible text. It accepts a date written as `November 14, 2025`,
`Nov. 14th`, `14 November 2025`, `2025-11-14` or `2025/11/14`. A written date
followed by a different year does not count. It keeps the page on which most
dates were found.

Requests use the User-Agent `conftrack-research/0.1`, obey each site's
`robots.txt`, and wait two seconds between requests to one host. Only the dates
and the page's address are written to the venue file; no page text is copied.

`apply-deadline-checks` then gives each found date the page as its
`source_url` and the check date as its `verified`.

### Limits

- A date with no year on the page (for example "Nov 14") is accepted. A page
  for another year's edition could, in principle, match on the same day and
  month. No such case was seen in the run below, but it was not ruled out.
- A date not found is not wrong; many pages write dates in forms not matched
  (a table split across cells, a time zone in words). Those dates keep
  ccf-deadlines as their source.

## The run of 2026-12-10

ccf-deadlines was read at commit `e5d1c0dce0da707a70843ca1f4fa9bacd21d4588`
(committed 2026-12-11 00:19 UTC+08:00).

| Step                                    | Result                                                                   |
| --------------------------------------- | ------------------------------------------------------------------------ |
| Venues with a ccf-deadlines edition     | 290                                                                      |
| Venues seeded with deadlines            | 289; ICCV has only `TBD` dates and no earlier edition to estimate from   |
| Of those, current CORE A\* or A         | 51 A\*, 80 A                                                             |
| A\* and A venues checked on their pages | 123: all dates found 60, some found 29, none found 34; every page loaded |
| Deadlines in total                      | 1,293: checked 279, from ccf-deadlines only 508, estimated 506           |

The scope of the check is all current A\* and A venues, not only the core areas
the card names (architecture, electronic design automation, embedded systems,
compilers, machine learning, spatio-temporal), because the same run covers
them at no extra cost.

## Refreshing

```bash
rm -rf data/sources/ccf-deadlines
git clone --depth 1 https://github.com/ccfddl/ccf-deadlines data/sources/ccf-deadlines
git -C data/sources/ccf-deadlines log -1 --format="%H %cI"   # record this commit above
uv run conftrack seed-deadlines data/venues data/sources/ccf-deadlines
uv run conftrack check-deadlines data/venues --out data/work/deadline-checks.yaml
# Review data/work/deadline-checks.yaml, then:
uv run conftrack apply-deadline-checks data/venues data/work/deadline-checks.yaml
uv run conftrack validate data/venues
```

`check-deadlines --ranks ''` checks every seeded venue rather than A\* and A only.
