// Unit tests for the personal watchlist (card #10).
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { buildTree } from "../../site/filters.js";
import { EMPTY, decode, encode, has, inWatch, load, merge, parseHash, save, toggle } from "../../site/watchlist.js";

const TREE = buildTree([
  { id: "ai", name: "AI", parent: null },
  { id: "ml", name: "ML", parent: "ai" },
  { id: "systems", name: "Systems", parent: null },
]);
const v = (id, nodes) => ({ id, categories: nodes.map((node) => ({ node })) });
const KNOWN = { venues: new Set(["icml", "osdi", "neurips"]), areas: new Set(["ai", "ml", "systems"]) };

// A stand-in for window.localStorage.
function memory(initial = {}) {
  const m = new Map(Object.entries(initial));
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, val) => m.set(k, String(val)), m };
}

// --- starring ------------------------------------------------------------------

test("starring a venue or an area adds it once; starring again removes it", () => {
  let w = toggle(EMPTY, "venues", "osdi");
  w = toggle(w, "venues", "icml");
  assert.deepEqual(w.venues, ["icml", "osdi"]);
  assert.ok(has(w, "venues", "icml"));
  w = toggle(w, "venues", "icml");
  assert.deepEqual(w.venues, ["osdi"]);
  assert.deepEqual(toggle(w, "areas", "ml").areas, ["ml"]);
});

test("toggling never changes the watchlist it was given", () => {
  const w = { venues: ["icml"], areas: [] };
  toggle(w, "venues", "osdi");
  assert.deepEqual(w, { venues: ["icml"], areas: [] });
  assert.deepEqual(EMPTY, { venues: [], areas: [] });
});

test("a venue is watched if starred, or if it is in a watched area or below it", () => {
  const w = { venues: ["osdi"], areas: ["ai"] };
  assert.ok(inWatch(v("osdi", []), w, TREE));
  assert.ok(inWatch(v("icml", ["ml"]), w, TREE)); // ml is under ai
  assert.ok(!inWatch(v("sosp", ["systems"]), w, TREE));
  assert.ok(!inWatch(v("x", []), EMPTY, TREE));
});

// --- sharing in the address ------------------------------------------------------

test("a watchlist round-trips through the address", () => {
  const w = { venues: ["icml", "osdi"], areas: ["ml"] };
  assert.equal(encode(w), "v=icml,osdi&a=ml");
  assert.deepEqual(decode(encode(w), KNOWN), w);
  assert.equal(encode(EMPTY), "");
});

test("the address is the same whatever order venues were starred in", () => {
  assert.equal(encode({ venues: ["osdi", "icml"], areas: [] }), encode({ venues: ["icml", "osdi"], areas: [] }));
});

test("guard: unknown or malformed ids in a shared link are dropped, not trusted", () => {
  assert.deepEqual(decode("v=icml,nosuch,<script>,,icml&a=ml,mars", KNOWN), { venues: ["icml"], areas: ["ml"] });
  assert.deepEqual(decode("garbage", KNOWN), EMPTY);
});

test("the hash keeps the old #deadlines form and adds a shared watchlist", () => {
  assert.deepEqual(parseHash("#deadlines", KNOWN), { view: "deadlines", shared: null, venue: null, compare: [] });
  assert.deepEqual(parseHash("", KNOWN), { view: "dashboard", shared: null, venue: null, compare: [] });
  assert.deepEqual(parseHash("#view=deadlines&v=icml&a=ml", KNOWN), {
    view: "deadlines",
    shared: { venues: ["icml"], areas: ["ml"] },
    venue: null, compare: [],
  });
  assert.deepEqual(parseHash("#v=nosuch", KNOWN), { view: "dashboard", shared: null, venue: null, compare: [] });
});

test("a shared watchlist merges into one's own without losing either", () => {
  assert.deepEqual(merge({ venues: ["osdi"], areas: ["ml"] }, { venues: ["icml", "osdi"], areas: [] }), {
    venues: ["icml", "osdi"],
    areas: ["ml"],
  });
});

// --- keeping it in the browser -----------------------------------------------------

test("a saved watchlist loads back", () => {
  const s = memory();
  save(s, { venues: ["icml"], areas: ["ml"] });
  assert.deepEqual(load(s, KNOWN), { venues: ["icml"], areas: ["ml"] });
});

test("nothing saved yet is an empty watchlist", () => {
  assert.deepEqual(load(memory(), KNOWN), EMPTY);
});

