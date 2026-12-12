// Unit tests for the resubmit-next view and venue history page (card #12).
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { buildTree } from "../../site/filters.js";
import { addMonths, nearbyNodes, notificationOf, resubmitNext } from "../../site/resubmit.js";
import { editionRows, rateText } from "../../site/venuepage.js";
import { parseHash } from "../../site/watchlist.js";

const at = (iso) => Date.parse(iso);
const NOW = at("2026-12-11T12:00:00Z");
const tree = buildTree([
  { id: "ml", name: "Machine learning", parent: null },
  { id: "dl", name: "Deep learning", parent: "ml" },
  { id: "rl", name: "Reinforcement learning", parent: "ml" },
  { id: "rl-theory", name: "RL theory", parent: "rl" },
  { id: "db", name: "Databases", parent: null },
  { id: "ir", name: "Information retrieval", parent: "db" },
]);
const ed = (year, deadlines, extra = {}) => ({ year, source_url: "https://x.org", verified: "2026-12-11", deadlines, ...extra });
const dl = (kind, due, extra = {}) => ({ kind, due, ...extra });
const venue = (id, nodes, editions) => ({ id, acronym: id.toUpperCase(), name: id, categories: nodes.map((node) => ({ node })), editions });

// --- the notification date ---------------------------------------------------------

test("the notification is the latest one already out, else the next one", () => {
  const v = venue("icml", ["dl"], [
    ed(2026, [dl("paper", "2026-01-30T23:59:59-12:00"), dl("notification", "2026-05-01T23:59:59-12:00")]),
    ed(2027, [dl("notification", "2027-05-01T23:59:59-12:00", { estimated: true })]),
  ]);
  assert.deepEqual(notificationOf(v, NOW), { due: "2026-05-01T23:59:59-12:00", ms: at("2026-05-02T11:59:59Z"), year: 2026, estimated: false });
  const later = notificationOf(v, at("2026-04-01T00:00:00Z"));
  assert.equal(later.year, 2026);
  const before = notificationOf({ ...v, editions: [v.editions[1]] }, NOW);
  assert.deepEqual([before.year, before.estimated], [2027, true]);
});

test("a venue without a notification date has none", () => {
  assert.equal(notificationOf(venue("x", [], [ed(2026, [dl("paper", "2026-01-30T23:59:59-12:00")])]), NOW), null);
});

// --- the subfield ------------------------------------------------------------------

test("nearby nodes are the venue's nodes, their siblings, and everything under them", () => {
  assert.deepEqual([...nearbyNodes(tree, ["dl"])].sort(), ["dl", "rl", "rl-theory"]);
  assert.deepEqual([...nearbyNodes(tree, ["ir"])].sort(), ["ir"]);
});

test("a top-level area is not widened to every other area", () => {
  assert.deepEqual([...nearbyNodes(tree, ["ml"])].sort(), ["dl", "ml", "rl", "rl-theory"]);
});

test("guard: nodes missing from the tree are dropped, not matched loosely", () => {
  assert.deepEqual([...nearbyNodes(tree, ["nosuch"])], []);
});

// --- the window --------------------------------------------------------------------

test("months are added on the calendar, clamped to the month's last day", () => {
  assert.equal(addMonths(at("2026-11-30T10:00:00Z"), 3), at("2027-02-28T10:00:00Z"));
  assert.equal(addMonths(at("2026-05-02T11:59:59Z"), 3), at("2026-08-02T11:59:59Z"));
});

test("guard: a window that is not a whole number of months from 1 to 12 is refused", () => {
  for (const n of [0, 13, 1.5, NaN]) assert.throws(() => addMonths(NOW, n), RangeError);
});

// --- the list ----------------------------------------------------------------------

const venues = [
  venue("aaa", ["rl"], [ed(2027, [dl("abstract", "2027-01-20T23:59:59-12:00"), dl("paper", "2027-01-27T23:59:59-12:00")])]),
  venue("bbb", ["dl"], [ed(2027, [dl("paper", "2027-01-05T23:59:59-12:00")])]),
  venue("ccc", ["dl"], [ed(2027, [dl("paper", "2027-04-01T23:59:59-12:00")])]), // after the window
  venue("ddd", ["ir"], [ed(2027, [dl("paper", "2027-01-10T23:59:59-12:00")])]), // other subfield
  venue("eee", ["rl-theory"], [ed(2027, [dl("paper", "2027-02-01T23:59:59-12:00", { estimated: true })])]),
  venue("fff", ["dl"], [ed(2026, [dl("paper", "2026-12-01T23:59:59-12:00")])]), // already passed
  venue("rej", ["dl"], [ed(2027, [dl("paper", "2027-01-02T23:59:59-12:00")])]), // the venue that rejected
];
const ids = (rows) => rows.map((r) => r.venue.id);

test("venues in the subfield with a submission deadline in the window, soonest first", () => {
  const rows = resubmitNext(venues, { from: at("2026-12-01T00:00:00Z"), now: NOW, nodes: nearbyNodes(tree, ["dl"]), exclude: "rej" });
  assert.deepEqual(ids(rows), ["bbb", "aaa", "eee"]);
});

test("each venue appears once, at its first deadline in the window", () => {
  const rows = resubmitNext(venues, { from: NOW, now: NOW, nodes: new Set(["rl"]) });
  assert.deepEqual(rows.map((r) => `${r.venue.id}:${r.kind}`), ["aaa:abstract"]);
});

test("the window runs from the notification, but never lists a deadline already passed", () => {
  const rows = resubmitNext(venues, { from: at("2026-10-15T00:00:00Z"), now: NOW, nodes: new Set(["dl"]) });
  assert.deepEqual(ids(rows), ["rej", "bbb"]); // fff (1 Dec) passed; window ends 15 Jan
});

test("estimated dates can be left out", () => {
  const rows = resubmitNext(venues, { from: NOW, now: NOW, nodes: new Set(["rl-theory"]), estimated: false });
  assert.deepEqual(rows, []);
});

test("the same input gives the same list, whatever order the venues come in", () => {
  const opts = { from: NOW, now: NOW, months: 6, nodes: nearbyNodes(tree, ["dl"]) };
  assert.deepEqual(ids(resubmitNext([...venues].reverse(), opts)), ids(resubmitNext(venues, opts)));
});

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

// --- the address -------------------------------------------------------------------

const KNOWN = { venues: new Set(["icml", "neur"]), areas: new Set(["ml"]) };

test("the address opens a venue page, or the resubmit view from a venue", () => {
  assert.deepEqual(parseHash("#venue=neur", KNOWN), { view: "venue", shared: null, venue: "neur", compare: [] });
  assert.deepEqual(parseHash("#resubmit", KNOWN), { view: "resubmit", shared: null, venue: null, compare: [] });
  assert.deepEqual(parseHash("#view=resubmit&venue=icml", KNOWN), { view: "resubmit", shared: null, venue: "icml", compare: [] });
});

test("guard: an unknown venue in the address opens the default view, the dashboard", () => {
  assert.deepEqual(parseHash("#venue=nosuch", KNOWN), { view: "dashboard", shared: null, venue: null, compare: [] });
});
