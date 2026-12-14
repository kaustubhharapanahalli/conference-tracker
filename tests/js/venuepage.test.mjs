// Unit tests for the venue page (card #12 history; card #24 submission facts).
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { editionRows, rateText, submissionFacts, SUBMIT_FACTS } from "../../site/venuepage.js";

const ed = (year, deadlines, extra = {}) => ({ year, source_url: "https://x.org", verified: "2026-12-11", deadlines, ...extra });
const dl = (kind, due, extra = {}) => ({ kind, due, ...extra });
const venue = (id, nodes, editions) => ({ id, acronym: id.toUpperCase(), name: id, categories: nodes.map((node) => ({ node })), editions });

// --- the venue page ----------------------------------------------------------------

const neur = venue("neur", ["dl"], [
  ed(2024, [dl("abstract", "2024-05-15T20:00:00+00:00"), dl("paper", "2024-05-22T20:00:00+00:00"), dl("notification", "2024-09-25T23:59:59-12:00")], {
    url: "https://neur.cc/2024", location: "Vancouver, Canada",
    acceptance: { submitted: 15671, accepted: 4037, source_url: "https://neur.cc/facts", via_url: "https://github.com/x/rates.yml" },
  }),
  ed(2027, [dl("paper", "2027-05-20T23:59:59-12:00", { estimated: true })]),
]);

test("history rows run newest first, with the dates, place and acceptance of each year", () => {
  const rows = editionRows(neur);
  assert.deepEqual(rows.map((r) => r.year), [2027, 2024]);
  assert.equal(rows[1].location, "Vancouver, Canada");
  assert.equal(rows[1].url, "https://neur.cc/2024");
  assert.deepEqual(rows[1].dates.map((d) => d.kind), ["abstract", "paper", "notification"]);
  assert.equal(rows[1].acceptance.rate, 4037 / 15671);
  assert.equal(rows[0].acceptance, null);
  assert.equal(rows[0].dates[0].estimated, true);
});

test("an acceptance rate reads as a percentage with its counts", () => {
  assert.equal(rateText({ submitted: 15671, accepted: 4037 }), "25.8% (4,037 of 15,671)");
  assert.equal(rateText({ submitted: 3, accepted: 3 }), "100.0% (3 of 3)");
});

// --- submission facts (card #24) ----------------------------------------------------

const fact = (value, url = "https://c.org/cfp") => ({ value, source_url: url, verified: "2026-12-12", basis: "rules" });
const TODAY = "2026-12-12";

test("the facts shown are the five the venue page lists, in a fixed order", () => {
  assert.deepEqual(SUBMIT_FACTS.map(([k]) => k), ["page_limit", "double_blind", "rebuttal", "preprints_allowed", "open_access"]);
});

test("facts come from the edition with the next deadline, each with its own source", () => {
  const v = venue("c", [], [
    ed(2026, [dl("paper", "2026-02-01T23:59:00-12:00")], { submission: { double_blind: fact(false, "https://c.org/2026") } }),
    ed(2027, [dl("paper", "2027-02-01T23:59:00-12:00")], {
      submission: { page_limit: fact(8), references_excluded: fact(true), double_blind: fact(true, "https://c.org/2027/review"), rebuttal: fact(false) },
    }),
  ]);
  const rows = Object.fromEntries(submissionFacts(v, TODAY).map((r) => [r.key, r]));
  assert.equal(rows.page_limit.text, "8 pages, references excluded");
  assert.equal(rows.double_blind.text, "Yes");
  assert.equal(rows.double_blind.source_url, "https://c.org/2027/review");
  assert.equal(rows.rebuttal.text, "No");
  assert.equal(rows.rebuttal.value, false);
  assert.equal(rows.rebuttal.year, 2027);
});

test("unknown stays distinct from no: an absent fact is Unknown, with no source", () => {
  const v = venue("c", [], [ed(2027, [dl("paper", "2027-02-01T23:59:00-12:00")], { submission: { rebuttal: fact(false) } })]);
  const rows = Object.fromEntries(submissionFacts(v, TODAY).map((r) => [r.key, r]));
  assert.equal(rows.rebuttal.text, "No");
  assert.equal(rows.preprints_allowed.value, null);
  assert.equal(rows.preprints_allowed.text, "Unknown");
  assert.equal(rows.preprints_allowed.source_url, null);
});

test("with no facts on the next edition, the latest edition with facts is used", () => {
  const v = venue("c", [], [
    ed(2025, [dl("paper", "2025-02-01T23:59:00-12:00")], { submission: { open_access: fact(true, "https://c.org/2025") } }),
    ed(2027, [dl("paper", "2027-02-01T23:59:00-12:00")]),
  ]);
  const oa = submissionFacts(v, TODAY).find((r) => r.key === "open_access");
  assert.equal(oa.text, "Yes");
  assert.equal(oa.year, 2025);
});

test("guard: a venue with no facts at all gives every fact as Unknown, never No", () => {
  const rows = submissionFacts(venue("c", [], [ed(2027, [])]), TODAY);
  assert.equal(rows.length, 5);
  assert.ok(rows.every((r) => r.value === null && r.text === "Unknown"));
  assert.ok(submissionFacts({ id: "x" }, TODAY).every((r) => r.value === null));
});

test("determinism: the same venue and day give the same rows", () => {
  const v = venue("c", [], [ed(2027, [dl("paper", "2027-02-01T23:59:00-12:00")], { submission: { page_limit: fact(10) } })]);
  assert.deepEqual(submissionFacts(v, TODAY), submissionFacts(structuredClone(v), TODAY));
});
