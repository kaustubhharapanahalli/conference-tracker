---
type: ADR
title: "ADR 0003: A model may only propose submission facts"
description: Why a language model's reading of a call for papers reaches a venue file only after a person approves it, and never over a fact from the rules or a person.
resource: docs/adr/0003-model-suggestions-need-approval.md
tags: [conference-tracker, submission-facts, language-model, review]
timestamp: 2026-12-12T18:00:00+00:00
status: accepted
---

# ADR 0003: A model may only propose submission facts

## Context

Card #24 reads submission facts (page limit, template, double-blind review,
rebuttal, preprint and dual-submission policy, open access, charges) from a
venue's call for papers with fixed rules. The rules are conservative by
design and leave many facts unknown: calls state the same policy in many
ways, often in a table or a sentence the rules do not recognise.

Card #25 asks a language model about those gaps. A model reads such pages
well, but it can be wrong in ways a rule cannot:

- it can state a fact the page does not contain, filled in from what is usual
  for the field or from an earlier year;
- it can take a rule for another track (short papers, a workshop) or for the
  camera-ready version as the main track's rule;
- its answer to the same page can change between runs or model versions, so
  it cannot be re-checked by running it again.

The site shows these facts to authors choosing where to submit. A wrong page
limit or anonymity rule can cost a desk rejection.

## Decision

1. A model may only propose. Its answers go to a gitignored work file with
   `status: pending`, never straight into a venue file.
2. A person approves or rejects each suggestion (`review-facts`), with the
   page and a short locator in front of them, so that checking means opening
   the page and finding the line. Only approved suggestions are written, with
   `basis: model-approved`.
3. A suggestion never replaces a fact with `basis: rules` or `basis: hand`.
   The rules' reading can be re-run and checked; a person's entry is
   authoritative.
4. The locator (a heading or the first words of a line) is a pointer for the
   reviewer. It stays in the work file and is never written to a venue file,
   the same as other page wording (decision 7 of ADR 0001).
5. The model is asked only about facts the rules, the venue file and earlier
   suggestions leave unknown, and it may answer "not found". A rejected
   suggestion is kept, so the same fact is not asked about again.
6. A run sends page text to the Anthropic API and is billed to the key's
   owner, so it runs only when that person starts it, with a `--limit`.
   Tests use a stand-in client and never call the API.

Who approved what is logged in `local/ledger.md` (gitignored), per
`AGENTS.md`. Venue files record only the basis.

## Consequences

- Coverage grows only as fast as a person reviews. That is the intended
  cost.
- `basis: model-approved` tells a reader that a person checked the value
  against the page, not that the model was right on its own.
- The rules treat `model-approved` like `hand` and never replace it. A
  stale approved fact is corrected by approving a new suggestion or by hand.
- Changing the model (`--model`) changes nothing already written: earlier
  suggestions keep their status and their recorded model id.
