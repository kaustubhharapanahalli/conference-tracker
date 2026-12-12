---
type: ADR
title: "ADR 0001: Data sources and licensing"
description: Which upstream datasets may seed the tracker, under what terms, and what stays private until reuse is cleared.
resource: docs/adr/0001-data-sources-and-licensing.md
tags: [conference-tracker, licensing, data-sources]
timestamp: 2026-12-12T07:00:00+00:00
status: accepted
---

# ADR 0001: Data sources and licensing

## Context

The tracker seeds its data from upstream ranking and deadline datasets. Card #2
("Check data licenses and terms before anything goes public") checked each one
on 2026-11-19. What each source's own pages said:

| Source                                      | License or terms found                                  | Consequence                 |
| ------------------------------------------- | ------------------------------------------------------- | --------------------------- |
| CORE / ICORE conference portal              | No license; "unrestricted Excel downloads" (see below)  | Derived ranks, with credit  |
| ccf-deadlines (GitHub)                      | MIT                                                     | Usable, keep notice         |
| paperswithcode/ai-deadlines                 | MIT (last push 2024-09-15)                              | Usable, keep notice         |
| huggingface/ai-deadlines                    | MIT                                                     | Usable, keep notice         |
| sec-deadlines, sys-deadlines, net-deadlines | No license file                                         | Not usable without asking   |
| China Computer Federation (CCF) list        | "All rights reserved" footer; no reuse terms            | Private until CCF agrees    |
| Google Scholar Metrics (h5-index)           | Terms forbid copying; no bulk access; robots.txt limits | Excluded                    |
| WikiCFP                                     | CC BY-SA 3.0; crawl at most once per 5 seconds          | Usable only with ShareAlike |
| lixin4ever/Conference-Acceptance-Rate       | MIT                                                     | Usable, keep notice         |

The CORE portal's robots.txt disallows AI agents entirely, so CORE data enters
this repository only through exports a person downloads by hand.

CORE has no license text. Its April 2022 discussion of the San Francisco
Declaration on Research Assessment (DORA) answers the principle "Provide the
data under a licence that allows unrestricted reuse" by saying the rankings
"are available as unrestricted Excel downloads in full or as subsets". The
same document, and CORE's reporting guidelines, ask that a reported rank link
to the rank descriptions and the portal, carry its edition, and apply only to
main-track full papers.

### Where each finding was read

All pages were read on 2026-11-19 (2026-11-20 UTC), unless noted.

| Source                                | Read at                                                                                                                                                    |
| ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| CORE / ICORE portal                   | <https://www.core.edu.au/conference-portal>, <https://www.core.edu.au/conference-portal/About-the-db>, and CORE's robots.txt                               |
| CORE documents                        | `dora-discussion.pdf` and `guidelines-for-reporting-rankings-2021.pdf`, downloaded by hand from CORE (see `docs/data-sources/core.md` for their checksums) |
| ccf-deadlines                         | <https://github.com/ccfddl/ccf-deadlines> (LICENSE file)                                                                                                   |
| paperswithcode/ai-deadlines           | <https://github.com/paperswithcode/ai-deadlines>                                                                                                           |
| huggingface/ai-deadlines              | <https://github.com/huggingface/ai-deadlines/blob/main/LICENSE>                                                                                            |
| sec-deadlines                         | <https://github.com/sec-deadlines/sec-deadlines.github.io>                                                                                                 |
| sys-deadlines                         | <https://github.com/khale/sys-deadlines>                                                                                                                   |
| net-deadlines                         | URL not recorded                                                                                                                                           |
| CCF list                              | <https://www.ccf.org.cn/Academic_Evaluation/By_category/2024-06-28/825349.shtml> and CCF's robots.txt                                                      |
| Google Scholar Metrics                | <https://scholar.google.com/intl/en/scholar/metrics.html>, the Scholar about and help pages, and <https://policies.google.com/terms>                       |
| WikiCFP                               | <http://www.wikicfp.com/cfp/terms.jsp>; its robots.txt on 2026-12-11                                                                                       |
| lixin4ever/Conference-Acceptance-Rate | <https://github.com/lixin4ever/Conference-Acceptance-Rate>                                                                                                 |

## Decision

