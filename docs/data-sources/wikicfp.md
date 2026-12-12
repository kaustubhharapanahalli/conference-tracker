---
type: Reference
title: WikiCFP deadlines and the weekly refresh
description: What is read from WikiCFP, at what rate, how its date-only values become deadlines, what it never overwrites, and how the weekly workflow turns a refresh into a pull request.
resource: docs/data-sources/wikicfp.md
tags:
  [conference-tracker, data-sources, deadlines, wikicfp, provenance, automation]
timestamp: 2026-12-12T07:00:00+00:00
---

# WikiCFP deadlines and the weekly refresh

Card #18 ("Deadline scraper that opens pull requests") adds two things:
WikiCFP as a fourth source of deadline dates, and a weekly GitHub Action that
refreshes every source and opens a pull request for a person to review. The
code is `src/conftrack/wikicfp.py` and `src/conftrack/scrape.py`; the command
is `conftrack scrape`.

## License

[WikiCFP](http://www.wikicfp.com) is a wiki of calls for papers. Its content
is licensed CC BY-SA 3.0 (<http://www.wikicfp.com/cfp/terms.jsp>). WikiCFP is
used from 2026-12-11, and the deadline data this project publishes is licensed
CC BY-SA 3.0 as a consequence (see decision 6 under 'Decision' in
`docs/adr/0001-data-sources-and-licensing.md`). The credit is in
`THIRD_PARTY_LICENSES.md`, and the site's data file carries it under
`attribution.wikicfp`.

## What is read

For one venue edition, at most three requests, all to `www.wikicfp.com`:

1. `robots.txt`, once per run.
2. The search for the venue's acronym, over this year and later:
   `/cfp/servlet/tool.search?q=<acronym>&year=f`. `year=f` is the "2026+"
   choice of the search form's year menu (read 2026-12-11). One search serves
   every edition with that acronym in the run.
3. The page of the one event that matches (`/cfp/servlet/event.showcfp?eventid=<n>`).

An event matches when its title is exactly the acronym and the year
(`ESPD 2027`; `HW@ESPD 2027`, a workshop, does not), and its full name or its
series' name is at least 0.75 alike to the venue's name (the measure in
`conftrack.sites.name_similarity`). Two matching events with no clear winner
by name are reported as `ambiguous` and nothing is read.

From the event page, three rows are read, and nothing else:

| Row on the page             | Deadline kind  |
| --------------------------- | -------------- |
| `Abstract Registration Due` | `abstract`     |
| `Submission Deadline`       | `paper`        |
| `Notification Due`          | `notification` |

The date is taken from the row's machine-readable value (`v:startDate`),
else from its visible text (`Jan 22, 2027`). A row with neither, such as
`TBD`, is skipped and named in the report. Only the dates and the event
page's address are kept; no page text is copied.

## Rate limit and robots.txt

WikiCFP's terms ask for at most one request every five seconds (as read on
2026-11-19; see 'Where each finding was read' in the decision record). Every
request, `robots.txt` included, goes through `Throttle`, which waits until at
least five seconds have passed since the previous request ended. It refuses
any shorter gap: `--wikicfp-interval 2` stops the run before anything is
fetched. A longer `Crawl-delay` in `robots.txt` wins over five seconds.

`robots.txt` read on 2026-12-11 disallows nothing for other agents
(`User-agent: *` with an empty `Disallow:`) and sets `Crawl-delay: 5`. If it
later disallows the search or event pages, the lookup stops before reading
them and the venue is reported `disallowed`. Requests send the User-Agent
`conftrack-research/0.1`, the same as every other fetch in this project.

## Time of day and standing

WikiCFP gives a date with no time and no zone. Each one is written as
23:59:59 Anywhere on Earth (AoE, `-12:00`), with
`timezone_label: AoE (assumed)`. Three reasons:

- AoE end of day is the latest moment the date exists anywhere, so it is the
  project's convention for an unstated zone.
- ccf-deadlines writes AoE deadlines as `23:59:59`. A WikiCFP date equal to a
  ccf-deadlines date therefore gives the same `due`.
- The label says it was assumed, for any reader of the file.

If the venue's real deadline is the end of that day in another zone, it can
be up to 26 hours earlier than shown (end of day at UTC+14).

A WikiCFP date is a fourth standing beside the three in
`docs/data-sources/deadlines.md`:

| Standing     | How to tell in the file                                 | Meaning                                                                                |
| ------------ | ------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| From WikiCFP | `basis: wikicfp`, and `source_url` is the WikiCFP event | Read from that event page on its `verified` day; not yet found on the venue's own page |

The date carries its own `source_url` (the event page) because each WikiCFP
date has its own page, which a reader can open. Without a mark, though, a
deadline-level `source_url` means "found on the venue's own page". So the date
also carries `basis: wikicfp`, and the validator enforces the pairing both
ways: `basis: wikicfp` needs a `wikicfp.com` page, and a `wikicfp.com` page
needs `basis: wikicfp`. The other two options were worse: an edition-level
source would blur WikiCFP with ccf-deadlines, and `estimated: true` would call
a published date a guess.

The calendar feeds describe such a date as "From WikiCFP (CC BY-SA 3.0); not
yet found on the venue's own page." The site's tooltips do not yet: they read
any deadline-level `source_url` as "Found on the venue's own page", and need
a change in `site/` to read `basis`.

## What WikiCFP never overwrites

Only the venue's upcoming edition is filled: its newest, if its year is this
year or later. It is looked up only when abstract, paper or notification is
missing or estimated, or came from WikiCFP before. Then, for each kind:

| The edition has                             | What happens                                    |
| ------------------------------------------- | ----------------------------------------------- |
| no date of that kind                        | WikiCFP's date is added                         |
| an estimated date                           | WikiCFP's date replaces it                      |
| a date from WikiCFP                         | replaced only if WikiCFP now says otherwise     |
| a date found on the venue's own page        | kept; a different WikiCFP date is only reported |
| a date from ccf-deadlines                   | kept; a different WikiCFP date is only reported |
| several dates of that kind (several rounds) | left alone, and reported                        |

Other steps treat WikiCFP dates as follows:

- `seed-deadlines` does not count a WikiCFP date as checked, so ccf-deadlines
  (MIT) still refreshes the edition, and its dates win over WikiCFP's.
  An edition that only WikiCFP has dated, with no ccf-deadlines entry for its
  year, is left as it is. An estimate projected from WikiCFP dates drops the
  WikiCFP marks and is plainly estimated.
- `check-deadlines` looks for WikiCFP dates on the venue's own pages, like
  ccf-deadlines dates. `apply-deadline-checks` then cites the venue's page and
  removes `basis`: the date has become checked.

## `conftrack scrape`

One run does, in order:

1. `seed-deadlines` from the ccf-deadlines checkout, for every venue.
2. `check-deadlines` and `apply-deadline-checks` on the venues' own pages, for
   the venues with a current CORE rank in `--ranks` (`A*,A` by default).
3. The WikiCFP fill above, for the same venues.
4. The venue-page check again, for the venues step 3 changed. A WikiCFP date
   the venue's page confirms is cited to that page in the same run.

A date that comes back unchanged keeps the `verified` day it already had, so a
week with no news changes no file and opens no pull request. `--report`
writes Markdown for the pull request's body: every changed date with the
page it was read from, the dates WikiCFP disagrees with but did not replace,
each WikiCFP lookup's result, and counts per step. `--only` limits the run to
named venue ids; an unknown id stops the run before anything is written.

## The weekly workflow

`.github/workflows/scrape.yml` runs on Mondays at 05:17 UTC, and on demand
(`workflow_dispatch`). It:

1. checks out the default branch, and clones the latest commit of
   ccf-deadlines (`git clone --depth 1`) into `data/sources/ccf-deadlines`.
   The latest commit, not a pinned one, because a weekly refresh exists to
   pick up new dates. The commit read is written at the top of the report.
2. runs `conftrack scrape ... --report`, then the same checks as `ci.yml`:
   `uv run pytest -q`, the Node tests, `uv run conftrack validate data/venues`
   and the site build. A pull request opened with `GITHUB_TOKEN` does not
   start other workflows, so `ci.yml` will not run on it.
3. if any file under `data/venues/` changed, commits only those files to a new
   branch `scrape/<date>`, pushes it with an explicit
   `HEAD:refs/heads/scrape/<date>` refspec, and opens a pull request into the
   default branch with `gh pr create`, the report as its body. It never
   pushes to the default branch. If that branch already exists (a second run
   the same day), it stops with an error rather than overwrite it.

The token needs `contents: write` (to push the branch) and
`pull-requests: write`. The repository setting "Allow GitHub Actions to create
and approve pull requests" must be on for `gh pr create` to succeed; whether it
is on for this repository is unverified. A body over 60,000 characters is cut
(GitHub's limit is 65,536), and the full report is kept as the run's
`scrape-report` artifact.

## Running it by hand

```bash
git clone --depth 1 https://github.com/ccfddl/ccf-deadlines data/sources/ccf-deadlines
uv run conftrack scrape data/venues data/sources/ccf-deadlines --report data/work/scrape-report.md
uv run conftrack validate data/venues
```

`--ranks ''` covers every seeded venue rather than A\* and A only. Each WikiCFP
lookup takes two requests five seconds apart, so 100 lookups take about 17
minutes.

## Limits

- WikiCFP is edited by its users. A date there can be stale or wrong, and
  WikiCFP may not list a venue at all (reported `not-found`). Every date is
  cited to its event page so a reviewer can open it.
- An event is found by its exact `<ACRONYM> <YEAR>` title. An event titled
  another way (`ESPD'27`, or the full name only) is not found.
- The row labels and the page layout were learned from one WikiCFP event
  page and one search page, read on 2026-12-11. That event page had no
  `Notification Due` row; that label is assumed from WikiCFP's layout and is
  unverified. A row under any other label is not read.
- The tests run on invented pages under `tests/fixtures/wikicfp/` that copy
  that layout. A change to WikiCFP's layout shows up as venues reported
  `not-found` or with nothing filled, not as an error.
- No live run has been made yet; no venue file holds a WikiCFP date.
