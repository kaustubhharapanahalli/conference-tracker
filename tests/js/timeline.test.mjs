// Unit tests for the year timeline (card #11).
// Run with: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { upcoming } from "../../site/countdown.js";
import { firstMonth, monthOf, timeline } from "../../site/timeline.js";

const venue = (id, deadlines) => ({ id, acronym: id.toUpperCase(), editions: [{ year: 2027, source_url: "https://x.org", deadlines }] });
const at = (iso) => Date.parse(iso);
const NOW = at("2026-12-10T12:00:00Z");
const keys = (t) => t.months.map((m) => m.key);
const ids = (m) => m.rows.map((r) => `${r.venue.id}:${r.kind}`);

// --- which month a deadline belongs to ---------------------------------------------

test("a deadline belongs to the month the venue states it in, not its UTC month", () => {
  // 31 January 23:59 AoE is 1 February 11:59 UTC.
  assert.equal(monthOf("2027-01-31T23:59:59-12:00"), "2027-01");
  assert.equal(monthOf("2027-03-01T09:00:00+09:00"), "2027-03"); // 28 Feb in UTC
  assert.equal(monthOf("2027-06-15T12:00:00Z"), "2027-06");
});

test("guard: a time without an offset is refused, not read as local time", () => {
  assert.throws(() => monthOf("2027-01-31T23:59:59"), RangeError);
});

// --- the window --------------------------------------------------------------------

test("the window is twelve months from the current month, empty months included", () => {
  const t = timeline([], NOW);
  assert.equal(t.months.length, 12);
  assert.deepEqual([keys(t)[0], keys(t)[11]], ["2026-12", "2027-11"]);
  assert.equal(t.months[1].label, "Jan 2027");
  assert.ok(t.months.every((m) => m.rows.length === 0));
});

test("the window starts in the month it is in Anywhere on Earth", () => {
  // 1 January 05:00 UTC is still 31 December in AoE.
  assert.equal(firstMonth(at("2027-01-01T05:00:00Z")), "2026-12");
  assert.equal(firstMonth(at("2027-01-01T12:00:00Z")), "2027-01");
});

test("guard: no open deadline falls before the window, whatever its zone", () => {
  // Just after midnight UTC on 1 January: a deadline at 23:59 on 31 December
  // AoE is still open and must be shown, in December.
  const now = at("2027-01-01T00:30:00Z");
  const rows = upcoming([venue("late", [{ kind: "paper", due: "2026-12-31T23:59:59-12:00" }])], now);
  const t = timeline(rows, now);
  assert.equal(t.months[0].key, "2026-12");
  assert.deepEqual(ids(t.months[0]), ["late:paper"]);
});

test("deadlines past the window are counted, not dropped silently", () => {
  const rows = upcoming(
    [
      venue("a", [{ kind: "paper", due: "2027-11-30T23:59:59-12:00" }]),
      venue("b", [{ kind: "paper", due: "2027-12-01T23:59:59-12:00" }]),
    ],
    NOW,
  );
  const t = timeline(rows, NOW);
  assert.deepEqual(ids(t.months[11]), ["a:paper"]);
  assert.equal(t.later, 1);
});

test("guard: a window of zero, a fraction or more than three years is refused", () => {
  for (const n of [0, 1.5, 37, NaN]) assert.throws(() => timeline([], NOW, n), RangeError);
  assert.equal(timeline([], NOW, 1).months.length, 1);
});

// --- placing deadlines ----------------------------------------------------------------

test("each month holds its deadlines in time order, and two rounds land in two months", () => {
  const rows = upcoming(
    [
      venue("x", [
        { kind: "abstract", due: "2027-01-22T23:59:59-12:00" },
        { kind: "paper", due: "2027-01-29T23:59:59-12:00" },
        { kind: "paper", due: "2027-05-29T23:59:59-12:00", label: "Cycle 2" },
      ]),
      venue("y", [{ kind: "paper", due: "2027-01-15T17:00:00-08:00" }]),
    ],
    NOW,
  );
  const t = timeline(rows, NOW);
  const jan = t.months.find((m) => m.key === "2027-01");
  assert.deepEqual(ids(jan), ["y:paper", "x:abstract", "x:paper"]);
  assert.deepEqual(ids(t.months.find((m) => m.key === "2027-05")), ["x:paper"]);
  assert.equal(t.total, 4);
});

test("the same deadlines give the same timeline, whatever order they arrive in", () => {
  const vs = [
    venue("x", [{ kind: "paper", due: "2027-01-29T23:59:59-12:00" }]),
    venue("y", [{ kind: "paper", due: "2027-01-29T23:59:59-12:00" }]),
  ];
  const a = timeline(upcoming(vs, NOW), NOW);
  const b = timeline(upcoming([...vs].reverse(), NOW), NOW);
  assert.deepEqual(a.months.map(ids), b.months.map(ids));
});

test("the timeline never changes the rows it was given", () => {
  const rows = upcoming([venue("x", [{ kind: "paper", due: "2027-01-29T23:59:59-12:00" }])], NOW);
  const copy = structuredClone(rows);
  timeline(rows, NOW);
  assert.deepEqual(rows, copy);
});

test("guard: a deadline stated before the window is refused, not dropped", () => {
  // Only a closed deadline can be stated before the current AoE month, so the
  // caller passed rows that upcoming() would have left out.
  assert.throws(() => timeline([{ due: "2026-11-30T23:59:59-12:00" }], NOW), /before/);
});
