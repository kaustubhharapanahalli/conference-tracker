---
type: Reference
title: Cross-cutting research themes
description: What a theme is, how the theme vocabulary is written, how venues are tagged with themes at two levels, and how to re-run the tagging.
resource: docs/themes.md
tags: [conference-tracker, themes, taxonomy, provenance]
timestamp: 2026-12-12T12:00:00+00:00
---

# Cross-cutting research themes

A theme (card #23) is a research topic that cuts across the taxonomy's areas.
Work on autonomous vehicles, for example, goes to robotics, vision, systems
and AI venues alike, so no single taxonomy node can hold it. A venue's themes
answer "where can I send a paper on this?" across areas.

## The vocabulary

`data/themes.yaml` lists the themes in display order. Each theme has:

| Field           | Meaning                                                                                                                    |
| --------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `id`, `name`    | A stable slug and the name shown on the site.                                                                              |
| `keywords`      | Lower-case phrases that name the theme in a call for papers. A phrase may serve several themes.                            |
| `core_nodes`    | Taxonomy nodes whose venues are about the theme.                                                                           |
| `related_nodes` | Taxonomy nodes whose venues are a usual home for the theme.                                                                |
| `ignore_near`   | Optional. Words that void the theme's keyword hits in the same sentence of a page, such as a policy on authors using LLMs. |

The file is checked when it loads: ids are unique slugs, every theme has
keywords, no keyword is listed twice in one theme, every node exists in
`data/taxonomy.yaml`, and no node is both core and related for one theme.
`conftrack validate` also rejects a venue theme that the vocabulary lacks.

Keywords must be specific. A theme is named by a call that uses a keyword in
its topics list or twice on the page, so a single common word ("traffic",
"social", "benchmark") would name the theme on venues of every kind. The
comments in `data/themes.yaml` record each keyword that was dropped or added
and why.

## The two levels

For each venue and theme, the first rule that holds decides:

1. **named**, basis `cfp-keywords`: the call for papers names a theme
   keyword, either in a bullet of its topics list or at least twice on the
   page (`MIN_HITS` in `src/conftrack/themes.py`);
2. **named**, basis `nodes`: the venue carries a core node;
3. **related**, basis `nodes`: the venue carries a related node, and the call
   does not name the theme.

A venue carries a node if one of its categories is that node or lies below
it. `via` lists what matched, at most four entries: vocabulary terms for
`cfp-keywords`, node ids for `nodes`. `source_url` is the call for papers
that was read, or for `nodes` the page the category was read from.

A person may add an entry with `basis: hand`. Tools never change or remove
it, and no proposal replaces it.

## What is stored

Venue files hold only theme ids, our own vocabulary terms and taxonomy node
ids, each with the page it came from. No call-for-papers wording is copied,
as for categories (decision 7 in
`docs/adr/0001-data-sources-and-licensing.md`).

The site's `venues.json` carries a top-level `themes: [{id, name}]` and, per
venue, `themes: [{t, level, via}]`.

## Re-running

```bash
uv run conftrack extract-themes data/venues \
  --out data/work/theme-proposals.yaml --review data/work/theme-review.csv
uv run conftrack apply-themes data/venues data/work/theme-proposals.yaml
uv run conftrack validate data/venues
```

`extract-themes` reads each linked venue's page and its call-for-papers link,
as `extract-categories` does. It reads `robots.txt` first and respects it,
sends the user agent `conftrack-research/0.1`, and spaces requests to one
host two seconds apart (`--delay`). Up to eight hosts run in parallel
(`--workers`). A call for papers that is a PDF or another binary file is not
read (status `cfp-not-html`). When no call is found (status `no-cfp`), the
page's hits are kept in the work file for review but are not applied.

Both outputs are gitignored work files. Review them before applying.
`apply-themes` is idempotent:

- an entry that has not changed keeps its `verified` date;
- `hand` entries are kept;
- when a venue's call could not be read, its earlier `cfp-keywords` entries
  are kept and only its `nodes` entries are refreshed.

Re-run after editing the vocabulary or the taxonomy, or after
`apply-categories` changes a venue's nodes.
