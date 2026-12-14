// Unit tests for the submission planner (site/planner.js): the decision date a
// plan waits on, where a paper can go next, finding a saved step again, the
// plan in the address, and its exports. It replaces the resubmit view.
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { addDays, candidates, daysBetween, decisionFor, decode, encode, findStep, gapCheck, paperSteps, toICS, toMarkdown } from "../../site/planner.js";

const ed = (year, deadlines, extra = {}) => ({ year, source_url: `https://x.org/${year}`, verified: "2026-12-12", deadlines, ...extra });
const dl = (kind, due, extra = {}) => ({ kind, due, ...extra });
const venue = (id, editions, extra = {}) => ({ id, acronym: id.toUpperCase(), name: `${id} conference`, type: "conference", editions, ...extra });

// --- dates -------------------------------------------------------------------------

test("dates are added and counted on the calendar, across month and year ends", () => {
  assert.equal(addDays("2026-12-25", 10), "2027-01-04");
  assert.equal(addDays("2027-03-01", -1), "2027-02-28");
  assert.equal(daysBetween("2026-12-25", "2027-01-04"), 10);
  assert.equal(daysBetween("2027-01-04", "2026-12-25"), -10);
});

// --- decisionFor: the fallback chain ---------------------------------------------------

const PAPER = dl("paper", "2027-01-28T23:59:00-12:00");

test("an announced notification for the paper's own track is the decision date", () => {
  const e = ed(2027, [PAPER, dl("notification", "2027-05-01T23:59:00-12:00", { source_url: "https://x.org/dates" })]);
  assert.deepEqual(decisionFor(venue("icml", [e]), e, PAPER, { median: 99, n: 3 }), { date: "2027-05-01", how: "announced", source_url: "https://x.org/dates" });
});

test("an estimated notification is used, and says it is estimated", () => {
  const e = ed(2027, [PAPER, dl("notification", "2027-05-03T23:59:00-12:00", { estimated: true })]);
  const d = decisionFor(venue("icml", [e]), e, PAPER, null);
  assert.equal(d.date, "2027-05-03");
  assert.equal(d.how, "estimated");
  assert.equal(d.source_url, "https://x.org/2027"); // the edition's page when the date has none of its own
});

test("a notification for another track is not this paper's decision; an unlabelled one is", () => {
  const paper = dl("paper", "2027-01-28T23:59:00-12:00", { label: "Main track" });
  const other = dl("notification", "2027-03-01T23:59:00-12:00", { label: "Demo track" });
  const plain = dl("notification", "2027-04-20T23:59:00-12:00");
  const e = ed(2027, [paper, other, plain]);
  assert.equal(decisionFor(venue("x", [e]), e, paper, null).date, "2027-04-20");
  const own = dl("notification", "2027-04-10T23:59:00-12:00", { label: "Main track; final" });
  const e2 = ed(2027, [paper, other, plain, own]);
  assert.equal(decisionFor(venue("x", [e2]), e2, paper, null).date, "2027-04-10");
});

test("a notification before the paper deadline is never its decision", () => {
  const e = ed(2027, [PAPER, dl("notification", "2026-12-01T23:59:00-12:00")]);
  assert.equal(decisionFor(venue("x", [e]), e, PAPER, { median: 100, n: 2 }).how, "typical");
});

test("with no notification, the venue's typical review time counts from the paper deadline", () => {
  const e = ed(2027, [PAPER]);
  assert.deepEqual(decisionFor(venue("x", [e]), e, PAPER, { median: 100, n: 4 }), { date: "2027-05-08", how: "typical", days: 100, n: 4 });
});

test("with no notification and no history, 90 days are assumed and said to be assumed", () => {
  const e = ed(2027, [PAPER]);
  assert.deepEqual(decisionFor(venue("x", [e]), e, PAPER, null), { date: "2027-04-28", how: "assumed", days: 90, n: 0 });
});

test("an earlier round of a multi-round edition does not take the final round's notification", () => {
  const r1 = dl("paper", "2027-01-10T23:59:00-12:00");
  const r2 = dl("paper", "2027-03-10T23:59:00-12:00");
  const e = ed(2027, [r1, r2, dl("notification", "2027-06-01T23:59:00-12:00")]);
  const v = venue("x", [e]);
  assert.equal(decisionFor(v, e, r1, { median: 60, n: 2 }).how, "typical"); // round 1: a later round shares the notification
  assert.equal(decisionFor(v, e, r2, { median: 60, n: 2 }).how, "announced"); // the last round: it is its own
});

// --- paperSteps and findStep -----------------------------------------------------------

const ICML = venue("icml", [
  ed(2026, [dl("abstract", "2026-01-23T23:59:00-12:00"), dl("paper", "2026-01-30T23:59:00-12:00")]),
  ed(2027, [dl("abstract", "2027-01-22T23:59:00-12:00", { estimated: true }), dl("paper", "2027-01-29T23:59:00-12:00", { estimated: true })]),
]);

