---
type: Reference
title: CORE / ICORE conference ranking sources
description: Provenance, layout and known quirks of the CORE ranking exports and documents the tracker imports from.
resource: docs/data-sources/core.md
tags: [conference-tracker, data-sources, core, provenance]
timestamp: 2026-11-20T10:00:00+00:00
---

# CORE / ICORE conference ranking sources

Downloaded by hand from the CORE rankings portal (portal.core.edu.au/conf-ranks)
and the CORE website (www.core.edu.au/conference-portal) on 2026-11-19. Files
are kept byte-for-byte as downloaded, only renamed, in `data/sources/core/` on
the maintainer's machine. Do not edit them; re-export instead and update this
page.

Git ignores that folder. These files carry no reuse license, so the
repository and the site publish only ranks derived from them, credited to
CORE, never the files themselves (see
`docs/adr/0001-data-sources-and-licensing.md`).

## Rank exports (`data/sources/core/exports/`)

No header row. Nine columns: CORE id, title, acronym, edition, rank, a Yes/No
flag, and up to three Fields of Research (FoR) codes.

| File                 | Edition                                | Rows | SHA-256 (first 16) |
| -------------------- | -------------------------------------- | ---- | ------------------ |
| `core-all.csv`       | All (each venue at its latest edition) | 2264 | `e772d8f31018924e` |
| `core-CORE2008.csv`  | CORE2008                               | 933  | `5b70060995a67127` |
| `core-CORE2013.csv`  | CORE2013                               | 1615 | `40e945fa651bdcf4` |
| `core-CORE2014.csv`  | CORE2014                               | 1628 | `ba21a429a4948789` |
| `core-CORE2017.csv`  | CORE2017                               | 1592 | `c58db15066c0de07` |
| `core-CORE2018.csv`  | CORE2018                               | 1625 | `aa4f3c077f0ec957` |
| `core-CORE2020.csv`  | CORE2020                               | 882  | `c592e8078d3b8c5d` |
| `core-CORE2021.csv`  | CORE2021                               | 955  | `6d3774c3a47e9d50` |
| `core-CORE2023.csv`  | CORE2023                               | 956  | `b5fd8c478d272825` |
| `core-ERA2010.csv`   | ERA2010                                | 1917 | `c79639b7a66c8794` |
| `core-ICORE2026.csv` | ICORE2026                              | 987  | `757faf33cc31fd29` |

`core-all.csv` is the portal's "Source: All" export. Its 2,264 CORE ids are
exactly the union of the ten edition files, and every row agrees with the
matching edition file on rank (checked 2026-11-19). The FAQ says removed and
discontinued venues remain visible only under "All".

## Documents (`data/sources/core/docs/`)

| File                                          | SHA-256 (first 16) |
| --------------------------------------------- | ------------------ |
| `advice-on-use-of-rankings-2021.pdf`          | `f908f190d6a92c93` |
| `cse-to-be-ranked-2023.pdf`                   | `05e8f0fed55bb3e3` |
| `data-used-in-rankings-v2.pdf`                | `2b4426ceeb9a493b` |
| `dora-discussion.pdf`                         | `1a4c8cbf60f8aebb` |
| `faq.pdf`                                     | `5c04ff815c091eaa` |
| `for-code-details.pdf`                        | `4b10b383e329ff98` |
| `guidelines-for-reporting-rankings-2021.pdf`  | `e088468e855f231a` |
| `icore-addition-and-upgrade-requirements.pdf` | `8882307ddef1c577` |
| `ranking-descriptions-2023.pdf`               | `07934b05fd7d6ef1` |

## What the documents settle

- **Rank tiers.** A\* "Exceptional (Flagship conferences)", A "Excellent",
  B "Good to Very Good", C "Sound and Satisfactory"
  (`ranking-descriptions-2023.pdf`).
- **Ranks apply to main-track full papers only.** Short, demo, industry,
  doctoral and workshop papers do not carry the conference's rank
  (`guidelines-for-reporting-rankings-2021.pdf`, points 2 and 3;
  `icore-addition-and-upgrade-requirements.pdf`).
- **Always show the edition** with a rank, e.g. "CORE 2020 rank A" (guidelines,
  point 6).
- **Labels.** "NEW": existed under 5 years, added at the committee's discretion.
  "Regional/National": not ranked unless A/A\*. "Multiconference": umbrella
  event, tracks may be ranked separately (`icore-addition-and-upgrade-requirements.pdf`).
  "Journal Published", "Unranked", "Unlisted" and "Not Primarily CS" are defined
  in `ranking-descriptions-2023.pdf`.
- **"TBR" means "to be ranked".** The 15 TBR rows in CORE2023 are all CSE
  venues added in 2023 for ranking in the 2026 round
  (`cse-to-be-ranked-2023.pdf`); 13 of them received an ICORE2026 rank. The
  same document points to the GII-GRIN-SCIE (GGS) rating at
  https://scie.lcc.uma.es, which ranked these venues before ICORE did.
- **Reuse.** CORE's DORA discussion document (April 2022) answers the
  principle "Provide the data under a licence that allows unrestricted reuse"
  with: the rankings "are available as unrestricted Excel downloads in full or
  as subsets" (`dora-discussion.pdf`, p. 3). No formal license text was found.
- **ICORE.** CORE became ICORE, managed internationally, in 2024; Computer
  Systems Engineering was added then (`faq.pdf`).
- **FoR codes.** The 46xx codes are the Australian and New Zealand (ANZSRC)
  Information and Computing Sciences codes; "CSE" is Computer Systems
  Engineering, added by ICORE (`for-code-details.pdf`). Older rows use
  08xx codes, which that document does not list.

## Still unverified

- The meaning of the Yes/No column. It is not "listed in the current edition"
  (201 venues outside ICORE2026 are "Yes", 320 inside are "No"), and it never
  changes for a venue across editions, so it is a fixed property of the venue.
  The importer checks that it reads Yes or No, then discards it.
- The label "L" (66 rows across CORE2008, 2013, 2014, 2017). The portal shows
  it too, for example on DITAM's record; its meaning is still unknown.
- The mapping from old 08xx FoR codes to the 46xx codes.
