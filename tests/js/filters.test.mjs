// Unit tests for the venue browser's filtering and grouping (card #6).
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { buildTree, matches, groupByArea, categoryLabels, filterOptions, DEFAULT_STATE } from "../../site/filters.js";

const TREE = buildTree([
  { id: "systems", name: "Systems", parent: null },
  { id: "computer-architecture", name: "Computer Architecture", parent: "systems" },
  { id: "memory-and-storage", name: "Memory and Storage", parent: "computer-architecture" },
  { id: "ai", name: "AI", parent: null },
  { id: "machine-learning", name: "Machine Learning", parent: "ai" },
  { id: "data", name: "Data", parent: null },
  { id: "databases", name: "Databases", parent: "data" },
]);

const rank = (value, edition = "ICORE2026", current = true) => ({ system: "core", value, edition, current });
const cat = (node) => ({ node, source_url: "https://x.org", verified: "2026-12-10", basis: "cfp-topics" });

const MICRO = { id: "micro", acronym: "MICRO", name: "Microarchitecture", type: "conference", ranks: [rank("A*")], categories: [cat("computer-architecture"), cat("memory-and-storage")] };
const VLDB = { id: "vldb", acronym: "VLDB", name: "Very Large Data Bases", type: "conference", ranks: [rank("A*")], categories: [cat("machine-learning"), cat("databases")] };
const ICML = { id: "icml", acronym: "ICML", name: "Machine Learning", type: "conference", ranks: [rank("A*")], categories: [cat("machine-learning")] };
const EDBT = { id: "edbt", acronym: "EDBT", name: "Extending Database Technology", type: "conference", ranks: [rank("A")], categories: [cat("databases")] };
const OLD = { id: "old", acronym: "OLD", name: "Old Workshop", type: "conference", ranks: [rank("B", "CORE2018", false)], categories: [cat("databases")] };
const NAT = { id: "nat", acronym: "NAT", name: "National Meeting", type: "conference", ranks: [rank("National")] };
const ALL = [OLD, NAT, EDBT, ICML, VLDB, MICRO];

const ids = (vs) => vs.map((v) => v.id);
const pick = (state) => ids(ALL.filter((v) => matches(v, { ...DEFAULT_STATE, ...state }, TREE)));

test("legacy-only venues are hidden by default and shown on request", () => {
  assert.deepEqual(pick({}), ["nat", "edbt", "icml", "vldb", "micro"]);
  assert.ok(pick({ legacy: true }).includes("old"));
});

test("search matches acronym or name, ignoring case", () => {
  assert.deepEqual(pick({ q: "micro" }), ["micro"]);
  assert.deepEqual(pick({ q: "data" }), ["edbt", "vldb"]);
});

test("an area matches the node and everything under it", () => {
  assert.deepEqual(pick({ area: "systems" }), ["micro"]);
  assert.deepEqual(pick({ area: "memory-and-storage" }), ["micro"]);
  assert.deepEqual(pick({ area: "ai" }), ["icml", "vldb"]);
});

test("the uncategorised area finds venues with no category", () => {
  assert.deepEqual(pick({ area: "none" }), ["nat"]);
});

test("rank filter has the four tiers and 'other' for the rest", () => {
  assert.deepEqual(pick({ rank: "A" }), ["edbt"]);
  assert.deepEqual(pick({ rank: "other" }), ["nat"]);
});

test("type and edition filter on the venue type and the shown rank's edition", () => {
  assert.deepEqual(pick({ type: "journal" }), []);
  assert.deepEqual(pick({ legacy: true, edition: "CORE2018" }), ["old"]);
});

test("guard: an unknown area matches nothing rather than everything", () => {
  assert.deepEqual(pick({ area: "no-such-node" }), []);
});

test("groups follow taxonomy order, a venue appears once per area, uncategorised last", () => {
  const groups = groupByArea([NAT, EDBT, ICML, VLDB, MICRO], TREE);
  assert.deepEqual(
    groups.map((g) => [g.id, g.name, ids(g.venues)]),
    [
      ["systems", "Systems", ["micro"]],
      ["ai", "AI", ["icml", "vldb"]],
      ["data", "Data", ["vldb", "edbt"]],
      ["none", "Uncategorised", ["nat"]],
    ],
  );
});

test("within a group venues are ranked: current first, then tier, then acronym", () => {
  const groups = groupByArea([OLD, EDBT, VLDB], TREE);
  assert.deepEqual(ids(groups.find((g) => g.id === "data").venues), ["vldb", "edbt", "old"]);
});

test("with an area chosen, matches form one group named after it", () => {
  const groups = groupByArea([ICML, VLDB], TREE, "machine-learning");
  assert.deepEqual(groups.map((g) => [g.name, ids(g.venues)]), [["Machine Learning", ["icml", "vldb"]]]);
});

test("grouping is deterministic whatever the input order", () => {
  const a = JSON.stringify(groupByArea([NAT, EDBT, ICML, VLDB, MICRO], TREE));
  const b = JSON.stringify(groupByArea([MICRO, VLDB, ICML, EDBT, NAT], TREE));
  assert.equal(a, b);
});

test("category labels are names in taxonomy order", () => {
  assert.deepEqual(categoryLabels(VLDB, TREE), ["Machine Learning", "Databases"]);
});

test("filter options list the types and editions present, sorted", () => {
  assert.deepEqual(filterOptions(ALL), { types: ["conference"], editions: ["CORE2018", "ICORE2026"] });
});

test("guard: a tree with an unknown parent is refused", () => {
  assert.throws(() => buildTree([{ id: "x", name: "X", parent: "missing" }]), /missing/);
});
