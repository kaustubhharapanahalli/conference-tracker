// Unit tests for the faceted filters (card #26).
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { buildTree } from "../../site/filters.js";
import {
  clearAll, cloneFilters, countWith, emptyFilters, emptyFixes, factOf, filterParts, fromJSON, passes, prep, regionOf, similar, toJSON, without, wouldEmpty,
} from "../../site/facets.js";

const NOW = Date.parse("2026-12-12T00:00:00Z");
const TREE = buildTree([
  { id: "ai", name: "Artificial Intelligence", parent: null },
  { id: "machine-learning", name: "Machine Learning", parent: "ai" },
  { id: "robotics", name: "Robotics", parent: "ai" },
  { id: "data", name: "Data", parent: null },
  { id: "databases", name: "Databases", parent: "data" },
]);
const rank = (value, current = true, edition = "ICORE2026") => ({ system: "core", value, edition, current });
const cat = (node) => ({ node, source_url: "https://x.org", verified: "2026-12-10", basis: "hand" });
const ed = (location, due, extra = []) => ({ year: 2027, location, source_url: "https://x.org", verified: "2026-12-01", deadlines: [{ kind: "paper", due }, ...extra] });
const acc = (accepted, submitted) => ({ year: 2025, accepted, submitted, source_url: "https://x.org", via_url: "https://y.org" });

function venues() {
  const vs = [
    { id: "icml", acronym: "ICML", name: "Machine Learning", type: "conference", for_codes: ["4611"], ranks: [rank("A*")], categories: [cat("machine-learning")],
      themes: [{ t: "llm", level: "named", via: ["x"] }], editions: [{ ...ed("Seoul, Korea", "2027-01-28T23:59:00-12:00"), acceptance: acc(270, 1000) }],
      submission: { double_blind: true, rebuttal: true, preprints_allowed: true } },
    { id: "colt", acronym: "COLT", name: "Learning Theory", type: "conference", for_codes: ["4611"], ranks: [rank("A*")], categories: [cat("machine-learning")],
      editions: [ed("Lyon, France", "2027-02-04T23:59:00-12:00", [{ kind: "notification", due: "2027-05-01T23:59:00-12:00" }])], submission: { double_blind: false } },
    { id: "icra", acronym: "ICRA", name: "Robotics and Automation", type: "conference", for_codes: ["4007"], ranks: [rank("A*")], categories: [cat("robotics")],
      themes: [{ t: "robots", level: "named", via: ["robotics"] }, { t: "llm", level: "related", via: ["y"] }], editions: [ed("Vienna, Austria", "2027-09-15T23:59:00-12:00")],
      tracks: [{ kind: "demo", accepts_software: true }] },
    { id: "vldb", acronym: "VLDB", name: "Very Large Data Bases", type: "conference", for_codes: ["4605"], ranks: [rank("A*")], categories: [cat("databases"), cat("machine-learning")],
      editions: [ed("", "2027-03-01T23:59:00-12:00")] },
    { id: "edbt", acronym: "EDBT", name: "Extending Database Technology", type: "conference", ranks: [rank("A")], categories: [cat("databases")], editions: [ed("Online", "2027-06-01T23:59:00-12:00")] },
    { id: "old", acronym: "OLD", name: "Old Meeting", type: "conference", ranks: [rank("B", false, "CORE2018")], categories: [cat("databases")] },
    { id: "jml", acronym: "JML", name: "Journal of ML", type: "journal", categories: [cat("machine-learning")] },
    { id: "loose", acronym: "LOOSE", name: "Unsorted Meeting", type: "workshop" },
  ];
  for (const v of vs) prep(v, TREE, NOW);
  return vs;
}
const V = venues();
const BY = new Map(V.map((v) => [v.id, v]));
const F = (over = {}) => Object.assign(emptyFilters(), over);
const pick = (f, opt = {}) => V.filter((v) => passes(v, f, { byId: BY, now: NOW, ...opt })).map((v) => v.id);

// --- prep and regions ---------------------------------------------------------------

test("prep works out tier, areas, nodes, region, acceptance and next deadline", () => {
  const icml = BY.get("icml");
  assert.equal(icml._tier, 0);
  assert.deepEqual(icml._areas, ["ai"]);
  assert.deepEqual([...icml._nodes].sort(), ["ai", "machine-learning"]);
  assert.deepEqual(icml._subs, ["machine-learning"]);
  assert.equal(icml._region, "asia");
  assert.equal(icml._acc.rate, 0.27);
  assert.equal(icml._next, Date.parse("2027-01-28T23:59:00-12:00"));
  assert.equal(BY.get("loose")._tier, 9);
  assert.equal(BY.get("vldb")._region, "unknown");
});

test("regionOf: countries to regions, online only when the whole location says so", () => {
  assert.equal(regionOf("Vienna, Austria"), "eu");
  assert.equal(regionOf("Vancouver, Canada"), "na");
  assert.equal(regionOf("Sydney, Australia"), "oc");
  assert.equal(regionOf("Online"), "online");
  assert.equal(regionOf("Online and Paris, France"), "eu");
  assert.equal(regionOf("Atlantis"), null);
  assert.equal(regionOf(""), null);
});

