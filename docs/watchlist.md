---
type: Reference
title: Watchlist
description: How the site's personal watchlist is stored in the browser and shared in a link, and the guards that keep a star from being lost or a shared link from being trusted.
resource: docs/watchlist.md
tags: [conference-tracker, watchlist, site]
timestamp: 2026-12-10T21:00:00+00:00
---

# Watchlist

Card #10 ("Personal watchlist with shareable URL") lets a reader keep their own
selection of venues and areas, with no account. The code is
`site/watchlist.js`; its tests are `tests/js/watchlist.test.mjs` and the
watchlist test in `tests/functional/test_browser.py`.

## What a watchlist holds

A watchlist is two lists of ids: starred venues and watched areas.

- A venue is watched if it is starred, or if one of its categories is a
  watched area or lies below one. Watching "Systems" includes "Computer
  Architecture".
- Both lists are kept sorted and without repeats. The same selection therefore
  always gives the same link, whatever order it was made in.
- "My watchlist only" applies to every view, on top of the other filters.

## Where it is kept

In the browser's `localStorage`, under the key `conftrack.watchlist`, as JSON:

```json
{ "venues": ["icml", "osdi"], "areas": ["machine-learning"] }
```

Nothing is sent anywhere. Each guard below has a test:

- **A corrupt or foreign value** reads as an empty watchlist and is left as it
  is until the next save, so a value written by something else is not wiped on
  load.
- **A venue the current build does not publish** is hidden but kept in storage,
  and kept again when the watchlist is next saved. A venue can drop out of one
  build (a lost website link, for example) and return in the next; its star
  should survive that.
- **Storage that refuses to write** (some private browsing modes, a full
  quota) does not stop the page. The page says the watchlist lasts for this
  visit only.

## Sharing it

"Copy a link to my watchlist" puts the watchlist in the address hash:

```text
#view=deadlines&v=icml,osdi&a=machine-learning
```

- `v` is starred venues and `a` is watched areas, each comma-separated. `view`
  is `deadlines` or `timeline` when the link was made from one of those views.
  The older `#deadlines` address still works, as does `#timeline`.
- The link is shown at once and copied when the browser allows it, so it never
  depends on clipboard permission.
- The hash is never sent to the server, so a shared watchlist does not appear
  in server logs.

Opening a link with a watchlist in it:

- shows that watchlist, with "Shared watchlist only" ticked, and leaves the
  reader's own watchlist unchanged;
- drops any id the build does not publish, rather than trusting the link;
- offers "Add to my watchlist", which merges the two, and "Back to my
  watchlist".

## Limits

- A watchlist is in one browser. Moving it to another device means sharing
  the link with yourself.
- There is no calendar feed for a watchlist. Feeds are built ahead of time
  (see `docs/calendar-feeds.md`); subscribe to the feeds of the venues and
  areas the watchlist holds.
