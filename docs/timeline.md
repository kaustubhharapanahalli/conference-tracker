---
type: Reference
title: Year timeline
description: How the year timeline view places each deadline in a month and where its twelve months start, and why neither choice can hide an open deadline.
resource: docs/timeline.md
tags: [conference-tracker, deadlines, timeline, site]
timestamp: 2026-12-10T22:00:00+00:00
---

# Year timeline

Card #11 ("Year timeline view of deadlines") adds a view of the next twelve
months of deadlines, one card per month, for planning which venue to aim a
paper at. The code is `site/timeline.js`. Its tests are
`tests/js/timeline.test.mjs` and the timeline test in
`tests/functional/test_browser.py`.

## What it shows

- It shows the same deadlines as the "Upcoming deadlines" view. The venue
  filters, the deadline kinds, "Include estimated dates" and "My watchlist
  only" all apply.
- Each month card lists its deadlines in time order. The time is shown as the
  venue states it. Hovering over it shows the time in the zone chosen above,
  where the date comes from, and the round label, if any. A kind marked `*`
  has a round label.
- Empty months are shown too, so a gap in the year is visible.
- A venue with several rounds appears in each month that has one.
- Deadlines after the twelfth month are counted below the cards, not dropped.

## Which month a deadline goes in

A deadline goes in the month the venue states it in, on the venue's own
clock. "31 Jan 23:59 AoE" (Anywhere on Earth, UTC−12) goes under January,
although in UTC it is 1 February 11:59. A call for papers puts it in
January, and so does a reader planning from one. Converting to the reader's
zone would move deadlines near a month's end between months depending on
where the reader is.

A deadline time without a UTC offset is refused with an error rather than read
as local time. The schema already requires an offset; this guards the view on
its own.

## Where the twelve months start

The window starts with the current month in Anywhere on Earth, not in the
reader's zone or in UTC. On 1 January at 05:00 UTC, for example, it is still
31 December in Anywhere on Earth, so the timeline starts with December.

This is the one starting point that can never hide an open deadline. A
venue's stated clock is at most 12 hours behind UTC. So a deadline still open
now is never stated on a date before today's date in Anywhere on Earth. A
deadline at 23:59 AoE on 31 December is still open in the first hours of
1 January UTC; a window starting in January would have nowhere to put it.

The code also refuses a deadline stated before the window rather than dropping
it. Only a closed deadline can be stated there, so such a row means the caller
passed more than upcoming deadlines.
