---
type: Reference
title: What the site shows and how each figure is worked out
description: The site's views, the figures shown for each venue (acceptance rate, review time, usual deadline month, next edition, software tracks), how each is computed from the venue files, and which ranking signals are left out and why.
resource: docs/site.md
tags: [conference-tracker, site, ranking-signals, design]
timestamp: 2026-12-11T12:00:00+00:00
---

# What the site shows and how each figure is worked out

The site answers one question for a researcher: where, and when, should this
paper go? A list of venue names and ranks does not answer it. So each venue
is shown with the facts that bear on the choice: when its next deadline falls,
how selective it is, how long it takes to decide, where it meets, and whether
software can be the contribution. Every figure is computed in the browser from
the venue files, and every one links or hovers back to its source.

## Views

| View      | Address                     | What it is for                                                                               |
| --------- | --------------------------- | -------------------------------------------------------------------------------------------- |
| Dashboard | `#` (the default)           | Deadline counts for the next 7, 30 and 90 days, and a card per venue due in 60               |
| Explore   | `#venues`                   | Every venue as a card, sorted by rank, deadline, acceptance rate or name; a table            |
| Deadlines | `#deadlines`                | Every upcoming deadline in time order, in the venue's zone and yours                         |
| Timeline  | `#timeline`                 | The next twelve months, one card per month (see `docs/timeline.md`)                          |
| Plan      | `#view=resubmit&venue=<id>` | After a rejection, or for a ready date: venues next in the subfield (see `docs/resubmit.md`) |
| Compare   | `#compare=<id>,<id>`        | Up to four venues side by side                                                               |
| About     | `#about`                    | Sources, licenses, how dates are marked, CORE's notes on its ranks                           |
| Venue     | `#venue=<id>`               | One venue: figures, acceptance chart, tracks, workshops, journal facts, editions             |

The filters (area, rank, type, rank edition, "Accepts software", legacy ranks,
watchlist) apply to the dashboard, explorer, deadline list and timeline. The
explorer keeps the id `venues`, so links made before the redesign still open
it. The logic of each view is in a module under `site/` with its own tests in
`tests/js/`; `site/app.js` only reads and writes the page, and
`tests/functional/test_page.py` checks that every element it looks up exists.

## The figures

All are computed by `site/insights.js` (tests: `tests/js/insights.test.mjs`).

- **Acceptance rate.** Papers accepted over papers submitted, per edition, as
  the cited source counts them (see `docs/data-sources/history.md`). Cards show
  the newest year and a sparkline of all years; the venue page shows a bar per
  year. Both start the scale at zero, so a drop from 26% to 24% looks like the
  small change it is.
- **Time to decision.** For each edition with both dates announced, the days
  from its last paper deadline to its first notification after that; the
  median over editions, rounded to a day. Estimated dates are left out: a
  projected gap says nothing about how long the venue really took.
- **Deadline usually.** The month an edition's first paper deadline most often
  falls in, as the venue states it, over editions with an announced date. It is
  shown only when there are at least two, since one edition is not a habit.
- **Next edition.** The edition with a deadline still ahead, else the next to
  start; its place and dates, when recorded.
- **Accepts software.** The venue has a track where software, a tool, a
  dataset or a framework can itself be the contribution (`tracks[].accepts_software`;
  see `docs/data-sources/venues-beyond-core.md`).
- **Journal facts.** Rolling submission, the time to first decision the
  journal states, and open special issues with their deadlines.

## Ranking signals: side by side, never blended

Card #13 ("Additional ranking signals: CCF rank, h5-index, acceptance rate")
asked for other signals next to the CORE rank, and no blended score unless it
can be justified. None is computed: a rank, an acceptance rate and a review
time answer different questions, and any weighting of them would be ours, not
the sources'. The compare view puts them next to each other instead.

Of the three signals the card names, only acceptance rate is shown:

- **Acceptance rate:** shown, from ccf-deadlines with each count's own source
  (see 'Acceptance rates' in `docs/adr/0001-data-sources-and-licensing.md`).
- **CCF rank:** not shown. The licensing decision keeps CCF rank data private
  until CCF agrees to its reuse (decision 3 of the same record).
- **Google Scholar h5-index:** not collected. Google's terms forbid copying it
  and it has no bulk access (decision 5).

## Public-facing details

- Light and dark themes follow the reader's system setting. The chart colour
  was checked for contrast and colour-vision separation against both
  backgrounds with the data-visualisation palette validator.
- Pages work by keyboard: a skip link, visible focus, tabs that are radio
  buttons underneath.
- The page describes itself to search engines and link previews (`description`
  and Open Graph tags) and has a built-in icon, so it needs no image files.
- The layout was checked at 1,400 and 600 pixels wide. Narrower phone widths
  were not checked: headless Chrome will not render below 500 pixels.