1. Code is MIT licensed. Data is not, until each source is cleared.
2. CORE: the site publishes ranks derived from CORE's exports, credits CORE as
   the source, and follows CORE's reporting guidelines: links to the portal and
   rank descriptions, the edition beside every rank, the main-track-only rule,
   and CORE's warning on ERA 2010 ranks. CORE's own files (the exports and PDFs
   in `data/sources/core/`) are never committed or served. The Yes/No column is
   not published, since its meaning is unverified. The site says it is
   independent and not endorsed by CORE.
3. CCF rank data stays private until CCF agrees. A courtesy note to CORE
   before the site goes public (card #20) is recommended, not required.
4. Deadline seeds come only from MIT-licensed repositories, with each upstream
   notice kept in a `THIRD_PARTY_LICENSES` file. WikiCFP fills gaps under
   decision 6.
5. Google Scholar h5-index values are not collected. Unlicensed deadline
   repositories are not copied.
6. WikiCFP (changed 2026-12-11). WikiCFP is used from 2026-12-11, to fill
   deadlines that ccf-deadlines and the venues' own pages leave missing or
   estimated. Because WikiCFP's content is licensed CC BY-SA 3.0, the
   deadline data this project publishes is licensed CC BY-SA 3.0, with
   attribution to WikiCFP (in `THIRD_PARTY_LICENSES.md` and in the site's data
   file). Each date read there cites its WikiCFP event page. Requests follow
   WikiCFP's terms (at most one every five seconds) and its robots.txt. See
   `docs/data-sources/wikicfp.md`.
7. Categories and websites (added 2026-12-10). A venue's categories are read
   from its own call for papers. Its website is looked up in ccf-deadlines (MIT,
   covered by decision 4) and Wikidata (CC0, whose licensing page says all
   structured data is public domain). Only websites that pass the link check and
   our own category labels are committed, each with a link to the page they came
   from; the call-for-papers text itself is never copied. The ranks
   ccf-deadlines records (CCF and others) are not used, per decision 3. See
   `docs/data-sources/websites.md`.
8. Past editions and acceptance rates (added 2026-12-11). See 'Acceptance
   rates' below.

### Acceptance rates

Card #12 ("Resubmit-next view and venue history pages") shows each venue's
past editions, with the number of papers submitted and accepted. Both come
from ccf-deadlines (MIT, covered by decision 4): past editions from its series
files, and the counts from its `accept_rates/` files.

Every acceptance row in ccf-deadlines is used, if it names a source and its
counts are possible (whole numbers, at most as many accepted as submitted).
The reasoning:

- A count of submitted and accepted papers is a fact about an edition, not
  creative expression, and ccf-deadlines distributes its files under MIT.
- The rows were first published elsewhere: in proceedings front matter, on
  publishers' pages, on venue pages and in social media posts. Of the 1,227
  rows at ccf-deadlines commit `e5d1c0d`, 373 cite `link.springer.com`, 75
  `ieeexplore.ieee.org` and 73 `doi.org`; 314 hosts in all. Those pages are
  cited, not copied: only the two numbers are kept.
- Each count therefore carries two links: `source_url`, the page the row names
  as its source, and `via_url`, the ccf-deadlines file it was read from. The
  site shows both beside the rate.
- Sources count differently (main track only, or every track; long papers,
  or all). The counts are kept as each source states them, and the site says
  so next to the table. Comparing two venues' rates is the reader's call.

A row with no source is not used. Neither is one with impossible counts, or
one for a year that has no edition in the venue's file.

## Consequences

- Card #13 (more ranking signals) loses the h5-index unless a licensed source
  appears.
- Going public (card #20) no longer waits on CORE. It still waits on CCF for
  CCF ranks only.
- `data/venues/` (derived from CORE) is committed; `data/sources/core/` is
  ignored by git. A fresh clone cannot re-import CORE until someone downloads
  the exports by hand, as described in the README.
- Acceptance rates are only as good as the page each one cites. A wrong
  count is fixed upstream in ccf-deadlines, or by hand in the venue file with
  a better `source_url`.
- Deadline data is published under CC BY-SA 3.0 (decision 6): whoever reuses
  it must credit WikiCFP and share it under the same license. The code stays
  MIT. Before going public (card #20), the site must show the WikiCFP credit
  and the CC BY-SA 3.0 license next to the deadlines.
- This is a reading of public terms, not legal advice.
