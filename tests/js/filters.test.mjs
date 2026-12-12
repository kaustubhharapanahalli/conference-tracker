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

// --- next deadline (card #7) ---------------------------------------------------

import { nextDeadline } from "../../site/filters.js";

const NOW = new Date("2026-12-10T12:00:00Z");
const ed = (year, deadlines) => ({ year, source_url: "https://x.org", verified: "2026-12-10", deadlines });
const WITH_DATES = {
  ...ICML,
  editions: [
    ed(2026, [{ kind: "paper", due: "2026-01-28T23:59:59-12:00" }]),
    ed(2027, [
      { kind: "abstract", due: "2027-01-22T23:59:59-12:00" },
      { kind: "paper", due: "2027-01-29T23:59:59-12:00", source_url: "https://icml.cc/cfp", verified: "2026-12-10" },
      { kind: "notification", due: "2027-05-01T23:59:59-12:00" },
    ]),
  ],
};

test("the next deadline is the soonest abstract or paper date still ahead", () => {
  const d = nextDeadline(WITH_DATES, NOW);
  assert.deepEqual([d.kind, d.due, d.year, d.estimated, d.checked], ["abstract", "2027-01-22T23:59:59-12:00", 2027, false, false]);
});

test("a deadline counts as ahead until its own time zone's end of day has passed", () => {
  // 23:59 at UTC-12 on 22 January is 11:59 UTC on 23 January.
  assert.equal(nextDeadline(WITH_DATES, new Date("2027-01-23T11:00:00Z")).kind, "abstract");
  assert.equal(nextDeadline(WITH_DATES, new Date("2027-01-23T12:00:00Z")).kind, "paper");
  assert.equal(nextDeadline(WITH_DATES, new Date("2027-01-23T12:00:00Z")).checked, true);
});

test("notifications and other kinds are not submission deadlines", () => {
  assert.equal(nextDeadline(WITH_DATES, new Date("2027-02-01T00:00:00Z")), null);
});

test("estimated dates are flagged", () => {
  const v = { ...ICML, editions: [ed(2027, [{ kind: "paper", due: "2027-01-29T23:59:59-12:00", estimated: true }])] };
  assert.equal(nextDeadline(v, NOW).estimated, true);
});

test("a venue without deadlines has no next deadline", () => {
  assert.equal(nextDeadline(ICML, NOW), null);
});

test("the next deadline keeps the zone name the venue gave, for display as stated", () => {
  const v = { ...ICML, editions: [ed(2027, [{ kind: "paper", due: "2027-01-29T17:00:00-08:00", timezone_label: "PT" }])] };
  assert.equal(nextDeadline(v, NOW).timezone_label, "PT");
});

import { feedFor } from "../../site/filters.js";

const FEEDS = { venues: ["icml"], areas: ["ai", "ml"] };

test("calendar feeds: an area or venue with a built feed links to it", () => {
  assert.equal(feedFor("areas", "ml", FEEDS), "data/ics/areas/ml.ics");
  assert.equal(feedFor("venues", "icml", FEEDS), "data/ics/venues/icml.ics");
});

test("calendar feeds: no link where no feed was built, or for all areas", () => {
  assert.equal(feedFor("areas", "systems", FEEDS), null);
  assert.equal(feedFor("areas", "", FEEDS), null);
  assert.equal(feedFor("venues", "osdi", FEEDS), null);
  assert.equal(feedFor("areas", "ml", undefined), null);
});

// Cards #14, #15, #16, #17: venues CORE does not rank, and the software filter.
import { matches as matches2, DEFAULT_STATE as D2 } from "../../site/filters.js";

const JOURNAL = { id: "tpami", name: "Pattern Analysis", acronym: "TPAMI", type: "journal" };
const LEGACY = { id: "old", name: "Old Conf", acronym: "OLD", type: "conference", ranks: [{ system: "core", value: "B", edition: "CORE2018" }] };
const TOOLS = { id: "tools", name: "Tools Conf", acronym: "TC", type: "conference", ranks: [{ system: "core", value: "A", edition: "ICORE2026", current: true }],
  tracks: [{ kind: "tool-demo", accepts_software: true }] };

test("a venue CORE does not rank at all is shown by default; one with only legacy CORE ranks is not", () => {
  assert.equal(matches2(JOURNAL, D2, TREE), true);
  assert.equal(matches2(LEGACY, D2, TREE), false);
  assert.equal(matches2(LEGACY, { ...D2, legacy: true }, TREE), true);
});

test("the software filter keeps venues with a track that takes software as the contribution", () => {
  assert.equal(matches2(TOOLS, { ...D2, software: true }, TREE), true);
  assert.equal(matches2(JOURNAL, { ...D2, software: true }, TREE), false);
  assert.equal(matches2(JOURNAL, { ...D2, software: false }, TREE), true);
});

test("a date read from WikiCFP is not counted as found on the venue's own page (card #18)", () => {
  const v = {
    id: "w",
    editions: [{ year: 2027, source_url: "https://w.org/", deadlines: [
      { kind: "paper", due: "2027-03-01T23:59:59-12:00", basis: "wikicfp",
        source_url: "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=1" },
    ] }],
  };
  const d = nextDeadline(v, new Date("2027-01-01T00:00:00Z"));
  assert.deepEqual([d.checked, d.basis, d.source], [false, "wikicfp", "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=1"]);
});
