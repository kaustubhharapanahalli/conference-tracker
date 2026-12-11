---
type: Reference
title: Venue categories from calls for papers
description: How the tracker proposes each venue's taxonomy nodes from its own call for papers, what it stores, and how proposals reach venue files.
resource: docs/data-sources/categories.md
tags: [conference-tracker, categories, taxonomy, provenance]
timestamp: 2026-12-11T12:00:00+00:00
---

# Venue categories from calls for papers

A venue's categories (card #5) are nodes of the tree in `data/taxonomy.yaml`.
They are read from the venue's own call for papers, for venues that have a
checked link (see `websites.md`).

## Commands

```bash
uv run conftrack extract-categories data/venues \
  --out data/work/category-proposals.yaml --review data/work/category-review.csv
uv run conftrack apply-categories data/venues data/work/category-proposals.yaml
```

Both outputs of `extract-categories` are gitignored work files. Review them
before running `apply-categories`.

## How a proposal is made

1. The page is the newest edition's link, else the homepage. `robots.txt` is
   read first and respected, with the user agent `conftrack-research/0.1`, one
   request at a time per host and 2 seconds between requests.
2. The call for papers is the page's best link whose text or address says
   "call for papers", "CFP" or "calls", on the same site (subdomains
   included).
3. If the page has a topics list (a list that follows a heading or
   paragraph saying "topics", "areas of interest", "research areas", "scope"
   or "not limited to"), each top-level bullet casts one vote (method
   `topics`, basis `cfp-topics`). The bullet's heading, the text before a
   parenthesis, colon or dash, is matched first. Its details and nested
   bullets are used only if the heading matches nothing. So "reinforcement
   learning (planning, robotics)" is a vote for reinforcement learning, not
   for robotics. A heading that names several nodes splits its vote between
   them in proportion to their matches. Inside a bullet, short `topic_words`
   ("privacy", "nlp", "processor") count as well as keywords.
4. A node's support is its own votes plus those of its descendants. In a list
   of 5 or more matched bullets a node needs a support of 2, otherwise 1. It
   also needs at least a fifth of the strongest node's support. A top-level
   area (Systems, AI, Data, ...) needs that support from its own votes, not
   only from its children's. A parent is dropped when a child is proposed,
   unless the support its proposed children do not explain (its own votes,
   plus those of children too weak to propose) reaches 2 and a fifth of the
   strongest node's support. So an architecture call with a memory track
   gives computer architecture and memory and storage, and a machine
   learning call whose bullets spread over many sub-areas keeps machine
   learning beside the one sub-area strong enough to show. Counting only the
   parent's own votes hid machine learning from ACML, NAACL and SIGSPATIAL
   once fairness and interpretability moved to their own node.
5. If fewer than half the bullets match a node, the list is probably not a
   topics list (journal names, dates), and the next method is used.
6. Otherwise taxonomy keywords, but not topic words, are counted in the
   page's whole visible text (method `keywords`, basis `cfp-keywords`). A
   node is proposed if it has at least 3 hits and at least a fifth of the
   strongest node's hits.

Keyword matching ignores case and hyphens, allows a plural, and needs word
boundaries. Where phrases overlap, the longest wins. In the keywords method a node is dropped when a descendant is proposed, since
the descendant implies it. Both methods keep at most 5 nodes.

A venue with no call-for-papers link gets status `no-cfp`. Its proposals come
from the page itself and are for review only: `apply-categories` writes only
status `ok`.

## What is stored

Venue files get only node ids, the page address and the date, so no
call-for-papers wording is committed (see 'Decision' in
`docs/adr/0001-data-sources-and-licensing.md`). The proposals file and the
review sheet also list the matched keywords (ours, from the taxonomy) and the
headings of topic bullets that matched no node. Those headings show where the
taxonomy has gaps. Both files are gitignored and never published. In a venue
file each category reads:

```yaml
categories:
  - node: graph-learning
    source_url: https://example.org/2027/cfp
    verified: "2026-12-10"
    basis: cfp-keywords
```

`basis: hand` marks a category a person entered. `apply-categories` never
changes a venue that has one. `validate` checks every node against
`data/taxonomy.yaml`.

## Run on 2026-12-10

Of 353 linked venues, 218 had a readable call for papers. 112 were read from
a topics list and 64 from page keywords. 42 got no proposal. 132 pages had no
call-for-papers link and 3 failed to load. `apply-categories` wrote
categories to 176 venues. The other 177 were left without categories: the
135 venues without a readable call (`apply-categories` writes only status
`ok`) and the 42 with no proposal.

A first run tagged 80 venues "privacy", 72 of them on the bare word "privacy"
and 39 on "anonymity", words that most conference pages carry whatever their
topic. Those words are now topic words, which count only inside a topics
bullet, and a test keeps them out of the page-wide keywords.

## Run on 2026-12-11

Card #22 added seven nodes: trustworthy and responsible machine learning,
benchmarks and evaluation, 3D vision, document analysis, biometrics,
information theory and coding, and software product lines. The run used the
parent rule in step 4 above.

Of 353 linked venues, 216 had a readable call for papers: 117 were read from
a topics list and 99 from page keywords, and 177 got a proposal. 131 pages
had no call-for-papers link and 6 failed to load. `apply-categories` wrote
categories to 176 venues: 18 changed, 158 unchanged and re-dated. 179 venues
now have categories. The three not written this run (CAiSE, ICPADS, CEC) keep
their categories from 2026-12-10.

The new nodes were proposed for ICDAR (document analysis), IJCB
(biometrics), ISIT and DCC (information theory and coding), MODELS (software
product lines), SGP and IEEE VR (3D vision), WACV (benchmarks) and ICIP
(trustworthy machine learning). FAST and SSTD also got information theory and
coding, from bullets on compression; these are weak.

Known problem: CEC was not applied. Its call has two lists, and the one the
extractor reads is its list of applications (art, drug design, finance). The
new nodes matched two more of those bullets, so the list passed the
half-matched test of step 5. The page's keywords, which gave evolutionary
computation, were then no longer used. Choosing the right list on a page with
several is not solved; CEC keeps its 2026-12-10 category until it is.