test("paper steps run in time order, each with the abstract of its own track", () => {
  const s = paperSteps(ICML);
  assert.deepEqual(s.map((x) => [x.ed.year, x.paper.due.slice(0, 10), x.abstract.due.slice(0, 10)]), [
    [2026, "2026-01-30", "2026-01-23"],
    [2027, "2027-01-29", "2027-01-22"],
  ]);
  assert.equal(paperSteps(ICML, Date.parse("2026-06-01T00:00:00Z")).length, 1);
});

test("a saved step is found by its paper date, unmoved", () => {
  const s = findStep(ICML, "2027-01-29");
  assert.equal(s.ed.year, 2027);
  assert.equal(s.moved, undefined);
});

test("a step whose date moved (an estimate replaced) is found within 60 days and flagged moved", () => {
  const s = findStep(ICML, "2027-02-20");
  assert.equal(s.paper.due.slice(0, 10), "2027-01-29");
  assert.equal(s.moved, "2027-02-20");
});

test("guard: a step with no paper deadline within 60 days is not found", () => {
  assert.equal(findStep(ICML, "2027-06-01"), null);
  assert.equal(findStep(venue("none", []), "2027-01-29"), null);
});

// --- candidates ------------------------------------------------------------------------

const NEURIPS = venue("neurips", [ed(2027, [dl("abstract", "2027-05-11T23:59:00-12:00"), dl("paper", "2027-05-15T23:59:00-12:00")])]);
const ICLR = venue("iclr", [ed(2028, [dl("abstract", "2027-09-20T23:59:00-12:00"), dl("paper", "2027-09-27T23:59:00-12:00")])]);
const ARR = venue("acl", [
  ed(2027, [dl("paper", "2027-05-20T23:59:00-12:00", { label: "ARR commitment deadline" }), dl("paper", "2027-06-30T23:59:00-12:00", { label: "Direct submission" })]),
]);
const KDD = venue("kdd", [ed(2027, [dl("abstract", "2027-04-28T23:59:00-12:00"), dl("paper", "2027-05-25T23:59:00-12:00", { estimated: true })])]);
const POOL = [ICLR, ARR, NEURIPS, KDD, ICML];

test("candidates are each venue's first paper deadline after the decision, soonest first", () => {
  const cs = candidates(POOL, "2027-05-01", { window: 180 });
  assert.deepEqual(cs.map((c) => [c.v.id, c.paper.due.slice(0, 10), c.gap]), [
    ["neurips", "2027-05-15", 14],
    ["kdd", "2027-05-25", 24],
    ["acl", "2027-06-30", 60],
    ["iclr", "2027-09-27", 149],
  ]);
});

test("a deadline with less than the revision time is kept but flagged tight", () => {
  const cs = candidates(POOL, "2027-05-01", { window: 180, revise: 21 });
  const by = Object.fromEntries(cs.map((c) => [c.v.id, c.tight]));
  assert.deepEqual(by, { neurips: true, kdd: false, acl: false, iclr: false });
});

test("an abstract due before the decision is flagged early", () => {
  const cs = candidates(POOL, "2027-05-01", { window: 180 });
  assert.deepEqual(cs.filter((c) => c.early).map((c) => c.v.id), ["kdd"]); // abstract 28 April, decision 1 May
});

test("commitment deadlines, which take only papers reviewed there, are never offered", () => {
  const cs = candidates([ARR], "2027-05-01", { window: 180 });
  assert.equal(cs[0].paper.label, "Direct submission");
});

test("the window, the venue test, exclusions and estimated dates all narrow the list", () => {
  assert.deepEqual(candidates(POOL, "2027-05-01", { window: 30 }).map((c) => c.v.id), ["neurips", "kdd"]);
  assert.deepEqual(candidates(POOL, "2027-05-01", { window: 180, exclude: new Set(["neurips"]), keep: (v) => v.id !== "acl" }).map((c) => c.v.id), ["kdd", "iclr"]);
  assert.deepEqual(candidates(POOL, "2027-05-01", { window: 30, estimated: false }).map((c) => c.v.id), ["neurips"]);
});

test("guard: a deadline on the decision day itself is not a next step", () => {
  const same = venue("same", [ed(2027, [dl("paper", "2027-05-01T23:59:00-12:00")])]);
  assert.deepEqual(candidates([same], "2027-05-01", { window: 30 }), []);
});

// --- gapCheck --------------------------------------------------------------------------

test("the gap between steps reads as ok, tight, early abstract or a dual submission", () => {
  const step = (paper, abstract = null) => ({ paper: dl("paper", paper), abstract: abstract && dl("abstract", abstract) });
  assert.deepEqual(gapCheck("2027-05-01", step("2027-06-01T23:59:00-12:00"), 14), { gap: 31, level: "ok", text: "31 days to revise" });
  assert.equal(gapCheck("2027-05-01", step("2027-05-05T23:59:00-12:00"), 14).text, "Only 4 days to revise");
  assert.equal(gapCheck("2027-05-01", step("2027-05-20T23:59:00-12:00", "2027-04-25T23:59:00-12:00"), 14).level, "warn");
  const bad = gapCheck("2027-05-01", step("2027-04-30T23:59:00-12:00"), 14);
  assert.equal(bad.level, "bad");
  assert.match(bad.text, /dual submission/);
});

