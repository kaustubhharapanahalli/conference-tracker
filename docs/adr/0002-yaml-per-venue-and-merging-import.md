---
type: ADR
title: "ADR 0002: One YAML file per venue, merged on import"
description: Why venue data lives in per-venue YAML files and why the CORE importer merges instead of regenerating.
resource: docs/adr/0002-yaml-per-venue-and-merging-import.md
tags: [conference-tracker, data-model, importer]
timestamp: 2026-11-19T19:45:00+00:00
status: accepted
---

# ADR 0002: One YAML file per venue, merged on import

## Context

Venue data comes from two kinds of writer. Importers (CORE now, others later)
own some fields. People, through pull requests, add categories, tracks and
deadlines. A regenerated single file would erase the hand-added data on every
import and make every pull request conflict with every other.

## Decision

- One `data/venues/<id>.yaml` per venue, written in a fixed key order so
  unchanged input gives byte-identical files.
- The CORE importer matches existing files by CORE id, not by file name. It
  rewrites only `name`, `acronym`, `for_codes`, `core` and ranks with
  `system: core`, and keeps everything else.
- Ids are slugs of the acronym, else the title. When two venues would share a
  slug, both get a `-core<id>` suffix, so no venue silently owns a contested
  name and the result does not depend on CSV row order.
- Everything is validated before anything is written. A bad import leaves the
  directory untouched.
- A venue that leaves the CSV is reported as orphaned, never deleted.

## Consequences

- A file, once created, keeps its id even if CORE later renames the acronym.
- The guards are tested: determinism, re-import as a no-op, preserved
  hand-added fields, untouched directory on a bad CSV, refusal to overwrite a
  hand-added venue that owns an id.
