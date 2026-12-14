---
type: Reference
title: Submission facts
description: The nine submission facts an edition may carry, how each is obtained (rules, an approved model suggestion, or by hand), and how to run the rules and review suggestions.
resource: docs/submission-facts.md
tags: [conference-tracker, submission-facts, extraction, review]
timestamp: 2026-12-12T18:00:00+00:00
---

# Submission facts

Card #24 ("Extract submission facts from CFP and submission pages into schema")
reads the rules a call for papers sets for authors: page limit, template,
anonymity, rebuttal, preprint and dual-submission policy, open access and
charges. Card #25 ("Model suggestions for pages the rules miss, approved by a
person") fills the gaps with a language model, but only through a person's
approval.

## The facts

An edition may carry a `submission` block. Every fact is optional.

| Fact                      | Value                                                    | Means                                                         |
| ------------------------- | -------------------------------------------------------- | ------------------------------------------------------------- |
| `page_limit`              | whole number, 1 to 60                                    | Page limit of a main-track paper, as the call states it       |
| `references_excluded`     | boolean                                                  | References do not count towards the page limit                |
| `template`                | `acm`, `ieee`, `lncs`, `neurips`, `aaai`, `acl`, `other` | The required paper template                                   |
| `double_blind`            | boolean                                                  | Reviewing is double-blind                                     |
| `rebuttal`                | boolean                                                  | Authors can respond to reviews before the decision            |
| `preprints_allowed`       | boolean                                                  | Posting the submission as a preprint (e.g. arXiv) is allowed  |
| `dual_submission_allowed` | boolean                                                  | The paper may be under review elsewhere at the same time      |
| `open_access`             | boolean                                                  | Accepted papers are published open access by default          |
| `article_charge`          | boolean                                                  | Authors pay an article processing or publication charge (APC) |

Each fact carries where it came from:

```yaml
submission:
  page_limit:
    value: 8
    source_url: https://example.org/2027/cfp
    verified: "2026-12-12"
    basis: rules
```

**Unknown is not "no".** An absent fact is unknown. `false` means the page
says no. Nothing in the pipeline writes `false` because it found nothing.

**No wording is kept.** Venue files hold only the normalised value, the page
and the date, never a sentence from the page (decision 7 in
`docs/adr/0001-data-sources-and-licensing.md`). The schema rejects any other
key on a fact, so evidence text or a locator cannot reach a venue file.

## The three bases

| Basis            | Written by                                 | Replaced by                               |
| ---------------- | ------------------------------------------ | ----------------------------------------- |
| `rules`          | `apply-facts`, from the rule extractor     | A later `apply-facts` that reads a change |
| `model-approved` | `review-facts`, after a person approves it | Only a later approved suggestion, or hand |
| `hand`           | A person editing the venue file            | Nothing in the pipeline                   |

The rules never replace `hand` or `model-approved`: both carry a person's
judgement. A suggestion never replaces `rules` or `hand`. See
`docs/adr/0003-model-suggestions-need-approval.md` for why.

## What the site shows

`build-site` adds `submission: {fact: value}` to each venue, from the edition
whose deadline is next (on or after the build date), else from the latest
edition with any fact. A venue with no known fact has no `submission` key.

## Running the rules (card #24)

```bash
uv run conftrack extract-facts data/venues     # writes data/work/fact-proposals.yaml and fact-review.csv
uv run conftrack apply-facts data/venues       # writes ok proposals into the editions
uv run conftrack validate data/venues
```

`extract-facts` reads, for each venue with an edition:

1. the call for papers recorded with its categories (card #5), or else the
   "Call for Papers" link on the newest edition's page;
2. the submission or author-guidelines page that the call links to, if any.

It skips a call whose address names another track or event (a workshop, a
journal track, student volunteers, a co-located conference). It obeys
`robots.txt`, sends User-Agent `conftrack-research/0.1`, and waits `--delay`
seconds (default 2) between two requests to one host.

Each fact has one rule in `src/conftrack/facts.py`. The rules are
conservative: a rule returns nothing when the page contradicts itself, and a
fact the two pages disagree on is left unknown (listed under `conflicts`).
Sentences about other tracks (short papers, posters, demos, workshops,
proposals, special sessions) and the camera-ready version are ignored. A page
limit inside parentheses, or in a sentence that names no track, takes its
track from the words before the parenthesis or the heading above it. A length
the call only recommends is not a limit. A charge that depends on the author
(membership, institution, choosing open access) or that belongs to a journal
route is not an article charge, and an open-access preprint is not
open-access proceedings. Newlines in a page's HTML source are read as spaces,
so a wrapped paragraph stays one sentence.

The proposals file and the review sheet are gitignored. For each fact they
hold the value, the page and the character offset of the evidence in that
page's visible text, never the text itself. Check a doubtful value by opening
the page. Then correct the proposals file, or set a venue's `status` to
anything but `ok` to skip it, before `apply-facts`.

`apply-facts` is idempotent. It keeps `verified` when a fact is unchanged.

A `rules` fact that a later run no longer finds is withdrawn (made unknown,
never "no"), but only when the page it was read from was read again in that
run. Otherwise a fixed rule could never take back what an old rule wrote: the
precision check of 2026-12-14 left 42 such facts, 31 of them article charges.
A fact whose page failed to load, or came from a page not read this run (a
call that moved), is kept, and a `hand` or `model-approved` fact is never
withdrawn. The command reports withdrawn facts as `withdrawn`.

## Running and reviewing suggestions (card #25)

Suggestions call the Anthropic API and are billed to the owner of the key.
Run them only with that person's go-ahead.

```bash
export ANTHROPIC_API_KEY=...                   # suggest-facts fails clearly without it
uv run conftrack suggest-facts data/venues --limit 10
uv run conftrack review-facts data/venues
```

`suggest-facts` takes the venues whose rule run read the call for papers,
best-ranked first, and up to `--limit` of them. For each, it asks the model
(`--model`, default `claude-opus-5-5`) only about the facts that are still
unknown. A fact counts as known if the edition has it, if the rules found
it, or if it already has a suggestion of any status. It sends the visible
text of the call and its guidelines page, fetched again under the same
`robots.txt` and rate rules. The model answers in a fixed JSON schema:
`found`, `value`, the page, and a short locator. The locator is a heading, or
the first words of the supporting sentence, so a person can find it.

Answers go to `data/work/fact-suggestions.yaml` (gitignored) with
`status: pending`. Earlier suggestions are kept as they are, so a rejected
one is not asked again.

`review-facts` shows each pending suggestion with its page and locator and
asks: approve, reject, skip or quit. It records each answer in the
suggestions file and appends the session's decisions to `local/ledger.md`
(gitignored). Then it writes every approved suggestion with
`basis: model-approved`. For a non-interactive review, list the approved ids,
one per line, in a file:

```bash
uv run conftrack review-facts data/venues --approve-file approved.txt
```

Guards, each with a test in `tests/unit/test_suggest.py`:

- Nothing is written without approval: pending and rejected suggestions never
  reach a venue file.
- A suggestion never replaces a `rules` or `hand` fact.
- The locator is never written to a venue file.