// --- the plan in the address -----------------------------------------------------------

test("a plan round-trips through the address, with decision overrides and the revision time", () => {
  const plan = { steps: [{ id: "icml", date: "2027-01-29", dec: null }, { id: "neurips", date: "2027-05-15", dec: "2027-09-20" }], revise: 21 };
  const h = encode(plan);
  assert.equal(h, "plan=icml@2027-01-29,neurips@2027-05-15!2027-09-20&r=21");
  assert.deepEqual(decode(h), plan);
});

test("the default revision time of 14 days is left out of the address", () => {
  assert.equal(encode({ steps: [{ id: "icml", date: "2027-01-29", dec: null }], revise: 14 }), "plan=icml@2027-01-29");
  assert.equal(decode("plan=icml@2027-01-29").revise, 14);
});

test("guard: revision time from a link is one of 7, 14, 21 or 28 days, never a fraction of a week", () => {
  for (const r of [7, 14, 21, 28]) assert.equal(decode(`plan=icml@2027-01-29&r=${r}`).revise, r);
  for (const r of [5, 0, 15, 99]) assert.ok([7, 14, 21, 28].includes(decode(`plan=icml@2027-01-29&r=${r}`).revise), String(r));
  assert.equal(decode("plan=icml@2027-01-29&r=5").revise, 14);
});

test("guard: malformed steps are dropped and a non-plan address is refused", () => {
  assert.deepEqual(decode("plan=icml@2027-1-29,@2027-01-29,neurips@2027-05-15").steps, [{ id: "neurips", date: "2027-05-15", dec: null }]);
  assert.deepEqual(decode("plan=").steps, []);
  assert.equal(decode("deadlines"), null);
  assert.equal(decode("plan=icml@2027-01-29&x=1"), null);
});

// --- exports ---------------------------------------------------------------------------

const STEPS = (() => {
  const a = findStep(ICML, "2027-01-29");
  const b = paperSteps(NEURIPS)[0];
  return [
    { ...a, decision: { date: "2027-05-01", how: "typical" } },
    { ...b, decision: { date: "2027-09-25", how: "announced" } },
  ];
})();
const STAMP = Date.parse("2026-12-12T10:00:00Z");

test("the calendar file has each future deadline at its exact moment, a week's reminder, and decisions as all-day events", () => {
  const ics = toICS(STEPS, STAMP, STAMP);
  assert.match(ics, /^BEGIN:VCALENDAR\r\n/);
  assert.match(ics, /END:VCALENDAR\r\n$/);
  assert.match(ics, /DTSTART:20270130T115900Z/); // 29 Jan 23:59 AoE is 30 Jan 11:59 UTC
  assert.match(ics, /TRIGGER:-P7D/);
  assert.match(ics, /DTSTART;VALUE=DATE:20270501/);
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, 6); // 2 abstracts, 2 papers, 2 decisions
  for (const line of ics.split("\r\n")) assert.ok(line.length <= 75, line);
});

test("the calendar file leaves out deadlines that have already passed", () => {
  const later = Date.parse("2027-03-01T00:00:00Z"); // after ICML's deadlines, before NeurIPS's
  const ics = toICS(STEPS, STAMP, later);
  assert.doesNotMatch(ics, /UID:icml-paper/);
  assert.doesNotMatch(ics, /UID:icml-abstract/);
  assert.match(ics, /UID:neurips-paper-2027-05-15/);
  assert.match(ics, /UID:icml-decision-2027-05-01/); // the decision still matters
});

test("the Markdown export is a table with one row per step, estimates marked", () => {
  const md = toMarkdown(STEPS, 21);
  assert.match(md, /^# Submission plan\n/);
  assert.match(md, /Revision time allowed: 21 days/);
  assert.match(md, /\| 1 \| ICML 2027 \| 2027-01-22 \(est\.\) \| 2027-01-29 \(est\.\) \| 2027-05-01 \(typical\) \| https:\/\/x\.org\/2027 \|/);
  assert.match(md, /\| 2 \| NEURIPS 2027 \| 2027-05-11 \| 2027-05-15 \| 2027-09-25 \(announced\) \|/);
});

test("determinism: the same plan gives the same files and address, whatever order venues come in", () => {
  assert.equal(toICS(STEPS, STAMP, STAMP), toICS(STEPS, STAMP, STAMP));
  assert.equal(toMarkdown(STEPS, 14), toMarkdown(STEPS, 14));
  const a = candidates(POOL, "2027-05-01", { window: 180 }).map((c) => c.v.id);
  const b = candidates([...POOL].reverse(), "2027-05-01", { window: 180 }).map((c) => c.v.id);
  assert.deepEqual(a, b);
  const plan = { steps: [{ id: "icml", date: "2027-01-29", dec: null }], revise: 7 };
  assert.equal(encode(decode(encode(plan))), encode(plan));
});
