---
type: Reference
title: Resubmit after a rejection
description: The resubmit view of card #12, now replaced by the submission planner, and how the old view worked.
resource: docs/resubmit.md
tags: [conference-tracker, deadlines, resubmit, site]
timestamp: 2026-12-13T01:26:00+00:00
---

# Resubmit after a rejection

> **Replaced.** The submission planner (the Plan view, `site/planner.js`)
> replaces this view. `site/resubmit.js` and its tests were removed. The old
> address `#view=resubmit&venue=<id>` now opens a plan that starts at that
> venue. See "Submission plan" in `docs/site.md` for how the planner dates a
> decision and lists where to submit next. What follows records how the old
> view worked, for the history of the decisions.

Card #12 ("Resubmit-next view and venue history pages") adds a view that
answers one question: a paper was just rejected, so where can it go next? The
code is `site/resubmit.js`. Its tests are `tests/js/resubmit.test.mjs` and the
resubmit test in `tests/functional/test_browser.py`.

Open it with the "Resubmit after a rejection" choice, with
`#view=resubmit&venue=<id>` in the address, or from the "rejected here?" link
on a venue's page.

## Which date it plans from

Type the acronym of the venue that rejected the paper. The view plans from
that venue's notification date:

- the latest notification already sent, if there is one;
- otherwise the next one to come (an estimated date is marked so).

This is the date a decision is most likely to have just arrived on. A
different date can be typed instead, for a journal or a workshop the site
does not list. A typed date counts from the start of that day, Anywhere on
Earth (AoE), so no deadline on that day anywhere in the world is missed.

## Which venues it lists

"Same subfield" is read from the category tree (`data/taxonomy.yaml`). For each
of the rejecting venue's categories, the view takes:

- that category;
- its siblings, the other categories under the same parent;
- every category below those.

A top-level area is not widened to its siblings, because those are other
areas. A venue with no categories gives no list; the view says so. Category
ids missing from the tree are dropped rather than matched loosely, which could
list venues from an unrelated area.

The rejecting venue itself is left out.

## Which deadlines

- Abstract and full-paper deadlines only: those are the dates by which a
  resubmission has to be ready.
- After the plan date and before the end of the window: one to twelve
  calendar months, three by default. A window that ends on a day the month
  lacks ends on the month's last day (30 November plus three months is 28
  February).
- Never a deadline that has already passed, even inside the window.
- Each venue once, at its first such deadline, soonest first. A venue with an
  abstract deadline is listed at the abstract.

The rank, type, edition and search filters, "Include estimated dates" and "My
watchlist only" apply as in the other views. The area filter does not: the
area comes from the rejecting venue's categories instead.

## Limits

- Categories are read by a program from each call for papers (see
  `docs/data-sources/categories.md`), and only linked venues have them. A
  venue missing a category will be missing from these lists.
- Fit is more than subfield. A venue's scope, page limit and format still need
  checking before a paper is sent there.
