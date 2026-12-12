---
type: Reference
title: Journals, workshops, engineering venues and tracks
description: Where the venues the CORE export does not cover came from (journals, workshops, engineering and software venues), how each venue's tracks were recorded, the rules applied, and what was left out.
resource: docs/data-sources/venues-beyond-core.md
tags:
  [conference-tracker, data-sources, journals, workshops, tracks, provenance]
timestamp: 2026-12-11T12:00:00+00:00
---

# Journals, workshops, engineering venues and tracks

The CORE export lists computer science conferences only. Four cards add what
it leaves out, all researched by hand from each venue's own pages on
2026-12-11:

- card #14, "Software and tool venues: 'accepts software as a paper' signal":
  venues' tracks, and venues where software is the contribution;
- card #15, "Add journals across areas";
- card #16, "Add workshops co-located with top venues";
- card #17, "Add non-CS venue groups".

## What every record carries

The same rules as the rest of the data (see `CONTRIBUTING.md`):

- Every homepage, category, edition, deadline, track, journal fact and special
  issue names the page it was read on (`source_url`) and the day (`verified`).
  No value was taken from memory or from a third-party listing.
- No call-for-papers text is copied: only names, dates, places, counts and
  links.
- Every due time has an explicit UTC offset. A date stated with no time or zone
  is recorded as 23:59 Anywhere on Earth (`-12:00`, labelled AoE), the
  latest moment it could mean. A stated zone is converted as stated ("11:59 PM
  PT" in November is `-08:00`).
- Dates are never estimated for these venues. An edition whose dates are not
  announced is recorded without deadlines.
- Categories are assigned by hand (`basis: hand`) from the venue's scope page.
- A venue already in the CORE import keeps its CORE-owned fields untouched;
  only a homepage (if it had none), new categories and editions for years it
  lacked were added. Where a venue's own page disagrees with an edition already
  recorded, the recorded edition was left as it is and the difference noted
  under 'Limits' below.

## Engineering and software venues (cards #14, #17)

New records: CICC, IEEE ITSC, the American Control Conference
(`american-control-conference`; `acc` is the Applied Computing Conference),
the European Control Conference (`european-control-conference`; both `ecc-*`
files are other venues), L4DC, MLSys, SciPy, and the journals JOSS, JORS, JSS
and SoftwareX. Additions to existing records: ISSCC, the VLSI Symposium, CDC,
the IFAC World Congress, the TRB Annual Meeting, IEEE IV, ICASSP, EUSIPCO,
IROS, ISBI and EMBC.

JOSS, JORS and JSS each have a main track marked `accepts_software`, citing
the journal's about page. SoftwareX has only its name, type and publisher:
its publisher's pages refused automated reading (HTTP 403), so nothing else
about it could be checked.

## Tracks (card #14)

237 tracks on 87 venues, read from the current or latest edition's pages
(2026 where 2027 calls were not yet out). A track is marked
`accepts_software: true` when a tool, framework, dataset or other software can
itself be the contribution: tool and demo papers, datasets and benchmarks
tracks, software journals. Artifact evaluation is `false`: it badges an
accepted paper's artifact rather than taking software as the paper. 54 venues
have at least one track that takes software.

Some entries are paper categories inside a main call rather than tracks with
their own page: systematization-of-knowledge papers at security venues, tool
papers at CAV and HPDC, benchmark papers at database venues. They are kept,
with kind `other` or the closest kind, because they answer the same question
for an author. Doctoral, short-paper and industry tracks read only from a
site's menu have `accepts_software: false` by default.

## Workshops (card #16)

40 workshops whose host's 2027 list was published and whose own page states a
submission deadline after 2026-12-11: 16 at WWW, 8 at ICDE, 6 at EuroSys, 3
at ASPLOS, 3 at ACL, 2 at AAAI, 2 at CAV. Each names its host in `parent`; the
validator checks the host exists and is not itself a workshop. A workshop is
listed on its host's page and among deadlines like any venue.

Hosts checked with nothing to add on 2026-12-11: ICSE 2027 and almost all of
AAAI 2027's workshops had deadlines in November 2026; ICLR, CVPR, CHI, PLDI,
ICRA and SIGMOD had not published their lists; FSE 2027 named workshops
without links or dates. Workshops change every year, which is why the
contribution guide and its pull-request check exist (card #19).

## Journals (card #15)

36 journals: 32 chosen as the flagship or leading journals of each top-level
area (3 to 5 per area), plus JOSS, JORS, JSS and SoftwareX above. Each has
its publisher, homepage and categories, and where an opened page states them:

- `journal.rolling`: true only when a page says submissions are open at any
  time. For the seven IEEE Computer Society journals (TPAMI, TC, TPDS, TSE,
  TDSC, TKDE, TVCG) the page is the Computer Society's calls-for-papers list,
  which gives their regular submissions as "Ongoing". TACL takes submissions
  in monthly cycles, so it is not rolling. 11 journals have this block.
- `journal.first_decision_weeks`: none yet. IEEE Xplore serves its journal
  pages only to a browser running JavaScript, and its programmatic interface
  is closed to robots. Springer pages give a median time to first decision,
  but the schema asks for the submission mode with it, which those pages do
  not state; adding those medians is left for a follow-up.
- `special_issues`: 16 open calls with deadlines after 2026-12-11. None of
  their pages gave a time or zone, so each is 23:59 AoE. Invitation-only calls
  and collections with no deadline were left out.

Not added, because their publishers' pages refused automated reading (HTTP
403 or a challenge page): the ACM journals (TOCS, JACM, TOPLAS, TOSEM, TOPS,
TODS, TOIS, TOCHI, TOG, TOCE), SIAM's SICOMP, INFORMS' Operations Research,
and Elsevier journals. Springer journals that lead their subfields stand in
for some of them. The IEEE Transactions on Information Theory has only its
name: its society's site was blocked too. These can be added by a person
reading the pages in a browser, through a pull request.

## Limits

- This is a first set, not a complete list. Journals and engineering venues
  were chosen as the major ones per area; more can be added through a pull
  request.
- Seven workshops mark their own dates as provisional.
- Venues' pages disagreed with editions already recorded for ICASSP, EUSIPCO,
  IROS and ICRA 2027 (missing start and end dates; an IROS deadline the IROS
  site does not show). These were not overwritten; the deadline checker
  (`conftrack check-deadlines`) is the place to resolve them.
- Proposed but not yet added to the category tree: research software (for
  JOSS, JORS, JSS, SciPy), transportation engineering (for TRB) and biomedical
  engineering (for EMBC, ISBI). These venues use the nearest existing node for
  now.
- `case` and `ieee-conference-on-automation-science-and-engineering` appear to
  be the same venue (CASE) in the CORE import; merging them is left for a
  separate change.
