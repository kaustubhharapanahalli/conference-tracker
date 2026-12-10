---
type: Reference
title: Website sources for venue categories
description: Where the tracker looks up each venue's website, how matches are graded, and how to refresh the inputs.
resource: docs/data-sources/websites.md
tags: [conference-tracker, data-sources, websites, categories, provenance]
timestamp: 2026-12-10T14:00:00+00:00
---

# Website sources for venue categories

A venue's categories come from its own call for papers (card #5; see
`categories.md`). The CORE
export has no website column, so the first step is finding each venue's site.
`conftrack find-sites` does this from two openly licensed sources and writes a
candidates file. Only strong candidates that pass the link check (see 'Link
check' below) are written to `data/venues/`.

## Sources

| Source        | What it gives                                      | License | Local copy                    |
| ------------- | -------------------------------------------------- | ------- | ----------------------------- |
| ccf-deadlines | A link to each year's conference site              | MIT     | `data/sources/ccf-deadlines/` |
| Wikidata      | The "official website" (P856) of conference series | CC0     | `data/sources/wikidata/`      |

- ccf-deadlines: <https://github.com/ccfddl/ccf-deadlines>, "Copyright (c) 2021
  CCFDDL". Its MIT notice is in `THIRD_PARTY_LICENSES.md` (see 'Decision' in
  `docs/adr/0001-data-sources-and-licensing.md`).
- Wikidata: <https://www.wikidata.org/wiki/Wikidata:Licensing> states that all
  structured data is released under Creative Commons Zero.

Both local copies are gitignored. They are inputs, not outputs.

## Refreshing the inputs

```bash
# ccf-deadlines: a fresh checkout of the main branch
rm -rf data/sources/ccf-deadlines
git clone --depth 1 https://github.com/ccfddl/ccf-deadlines data/sources/ccf-deadlines

# Wikidata: academic conference series (Q47258130) that have a dblp venue id
# (P8926) or a WikiCFP series id (P5127), with website and short name
curl -s -H "Accept: application/sparql-results+json" \
  --data-urlencode query@data/sources/wikidata/conference-series.rq \
  https://query.wikidata.org/sparql -o data/sources/wikidata/conference-series.json
```

The query file `conference-series.rq` sits beside its result. The run on
2026-12-10 returned 4,166 series, 531 of them with a website.

## Matching

```bash
uv run conftrack find-sites data/venues \
  --ccfddl data/sources/ccf-deadlines \
  --wikidata data/sources/wikidata/conference-series.json \
  --out data/work/site-candidates.yaml
```

Venues are matched by acronym. Punctuation and a leading IEEE or ACM are
ignored, so "USENIX-Security" meets "USENIX Security" and "SP" meets "S&P".
Acronyms collide, so a match is graded:

- **strong**: the names agree (similarity at least 0.75 after dropping
  boilerplate words), or they roughly agree (at least 0.5) and the CORE rank
  ccf-deadlines records equals ours;
- **weak**: the acronym agrees and the names do not. These are kept for
  review and never used unreviewed.

For ccf-deadlines the candidate is the latest edition's page, which is where
the call for papers is. For Wikidata it is the series homepage.

## Coverage on 2026-12-10

Venues ranked in ICORE2026 with at least one strong candidate:

| Rank | Strong / total |
| ---- | -------------- |
| A\*  | 58 / 62        |
| A    | 91 / 108       |
| B    | 119 / 249      |
| C    | 78 / 381       |

Of the 21 A\* and A venues left, 8 have weak candidates only (EuroCrypt,
SIGMETRICS, Interspeech, GD, ICSA, AAMAS, FSE, EuroSys) and 13 have none
(SiggraphA, UMAP, SEAMS, BPM, FOGA, TACAS, AIED, USENIX, CSF, APPROX/RANDOM,
ICER, ISLPED, ALENEX). These need a website entered by hand.

## Link check

```bash
uv run conftrack check-links data/venues data/work/site-candidates.yaml --out data/work/link-checks.yaml
uv run conftrack apply-links data/venues data/work/site-candidates.yaml \
  data/work/link-checks.yaml --reject data/link-rejects.yaml
```

`check-links` requests only strong candidates, with the user agent
`conftrack-research/0.1`. It reads each host's `robots.txt` first and skips
pages it disallows, sends one request at a time per host, and waits 2 seconds
between them. A link passes if the page loads with a status below 400, does
not redirect to a domain-parking host (`ww1.`, `ww16.`, ...), and names the
venue by acronym or full name.

`apply-links` writes the passing Wikidata link as `homepage` and the passing
ccf-deadlines link as that year's `editions` entry. Each gets `source_url` and
`verified` (the check date). Existing links are never replaced: a different
link is reported as a conflict. URLs in `data/link-rejects.yaml` passed the
check but are not the venue's site, and are never written.

The run on 2026-12-10 checked 504 URLs: 424 passed, 31 returned an HTTP error,
27 did not name the venue, 17 were unreachable and 11 were disallowed by
`robots.txt`. Two passing links were rejected after review. It added 133
homepages and 290 edition links. ICORE2026 venues with at least one link:

| Rank | Linked / total |
| ---- | -------------- |
| A\*  | 55 / 62        |
| A    | 85 / 108       |
| B    | 104 / 249      |
| C    | 58 / 381       |
