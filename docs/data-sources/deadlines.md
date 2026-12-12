---
type: Reference
title: Deadline sources and how they are checked
description: Where each venue's deadlines come from, how a date is checked against the venue's own page, what "estimated" means, and how to refresh them.
resource: docs/data-sources/deadlines.md
tags: [conference-tracker, data-sources, deadlines, provenance]
timestamp: 2026-12-12T07:00:00+00:00
---

# Deadline sources and how they are checked

Card #7 ("Seed and verify deadlines for A\* and A venues in core areas") fills
`editions[].deadlines` in the venue files. Every date has one of four
standings. The fourth, From WikiCFP, was added by card #18 and is described in
`docs/data-sources/wikicfp.md`. The site shows the first three in each date's
tooltip; it does not tell the fourth apart yet, and shows it as Checked. The
calendar feeds tell all four apart.

| Standing           | How to tell in the file          | Meaning                                                                                   |
| ------------------ | -------------------------------- | ----------------------------------------------------------------------------------------- |
| Checked            | its own `source_url`, no `basis` | The date was found on that page, the venue's own, on its `verified` day                   |
| From ccf-deadlines | no `source_url` on the deadline  | Copied from ccf-deadlines (the edition's `source_url`), not yet found on the venue's page |
| Estimated          | `estimated: true`                | The previous edition's date moved forward to this one; the venue has not announced it     |
| From WikiCFP       | `basis: wikicfp`                 | Read from the WikiCFP event page in its `source_url`; not yet found on the venue's page   |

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
  its dates are estimated from the previous edition.
- Once every abstract and paper deadline of the newest edition has passed, the
  next edition is added: with ccf-deadlines' own dates if it has them,
  otherwise estimated. An estimate is never projected again, and real dates
  replace an estimate on the next run.
- Some venues are held every other year: ECCV in even years, ICCV in odd
  ones (card #21, "Estimate deadlines for conferences held every other year").
  A venue counts as one when ccf-deadlines lists at least three of its
  editions and every one is two years after the last (`edition_gap`). Its
  estimates come from two years before and are projected two years on. Any
  other history, including a single skipped year, is treated as yearly, since
  a skipped year is more often a cancellation than a change of rhythm.
- An edition this module projected earlier (every deadline estimated, and no
  ccf-deadlines entry for its year) is projected again on each run. If the
  result is the same, the edition and its `verified` date are kept. If its
  year no longer follows the venue's cadence, it is removed and the run
  prints `dropped: <venue> <year>`. An edition with any date that is not
  estimated is never removed.
- A venue with any checked deadline is not re-seeded, so a refresh never
  overwrites a date found on the venue's own page. A date from WikiCFP does
  not count as checked: ccf-deadlines still refreshes that edition.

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
| Venues seeded with deadlines            | 290                                                                      |
| Of those, current CORE A\* or A         | 51 A\*, 80 A                                                             |
| A\* and A venues checked on their pages | 123: all dates found 60, some found 29, none found 34; every page loaded |
| Deadlines in total                      | 1,303: checked 279, from ccf-deadlines only 508, estimated 516           |

Re-seeded on 2026-12-11 with the every-other-year rule, at the same
ccf-deadlines commit. It removed the invented 2027 editions of ECCV, ACCV and
PPSN and projected their 2028 editions instead, and estimated ICCV 2027 from
ICCV 2025. PODS 2028 was added in the same run, because PODS 2027's last
paper deadline had passed.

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
