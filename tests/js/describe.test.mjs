// Unit tests for "Describe your paper" (card #26): each word rule.
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { describe } from "../../site/describe.js";
import { toJSON } from "../../site/facets.js";

const THEMES = [
  { id: "av", name: "Autonomous vehicles and transportation" },
  { id: "robots", name: "Robots and embodied AI" },
  { id: "llm", name: "Language models and generative AI" },
  { id: "quantum", name: "Quantum computing" },
];
const d = (text, opt = {}) => describe(text, { themes: THEMES, ...opt });

test("the owner's example sets topic, rank, Europe with unannounced places, and the window", () => {
  const { f, got } = d("autonomous driving, A or better, Europe, 6 months");
  assert.deepEqual([...f.themes], ["av"]);
  assert.equal(f.rank, "a");
  assert.deepEqual([...f.regions], ["eu"]);
  assert.equal(f.regionUnknown, true);
  assert.equal(f.within, 182);
  assert.equal(got.length, 4);
});

test("topic words set only topics the data has; an unlisted topic matches its own name", () => {
  assert.deepEqual([...d("robot manipulation").f.themes], ["robots"]);
  assert.deepEqual([...d("graph neural networks").f.themes], [], "graphs is not in this data");
  assert.deepEqual([...d("work on quantum computing").f.themes], ["quantum"]);
  assert.deepEqual([...describe("robot manipulation").f.themes], [], "no topics in the data: none set");
});

test("area words set areas, unless a topic matched too", () => {
  assert.deepEqual([...d("databases and privacy").f.areas].sort(), ["data", "security"]);
  assert.deepEqual([...d("machine learning for robots").f.areas], []);
  assert.deepEqual([...d("robot learning").f.areas], []);
  assert.deepEqual([...describe("robot learning").f.areas], ["ai"], "without topics the area stays");
});

test("rank phrases", () => {
  assert.equal(d("A* only").f.rank, "astar");
  assert.equal(d("A* or A").f.rank, "a");
  assert.equal(d("ranked A").f.rank, "a");
  assert.equal(d("at least B").f.rank, "b");
  assert.equal(d("anything").f.rank, "all");
});

test("acceptance: a percentage rounds up to the next ceiling; 'selective' is 30%", () => {
  assert.equal(d("under 15%").f.acc, 20);
  assert.equal(d("25 %").f.acc, 30);
  assert.equal(d("35%").f.acc, 40);
  assert.equal(d("a selective venue").f.acc, 30);
});

test("regions, kinds and software", () => {
  assert.deepEqual([...d("north america or asia").f.regions].sort(), ["asia", "na"]);
  assert.deepEqual([...d("a journal").f.types], ["journal"]);
  assert.deepEqual([...d("workshop").f.types], ["workshop"]);
  assert.equal(d("a tool paper").f.sw, true);
});

test("time: months, weeks and 'next year' to the nearest window not shorter", () => {
  assert.equal(d("3 months").f.within, 90);
  assert.equal(d("2 weeks").f.within, 30);
  assert.equal(d("next year").f.within, 365);
  assert.equal(d("in 20 months").f.within, 365);
});

test("submission facts only when the data has them", () => {
  assert.deepEqual([...d("double-blind with a rebuttal, open access", { facts: true }).f.facts].sort(), ["double_blind", "open_access", "rebuttal"]);
  assert.deepEqual([...d("arxiv preprint", { facts: true }).f.facts], ["preprints_allowed"]);
  assert.equal(d("double-blind").f.facts.size, 0);
});

test("nothing matched: no phrases, and an empty state", () => {
  const { f, got } = d("xyzzy plugh");
  assert.deepEqual(got, []);
  assert.equal(JSON.stringify(toJSON(f)), JSON.stringify(toJSON(describe("").f)));
  assert.deepEqual(describe(undefined).got, []);
});

test("determinism: the same text gives the same filters", () => {
  const t = "LLM safety, A*, Europe, 25%, 3 months";
  assert.deepEqual(toJSON(d(t).f), toJSON(d(t).f));
  assert.deepEqual(d(t).got, d(t).got);
});