// --- each predicate --------------------------------------------------------------------

test("no filters: every venue with a current rank or none; old ranks on request", () => {
  assert.deepEqual(pick(F()), ["icml", "colt", "icra", "vldb", "edbt", "jml", "loose"]);
  assert.ok(pick(F({ legacy: true })).includes("old"));
});

test("area: a top area, a sub-area, and 'not yet sorted'", () => {
  assert.deepEqual(pick(F({ areas: new Set(["data"]) })), ["vldb", "edbt"]);
  assert.deepEqual(pick(F({ subs: new Set(["robotics"]) })), ["icra"]);
  assert.deepEqual(pick(F({ areas: new Set(["none"]) })), ["loose"]);
});

test("rank: at least the tier chosen; unranked venues only with 'include'", () => {
  assert.deepEqual(pick(F({ rank: "astar" })), ["icml", "colt", "icra", "vldb"]);
  assert.deepEqual(pick(F({ rank: "a" })), ["icml", "colt", "icra", "vldb", "edbt"]);
  assert.deepEqual(pick(F({ rank: "a", incl: true })), ["icml", "colt", "icra", "vldb", "edbt", "jml", "loose"]);
  assert.deepEqual(pick(F({ edition: "CORE2018", legacy: true })), ["old"]);
});

test("topic: named only, unless related areas are asked for", () => {
  assert.deepEqual(pick(F({ themes: new Set(["llm"]) })), ["icml"]);
  assert.deepEqual(pick(F({ themes: new Set(["llm"]), related: true })), ["icml", "icra"]);
});

test("acceptance rate: at or under the ceiling; an unknown rate only when asked", () => {
  assert.deepEqual(pick(F({ acc: 30 })), ["icml"]);
  assert.deepEqual(pick(F({ acc: 20 })), []);
  assert.ok(pick(F({ acc: 20, accUnknown: true })).includes("colt"));
  assert.ok(!pick(F({ acc: 20, accUnknown: true })).includes("icml"));
});

test("location: the region of the next edition; not announced only when asked", () => {
  assert.deepEqual(pick(F({ regions: new Set(["eu"]) })), ["colt", "icra"]);
  assert.deepEqual(pick(F({ regions: new Set(["eu"]), regionUnknown: true })), ["colt", "icra", "vldb", "jml", "loose"]);
  assert.deepEqual(pick(F({ regions: new Set(["online"]) })), ["edbt"]);
});

test("kind, software, decision announced, deadline window", () => {
  assert.deepEqual(pick(F({ types: new Set(["journal", "workshop"]) })), ["jml", "loose"]);
  assert.deepEqual(pick(F({ sw: true })), ["icra"]);
  assert.deepEqual(pick(F({ decided: true })), ["colt"]);
  assert.deepEqual(pick(F({ within: 90 })), ["icml", "colt", "vldb"]);
});

test("like: same field of research and a shared sub-area or named topic; never itself", () => {
  assert.deepEqual(pick(F({ like: "icml" })), ["colt"]);
  assert.ok(similar(BY.get("colt"), BY.get("icml")));
  // VLDB shares the sub-area but not the field of research.
  assert.ok(!similar(BY.get("vldb"), BY.get("icml")));
  assert.ok(!similar(BY.get("icml"), BY.get("icml")));
});

test("submission facts: only where the fact is true; unknown only when asked", () => {
  assert.deepEqual(pick(F({ facts: new Set(["double_blind"]) })), ["icml"]);
  const withUnknown = pick(F({ facts: new Set(["double_blind"]), factsUnknown: true }));
  assert.ok(withUnknown.includes("icml") && withUnknown.includes("vldb"));
  assert.deepEqual(pick(F({ facts: new Set(["double_blind", "rebuttal"]) })), ["icml"]);
});

// --- guards -----------------------------------------------------------------------------

test("guard: unknown is not false; false never passes, even with unknowns let in", () => {
  assert.equal(factOf(BY.get("colt"), "double_blind"), false);
  assert.equal(factOf(BY.get("colt"), "rebuttal"), null);
  assert.equal(factOf(BY.get("vldb"), "double_blind"), null);
  assert.ok(!pick(F({ facts: new Set(["double_blind"]), factsUnknown: true })).includes("colt"));
  assert.equal(factOf({ submission: { open_access: null } }, "open_access"), null);
});

test("guard: venues with no themes or submission data at all do not break any filter", () => {
  const bare = prep({ id: "bare", name: "Bare", type: "conference" }, TREE, NOW);
  assert.deepEqual(bare._themes, []);
  const all = F({ themes: new Set(["llm"]), facts: new Set(["open_access"]), like: "icml", regions: new Set(["eu"]), acc: 20 });
  assert.equal(passes(bare, all, { byId: BY, now: NOW }), false);
  assert.equal(passes(bare, F(), { byId: BY, now: NOW }), true);
  const odd = prep({ id: "odd", name: "Odd", themes: "not a list", submission: null }, TREE, NOW);
  assert.deepEqual(odd._themes, []);
  assert.equal(factOf(odd, "double_blind"), null);
});

