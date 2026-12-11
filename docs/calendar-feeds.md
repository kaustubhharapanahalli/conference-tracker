---
type: Reference
title: Calendar feeds
description: What the site's iCalendar feeds contain, how each event is written, and why, so a subscribed calendar stays correct when dates change.
resource: docs/calendar-feeds.md
tags: [conference-tracker, deadlines, icalendar, site]
timestamp: 2026-12-10T20:00:00+00:00
---

# Calendar feeds

Card #9 ("Calendar export (.ics) per venue and per filter") adds iCalendar
feeds, written by `conftrack build-site` next to the site's data file. The
code is `src/conftrack/ics.py`.

| Feed                       | Holds                                                                                                   |
| -------------------------- | ------------------------------------------------------------------------------------------------------- |
| `data/ics/venues/<id>.ics` | Every deadline of one venue, of every kind, from the past year and the future                           |
| `data/ics/areas/<id>.ics`  | Abstract and full-paper deadlines of venues in that area or its sub-areas that have a current CORE rank |

A venue or area with no deadlines gets no feed, because an iCalendar file
must hold at least one event. The data file lists the feeds that were built
(`feeds.venues`, `feeds.areas`), and the page links only to those: a
"calendar" link beside each venue's next deadline, and the chosen area's feed
above the tables. Area feeds keep to submission deadlines and current ranks
because that is what the site shows by default; a venue's own feed has the
rest.

Feeds leave out an edition whose deadlines all fell more than a year (365
days) before the build date (`FEED_HISTORY`). Card #12 ("Resubmit-next view
and venue history pages") added each venue's past editions, most of them back to 2021;
in a calendar those would be years of finished deadlines, which a reader
has no use for. They stay on the venue's page.

## How an event is written

The rules are from RFC 5545, the iCalendar standard.

- **One instant, in UTC.** `DTSTART` is the deadline in UTC, e.g.
  `20270123T115959Z` for 23:59:59 Anywhere on Earth (AoE) on 22 January.
  Calendar apps then show it in the reader's own zone. The time as the venue
  states it is in the description.
- **No end time.** A deadline is a moment, so there is no `DTEND`; the event
  ends when it starts. It is marked `TRANSPARENT`, so it does not show you as
  busy.
- **A stable `UID`.** It is made of the venue, the year, the kind and the
  deadline's position among deadlines of that kind in its edition, e.g.
  `icml-2027-paper-1@conftrack`. It does not contain the date, so when a date
  moves, a subscribed calendar moves the event instead of adding a second one.
- **The same bytes for the same data.** `DTSTAMP` is the build date, not the
  time the build ran, and events are in time order.
- **Estimated dates are tentative.** They have `STATUS:TENTATIVE` and
  "(estimated)" in the title. Others are `CONFIRMED`.
- **Where the date came from.** The description says whether the date was
  found on the venue's own page, comes from ccf-deadlines only, or is
  estimated, and gives the source address. No call-for-papers text is copied.
- Feeds ask to be refreshed every 12 hours (`REFRESH-INTERVAL`,
  `X-PUBLISHED-TTL`). Apps decide for themselves how often they actually do.

## Checks

`tests/unit/test_ics.py` checks escaping, line folding at 75 octets without
splitting a character, CRLF line ends, the event fields, stable `UID`s, the
guards (a time without an offset, an unknown kind, an empty calendar, a
repeated `UID`), that feeds do not depend on input order, and that an
edition more than a year past is left out while a recent one is kept.
Calendars and feeds are also read back with the `icalendar` package, an
independent parser.
`tests/functional/test_ics_cli.py` runs the CLI from import to build. It
checks that a rebuild gives the same bytes, and that a feed no longer built
is deleted.

On the build of 2026-12-10 from `data/venues` with `--linked-only`, there
were 346 feeds holding 2,923 events. All of them parsed with `icalendar`, and
no line was longer than 75 octets. That parser is lenient, so passing it is
not proof of full conformance.

## Limits

- Subscribing needs a public address. Until the site is deployed (card #20,
  "Go public: GitHub Pages deploy and MPS-Lab integration"), a feed can be
  downloaded and imported, but an app cannot follow it for updates.
- There is no feed for an arbitrary filter (for example, a rank and an area
  together). The per-area and per-venue feeds cover the common cases;
  the watchlist (card #10, "Personal watchlist with shareable URL") filters
  the page by a personal selection but has no feed of its own: feeds are
  built ahead of time, and a watchlist exists only in a browser. Subscribe
  to the feeds of the venues and areas it holds instead.