test("guard: a corrupt saved value loads as empty and is left in place, not overwritten", () => {
  const s = memory({ "conftrack.watchlist": "{not json" });
  assert.deepEqual(load(s, KNOWN), EMPTY);
  assert.equal(s.m.get("conftrack.watchlist"), "{not json");
  assert.deepEqual(load(memory({ "conftrack.watchlist": '{"venues":"icml"}' }), KNOWN), EMPTY);
});

test("guard: a venue no longer published is kept in storage but not shown", () => {
  // It may come back in a later build; dropping it would lose the user's star.
  const s = memory();
  save(s, { venues: ["icml", "retired"], areas: [] });
  assert.deepEqual(load(s, KNOWN).venues, ["icml"]);
  assert.match(s.m.get("conftrack.watchlist"), /retired/);
});

test("guard: storage that refuses to write (private mode, quota) does not throw", () => {
  const broken = { getItem: () => null, setItem: () => { throw new Error("QuotaExceededError"); } };
  assert.equal(save(broken, { venues: ["icml"], areas: [] }), false);
  assert.equal(save(memory(), { venues: ["icml"], areas: [] }), true);
});

test("guard: saving after a change keeps stored ids this build does not know", () => {
  const s = memory();
  save(s, { venues: ["icml", "retired"], areas: [] });
  const w = toggle(load(s, KNOWN), "venues", "osdi");
  save(s, w, KNOWN);
  assert.deepEqual(JSON.parse(s.m.get("conftrack.watchlist")).venues, ["icml", "osdi", "retired"]);
  // Unstarring a known venue still removes it.
  save(s, toggle(load(s, KNOWN), "venues", "icml"), KNOWN);
  assert.deepEqual(JSON.parse(s.m.get("conftrack.watchlist")).venues, ["osdi", "retired"]);
});

test("the hash names the timeline view too, alone or with a shared watchlist", () => {
  assert.deepEqual(parseHash("#timeline", KNOWN), { view: "timeline", shared: null, venue: null, compare: [] });
  assert.deepEqual(parseHash("#view=timeline&v=icml", KNOWN), { view: "timeline", shared: { venues: ["icml"], areas: [] }, venue: null, compare: [] });
  assert.deepEqual(parseHash("#view=nonsense", KNOWN), { view: "dashboard", shared: null, venue: null, compare: [] });
});

test("the redesign's views: the dashboard by default, the explorer, compare and about", () => {
  assert.deepEqual(parseHash("", KNOWN).view, "dashboard");
  for (const v of ["dashboard", "venues", "compare", "about"]) assert.equal(parseHash(`#${v}`, KNOWN).view, v);
  // The explorer keeps the id "venues", so links made before the redesign still open it.
  assert.equal(parseHash("#view=venues&v=icml", KNOWN).view, "venues");
});

test("compare names up to four known venues, in the order given, once each", () => {
  assert.deepEqual(parseHash("#compare=neurips,icml", KNOWN), { view: "compare", shared: null, venue: null, compare: ["neurips", "icml"] });
  assert.deepEqual(parseHash("#compare=icml,nosuch,icml,<b>", KNOWN).compare, ["icml"]);
  const many = parseHash("#compare=icml,osdi,neurips,icml,osdi", KNOWN).compare;
  assert.deepEqual(many, ["icml", "osdi", "neurips"]);
  assert.deepEqual(parseHash("#compare=", KNOWN), { view: "compare", shared: null, venue: null, compare: [] });
});

test("guard: compare keeps at most four venues, the first four given", () => {
  const six = { venues: new Set(["a", "b", "c", "d", "e", "f"]), areas: new Set() };
  assert.deepEqual(parseHash("#compare=f,e,d,c,b,a", six).compare, ["f", "e", "d", "c"]);
});

// Moved from the retired resubmit tests: old links (a venue page, or the
// resubmit view from a venue) still parse, so the page can open the venue page
// or the planner from them.
const OLD = { venues: new Set(["icml", "neur"]), areas: new Set(["ml"]) };

test("the address opens a venue page, or the resubmit view from a venue", () => {
  assert.deepEqual(parseHash("#venue=neur", OLD), { view: "venue", shared: null, venue: "neur", compare: [] });
  assert.deepEqual(parseHash("#resubmit", OLD), { view: "resubmit", shared: null, venue: null, compare: [] });
  assert.deepEqual(parseHash("#view=resubmit&venue=icml", OLD), { view: "resubmit", shared: null, venue: "icml", compare: [] });
});

test("guard: an unknown venue in the address opens the default view, the dashboard", () => {
  assert.deepEqual(parseHash("#venue=nosuch", OLD), { view: "dashboard", shared: null, venue: null, compare: [] });
});
