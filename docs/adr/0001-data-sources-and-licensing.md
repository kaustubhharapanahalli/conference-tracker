---
type: ADR
title: "ADR 0001: Data sources and licensing"
description: Which upstream datasets may seed the tracker, under what terms, and what stays private until reuse is cleared.
resource: docs/adr/0001-data-sources-and-licensing.md
tags: [conference-tracker, licensing, data-sources]
timestamp: 2026-11-19T22:00:00+00:00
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
| WikiCFP                               | <http://www.wikicfp.com/cfp/terms.jsp>                                                                                                                     |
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
   notice kept in a `THIRD_PARTY_LICENSES` file.
5. Google Scholar h5-index values are not collected. Unlicensed deadline
   repositories are not copied.
6. WikiCFP is not used unless we decide to publish the derived data under
   CC BY-SA.
7. Categories and websites (added 2026-12-10). A venue's categories are read
   from its own call for papers. Its website is looked up in ccf-deadlines (MIT,
   covered by decision 4) and Wikidata (CC0, whose licensing page says all
   structured data is public domain). Only websites that pass the link check and
   our own category labels are committed, each with a link to the page they came
   from; the call-for-papers text itself is never copied. The ranks
   ccf-deadlines records (CCF and others) are not used, per decision 3. See
   `docs/data-sources/websites.md`.

## Consequences

- Card #13 (more ranking signals) loses the h5-index unless a licensed source
  appears.
- Going public (card #20) no longer waits on CORE. It still waits on CCF for
  CCF ranks only.
- `data/venues/` (derived from CORE) is committed; `data/sources/core/` is
  ignored by git. A fresh clone cannot re-import CORE until someone downloads
  the exports by hand, as described in the README.
- This is a reading of public terms, not legal advice.