test("guard: a 'like' venue that is not in the data is ignored rather than emptying the list", () => {
  assert.deepEqual(pick(F({ like: "gone" })), pick(F()));
});

test("guard: a ticked option's count equals the filter test's own count", () => {
  const test = (v, f) => passes(v, f, { byId: BY, now: NOW });
  const options = [
    (g) => g.areas.add("ai"), (g) => g.subs.add("databases"), (g) => (g.rank = "a"), (g) => g.themes.add("llm"), (g) => (g.acc = 30),
    (g) => g.regions.add("eu"), (g) => g.types.add("journal"), (g) => (g.sw = true), (g) => (g.decided = true), (g) => g.facts.add("double_blind"),
    (g) => (g.within = 30), (g) => (g.like = "icml"),
  ];
  for (const mod of options) {
    const g = cloneFilters(emptyFilters());
    mod(g);
    const direct = V.filter((v) => passes(v, g, { byId: BY, now: NOW })).length;
    assert.equal(countWith(V, g, test), direct);
    assert.equal(wouldEmpty(V, emptyFilters(), mod, test), direct === 0);
  }
  // A weight counts deadlines rather than venues, with the same test.
  assert.equal(countWith(V, F({ rank: "astar" }), test, (v) => (v.editions || []).length), 4);
});

// --- summary, clear all, empty helper ----------------------------------------------------

test("summary parts read as words and each one removes only itself", () => {
  const f = F({ themes: new Set(["av"]), rank: "a", regions: new Set(["eu"]), regionUnknown: true });
  const parts = filterParts(f, { theme: (id) => ({ av: "Autonomous vehicles" })[id] });
  assert.deepEqual(parts.map((p) => p.text), ["about Autonomous vehicles", "CORE rank A or A*", "in Europe (or not announced)"]);
  const g = without(f, "rank");
  assert.equal(g.rank, "all");
  assert.equal(g.themes.size, 1);
  assert.equal(f.rank, "a", "the original is not changed");
  assert.throws(() => without(f, "nope"), /unknown filter/);
});

test("Clear all resets every filter", () => {
  const busy = F({ areas: new Set(["ai"]), subs: new Set(["robotics"]), rank: "astar", legacy: true, edition: "X", themes: new Set(["llm"]), related: true, acc: 20, accUnknown: true,
    regions: new Set(["eu"]), regionUnknown: true, types: new Set(["journal"]), sw: true, decided: true, facts: new Set(["rebuttal"]), factsUnknown: true, within: 30, watched: true, like: "icml", incl: true });
  assert.ok(filterParts(busy).length > 10);
  const c = clearAll(busy);
  assert.deepEqual(toJSON(c), toJSON(emptyFilters()));
  assert.deepEqual(filterParts(c), []);
});

test("empty helper: loosens first, offers dropping the topic last, and counts each fix", () => {
  const test = (v, g) => passes(v, g, { byId: BY, now: NOW });
  const f = F({ themes: new Set(["llm"]), regions: new Set(["eu"]) });
  assert.equal(countWith(V, f, test), 0);
  const fixes = emptyFixes(f, (g) => countWith(V, g, test));
  assert.ok(fixes.length > 0);
  for (const fx of fixes) assert.equal(fx.n, countWith(V, fx.f, test));
  const ks = fixes.map((x) => x.k);
  assert.equal(ks.at(-1), "drop:themes");
  assert.match(fixes.at(-1).text, /drops your topic/);
  assert.deepEqual(ks, ["rel", "drop:regions", "drop:themes"]);
  assert.equal(fixes[0].text, "Also venues in related areas");
});

test("saved state round-trips, and stale or malformed values are dropped", () => {
  const f = F({ areas: new Set(["ai", "none"]), themes: new Set(["llm"]), rank: "a", acc: 30, like: "icml", within: 90, sw: true });
  const known = { areas: new Set(["ai"]), themes: new Set(["llm"]), venues: new Set(["icml"]) };
  assert.deepEqual(toJSON(fromJSON(JSON.parse(JSON.stringify(toJSON(f))), known)), toJSON(f));
  const stale = fromJSON({ areas: ["gone"], themes: ["old"], rank: "zzz", acc: 7, like: "gone", sw: "yes", types: ["magazine"] }, known);
  assert.deepEqual(toJSON(stale), toJSON(emptyFilters()));
  assert.deepEqual(toJSON(fromJSON(null)), toJSON(emptyFilters()));
});

test("determinism: the same inputs give the same results, parts and fixes", () => {
  const f = F({ themes: new Set(["llm"]), acc: 20 });
  const test = (v, g) => passes(v, g, { byId: BY, now: NOW });
  const once = () => JSON.stringify([pick(f), filterParts(f), emptyFixes(f, (g) => countWith(V, g, test)).map((x) => [x.k, x.n]), toJSON(f)]);
  assert.equal(once(), once());
  const again = venues();
  assert.deepEqual(again.map((v) => [v._tier, v._region, v._next]), V.map((v) => [v._tier, v._region, v._next]));
});
