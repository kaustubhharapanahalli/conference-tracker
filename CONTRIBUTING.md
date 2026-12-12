# Contributing

Thank you for helping keep the tracker right. Most contributions are data: a
venue that is missing, or a deadline that has moved. Both are one YAML file in
`data/venues/`, so every change is a small diff that a reviewer can check
against the page you read it from.

If you would rather not edit YAML, open an issue with the "Add a venue" or
"Update a deadline" form instead. Both ask for the link you read the
information on, and a maintainer makes the change.

## The rules

These are checked in CI on every pull request. A pull request that breaks one
fails, with a message naming the file, the place in the file and the rule.

1. **Every date and link has a source.** Every deadline, edition, track,
   special issue, homepage and category you add or change carries a
   `source_url` (the page you read it on, preferably the venue's own) and a
   `verified` date (the day you read it, as `YYYY-MM-DD`). A deadline may use
   its edition's `source_url` and `verified` instead of its own. Rule name:
   `missing-source`.
2. **A changed item is re-verified.** If you change anything about an item
   (a due time, a place, a link), set its `verified` to the day you checked.
   If a deadline uses its edition's source, re-verify the edition, or give the
   deadline its own `source_url` and `verified`. A `verified` date never moves
   backwards. Rule name: `stale-verified`.
3. **Every due time has an explicit UTC offset.** Write
   `2027-01-17T23:59:00-12:00`, never `2027-01-17 23:59`. Anywhere on Earth
   (AoE) is `-12:00`. Put the time zone as the venue writes it in
   `timezone_label` (for example `AoE`). The schema rejects a time without an
   offset.
4. **CORE-owned fields are never edited by hand.** For a venue that came from
   the CORE rankings (its file has a `core:` key), `name`, `acronym`,
   `for_codes`, `core` and every rank with `system: core` belong to the CORE
   importer, which overwrites them on the next import. If one is wrong, open an
   issue; do not edit it. Do not add `core:` or a CORE rank to a venue by
   hand, and do not delete a CORE venue's file. Rule name: `core-owned`.
5. **Never copy call-for-papers text.** Record dates, links and short labels
   in your own words. Do not paste paragraphs, topic lists or other text from
   a venue's page into a file.

## Licensing of contributions

The code is MIT licensed (see `LICENSE`). The deadline data is published
under the Creative Commons Attribution-ShareAlike 3.0 license (CC BY-SA 3.0),
because part of it is read from WikiCFP, whose content carries that license.
CORE's ranks carry no license, are not ours to relicense, and remain CORE's. By opening a pull request you agree that your data
changes are published under CC BY-SA 3.0 and your code changes under MIT. See
`docs/adr/0001-data-sources-and-licensing.md` for where each source's data
comes from and its terms.

## Add a venue

1. Pick an `id`: lower-case letters, digits and single hyphens, usually the
   acronym (`icml`). The file is `data/venues/<id>.yaml`. Search
   `data/venues/` first; most conferences already exist from the CORE import.
2. Write the file. The example below passes every check and shows each kind
   of item. `type` is `conference`, `journal` or `workshop`. Category `node`s
   are ids from `data/taxonomy.yaml`; use `basis: hand` for a category you
   chose yourself.
3. Run the checks (see 'Run the checks locally') and open a pull request.

```yaml
id: stexample
name: International Workshop on Spatio-Temporal Examples
acronym: STEx
type: workshop
homepage:
  url: https://stex.example.org
  source_url: https://stex.example.org
  verified: "2026-12-11"
categories:
  - node: spatio-temporal-ml
    source_url: https://stex.example.org/2027/call
    verified: "2026-12-11"
    basis: hand
editions:
  - year: 2027
    url: https://stex.example.org/2027
    location: Lisbon, Portugal
    start: "2027-07-12"
    end: "2027-07-12"
    review_model: double-blind
    source_url: https://stex.example.org/2027/call
    verified: "2026-12-11"
    deadlines:
      - kind: paper
        due: "2027-03-01T23:59:00-12:00"
        timezone_label: AoE
      - kind: notification
        due: "2027-04-15T23:59:00-12:00"
        timezone_label: AoE
        source_url: https://stex.example.org/2027/dates
        verified: "2026-12-11"
```

The paper deadline uses its edition's source (the call page). The
notification was read on a separate dates page, so it carries its own.

## Update a deadline

Find the venue's file and the edition for the right year. Change the `due`
time, then set `verified` to today, on the deadline if it has its own
`source_url`, or on the edition if not. If you read the new date on a
different page, put that page in `source_url` too.

For example, if the paper deadline above moves by a week, and you read it on
20 January 2027, the edition changes in two lines:

```yaml
- year: 2027
  source_url: https://stex.example.org/2027/call
  verified: "2027-01-20" # was 2026-12-11
  deadlines:
    - kind: paper
      due: "2027-03-08T23:59:00-12:00" # was 2027-03-01
      timezone_label: AoE
```

To add a deadline for a year the file does not have yet, add a new edition
with its own `year`, `source_url` and `verified`. Keep an edition's
deadlines in time order.

A date that a venue has not announced yet may be marked `estimated: true`.
Those are projected from the previous edition by
`uv run conftrack seed-deadlines` (see `docs/data-sources/deadlines.md`);
replace an estimate with the announced date as soon as there is one.

One limit of the re-verification check: dates are compared by day, so an item
that was already verified today on the base branch cannot be changed again
the same day without failing `stale-verified`. Say so in the pull request and
a maintainer will merge it by hand.

## Run the checks locally

You need [uv](https://docs.astral.sh/uv/) and, for the browser tests,
[Node.js](https://nodejs.org/).

```bash
uv sync
uv run pytest -q                                   # unit, functional and doctests
node --test tests/js/*.test.mjs                    # browser logic
uv run conftrack validate data/venues              # every venue against the schema
uv run conftrack check-sources data/venues --base-ref origin/main   # your changes against main
```

`check-sources` compares your working tree's `data/venues/` with the same
directory at `origin/main` (run `git fetch origin` first). It prints one line
per problem, for example:

```text
data/venues/stexample.yaml: editions[year=2027]/deadlines[kind=paper]: [stale-verified] changed, but its parent's verified is still 2026-12-11; set it to the date you checked source_url
```

## How pull requests are reviewed

1. CI runs the tests, validates every venue file, and runs `check-sources`
   against the base branch. All of it must pass.
2. A maintainer opens each `source_url` you added or changed and checks that
   the date or link is there. A pull request whose source does not show the
   change is not merged, however well formed.
3. Code changes need tests for any new behavior: unit and functional tests,
   written before the code.

Use the pull request template's checklist; it repeats the rules above.
