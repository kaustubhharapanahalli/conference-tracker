---
type: Reference
title: What the site shows and how each figure is worked out
description: The site's views, its filters, the submission planner, the figures shown for each venue (acceptance rate, review time, usual deadline month, next edition, software tracks), how each is computed from the venue files, and which ranking signals are left out and why.
resource: docs/site.md
tags: [conference-tracker, site, ranking-signals, design]
timestamp: 2026-12-13T01:26:00+00:00
---

# What the site shows and how each figure is worked out

The site answers one question for a researcher: where, and when, should this
paper go? A list of venue names and ranks does not answer it. So each venue
is shown with the facts that bear on the choice: when its next deadline falls,
how selective it is, how long it takes to decide, where it meets, and whether
software can be the contribution. Every figure is computed in the browser from
the venue files, and every one links or hovers back to its source.

## Views

The layout is the approved prototype's (design rounds 5 and 6, and filter
rounds 1 to 4). The top bar has four links: Deadlines, Venues, Plan and About.

| View      | Address                          | What it is for                                                                                                                 |
| --------- | -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Deadlines | `#deadlines` (the default)       | Upcoming deadlines as a List (grouped by month), a Calendar (a month grid) or a Timeline (each call's dates and decision wait) |
| Venues    | `#venues`                        | Every venue in a sortable table: rank, acceptance rate beside it, next deadline; tick up to four to compare                    |
| Plan      | `#plan`, `#plan=…`, `#plan-<id>` | A submission plan: where to submit first, and where next after each decision (see "Submission plan" below)                     |
| Venue     | `#venue-<id>`                    | One venue: next deadline, acceptance, Submitting, tracks, special issues, editions with sources, workshops                     |
| Compare   | `#compare-<id>--<id>`            | Up to four venues side by side                                                                                                 |
| About     | `#about`                         | How dates are marked, calendar feeds, submission facts, CORE's notes on its ranks, sources and licenses                        |

Addresses from before this design still open: `#dashboard`, `#timeline`,
`#venue=<id>`, `#compare=<a>,<b>`, the watchlist share form `#view=…&v=…&a=…`,
and `#view=resubmit&venue=<id>`, which now opens a plan starting at that
venue. `site/watchlist.js` parses them; `site/app.js` maps each old view to a
new one, and `tests/functional/test_page.py` checks that every old view still
leads somewhere.

The sentence above the Deadlines list names the deadline window ("any time",
"the next 30 days" and so on). It edits the same value as the panel's deadline
window, so the two never disagree. A first visit asks which areas the reader
works in (chips that set the Research area filter, or "Skip").

Workshops are listed under the venue they are co-located with; journals'
special issues are listed as their own deadlines. The logic of each view is in
a module under `site/` with its own tests in `tests/js/`; `site/app.js` only
reads and writes the page, and `tests/functional/test_page.py` checks that
every element it looks up exists.

## Filters

Card #26 ("Faceted filters on the site") put the filters in a panel beside the
results. The logic is in `site/facets.js` and
`site/describe.js` (tests: `tests/js/facets.test.mjs`,
`tests/js/describe.test.mjs`); `site/app.js` draws the panel.

- **Two ways in.** "Describe your paper" turns typed words into filters by
  plain rules, with no model: topic, area, rank ("A or better"), region,
  kind, acceptance ("25%", "selective"), a deadline window ("6 months") and
  submission facts ("double-blind"). A topic is the finer of topic and area, so
  when both match only the topic is set. When no rule matches, the panel says
  so. "Venues like one you know" keeps venues in the same field of research
  (FoR code) that share a sub-area or a topic named in both calls; a shared
  sub-area alone across fields was too loose.
- **One folded line per filter**, with its value on the right: Topic,
  Research area (with sub-areas), CORE rank (with old editions and the rank
  edition), Acceptance rate, Location, Kind, and More (software, decision date
  announced, watchlist, unsorted venues, the deadline window, and submission
  facts). Opening one closes the others.
- **No numbers on options.** Only the results carry a count. An option that
  would empty the list is dimmed, and says so to screen readers. The dimming,
  the count and the phone's "Show N" button all use the view's own test: a
  venue count on the venue table, a deadline count on the deadline views.
- **A summary line** above the results names every filter that is on, each
  removable, with "Clear all". When unsorted venues (no area or CORE tier yet)
  are hidden by an area or rank filter, a note offers to include them.
- **An empty list** offers changes that would show something, each with its
  count: loosening a filter first (a wider rate, a lower rank, letting in
  unknowns), then dropping one. Dropping the topic is offered last.
- **Unknown is not no.** An acceptance rate, location or submission fact that
  is not on record never passes a filter on it, unless the reader ticks "Also
  venues where this is unknown" (or its equivalent). A fact recorded as false
  never passes.
- **Optional data.** Topics (`themes` in `venues.json`) and submission facts
  (`submission`) come from separate work; when the data has none, those
  filters are hidden.
- **Phones.** Under 900 pixels the panel becomes a full-screen sheet with a
  title, a close button and "Show N …". Escape closes it.
- **Remembered in this browser.** The filters are saved in `localStorage`
  (`conftrack.filters`); a saved value no longer in the data is dropped.
  Shared links (a watchlist, a venue, a comparison, a plan) work as before.
  The filters are not put in the address.
- **The plan has its own filters.** They start from the first venue's area
  and its rank or better, are saved separately (`conftrack.planfilters`), and
  never change the main panel. Workshops are left out of plan choices.

## Submission plan

The planner replaced the resubmit view of card #12. Its logic is
`site/planner.js` (tests: `tests/js/planner.test.mjs`, and the plan test in
`tests/functional/test_browser.py`).

- **Steps.** Pick where the paper goes first. Each step shows its abstract and
  paper deadlines and the decision date, which the reader can change.
- **The decision date** is, in order: the venue's notification for that call
  (announced or estimated); else the venue's typical days from paper deadline
  to decision (`reviewDays` in `site/insights.js`); else an assumed 90 days,
  marked as assumed. A call with several rounds and a later round before the
  notification falls back the same way.
- **Where next.** After each decision the plan lists paper deadlines within a
  window (one to twelve months), each with how many days after the decision it
  falls. Fewer days than the time allowed to revise (one to four weeks) is
  marked tight; an abstract due before the decision is flagged. Deadlines that
  only commit an already-reviewed paper (ACL Rolling Review commitment) are
  left out.
- **A saved step moves with its venue.** An estimated date that is later
  announced is found again within 60 days and marked as moved.
- **Take it with you.** A calendar file (`.ics`, past deadlines left out), a
  Markdown file, plain text to copy, a link that holds the whole plan
  (`#plan=<id>@<date>[!<decision>],…&r=<days>`), and print.

## Submitting

The venue page shows a compact "Submitting" block from the venue's
`submission` facts (`submissionFacts` in `site/venuepage.js`): page limit,
double-blind review, rebuttal, preprints allowed and open access, each with a
link to the call it was read from. A fact not on record shows "Unknown", which
is not "No". The edition used follows `published_submission` in
`src/conftrack/facts.py` (see `docs/submission-facts.md`).

## Following venues and calendar feeds

- **Watchlist.** The star follows a venue; "Watch <area>" follows an area.
  Followed venues are pinned above the Deadlines list, and "Share" copies a
  link that opens the same list for anyone, with a banner and an offer to add
  it to their own (card #10).
- **Calendar feeds.** Each venue page has "Add to calendar", a feed of that
  venue's deadlines; the Deadlines and Venues views offer the feed of the
  selected area (card #9). The feeds are built with the data, under
  `site/data/ics/`.

## The figures

All are computed by `site/insights.js` (tests: `tests/js/insights.test.mjs`).

- **Acceptance rate.** Papers accepted over papers submitted, per edition, as
  the cited source counts them (see `docs/data-sources/history.md`). Cards show
  the newest year beside the rank, and the venue page shows the newest year
  with a sparkline and every year in its editions table, linked to its count's
  source.
- **Time to decision.** For each edition with both dates announced, the days
  from its last paper deadline to its first notification after that; the
  median over editions, rounded to a day. Estimated dates are left out: a
  projected gap says nothing about how long the venue really took.
- **Deadline usually.** The month an edition's first paper deadline most often
  falls in, as the venue states it, over editions with an announced date. It is
  shown only when there are at least two, since one edition is not a habit. It
  appears in the compare view.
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

## Look and layout

The site follows the research-os design guide (`design/web.md` and
`design/components.md` in that repository). `site/tokens.css` is the guide's
generated token stylesheet, copied unedited; `site/style.css` takes every
colour, size, radius and duration from it and defines none of its own. What
that means on the page:

- Filters in a side panel (see "Filters" above); the time zone and estimated
  dates are in the footer.
- Deadline rows are one line: date, acronym and rank, what is due, the time
  left, and a star.
- Inter in two weights (400 and 600), served from `site/fonts/`; gaps from the
  guide's 4 px scale.
- Tables are rules only; buttons are filled; rank badges and tags are pills
  (an old CORE edition's rank has a dashed outline); links are teal and
  underline on hover.
- Icons are Lucide outlines (`site/icons.js`), never emoji or glyphs; the
  watchlist star fills when a venue is followed.
- The sparkline uses the guide's first series colour.

## Public-facing details

- **Themes.** The footer's "Theme" menu offers System, Light and Dark
  (`site/theme.js`, `site/theme.css`; tests: `tests/js/theme.test.mjs`). The
  choice is saved as `conftrack.theme` and applied by a short script in the
  page head before the first paint, so a forced theme never flashes the other.
  Every view was checked in both forced themes against both system settings:
  no text has the colour of its background, and the lowest contrast found was
  5.0 to 1.
- **Part of the owner's portfolio.** The owner's mark (`site/hk.svg`, the
  portfolio's own logo) comes first in the header and links back to
  kaustubhharapanahalli.me; a footer line does the same and lists the owner's
  GitHub, LinkedIn and Google Scholar, as the portfolio's footer does. The mark
  is drawn as a CSS mask, so it takes the text colour in both themes. A fork
  replaces these two places in `site/index.html` and the file `site/hk.svg`.
- **Links to other sites open in a new tab**, so a reader keeps their filters
  and place. One rule in `site/links.js` (tests: `tests/js/links.test.mjs`)
  marks every link to another origin with `target="_blank"` and
  `rel="noopener noreferrer"`, when the page loads and whenever a view adds
  links. The two links back to the portfolio carry `data-same-tab` and stay in
  the same tab.
- Pages work by keyboard: a skip link, a link to skip the filters, visible
  focus, and menus that are buttons underneath.
- The page describes itself to search engines and link previews (`description`
  and Open Graph tags) and has a built-in icon, so it needs no image files.
- The footer carries the CORE attribution and the WikiCFP credit under CC BY-SA
  3.0 (see `docs/adr/0001-data-sources-and-licensing.md`); About repeats them
  with the full sources table.
- The layout was checked in Chrome at 1,280 pixels (light) and 390 pixels
  (dark).

## Deploying

`.github/workflows/pages.yml` publishes `site/` to GitHub Pages on every push
to `main`, and on demand from the Actions tab. The site data is generated, not
committed, so the job runs the same checks as `ci.yml`, builds
`site/data/venues.json` and the calendar feeds, and only then uploads `site/`.
A guard step stops the job if CORE's own files, or links to them, would be
published (ADR 0001).

Before the first run, a maintainer sets Settings → Pages → Source to "GitHub
Actions". Pages from a private repository needs a paid GitHub plan; making the
repository public is decided under card #20. All paths in the site are
relative, so it works both at a custom domain and under a project sub-path.

The site is served at https://conference-tracker.kaustubhharapanahalli.me. That
needs a DNS CNAME record `conference-tracker` → `kaustubhharapanahalli.github.io`
and the same domain under Settings → Pages → Custom domain, with "Enforce
HTTPS" on once GitHub has issued the certificate. The domain is a repository
setting, not a `CNAME` file: a site deployed by Actions ignores that file.
