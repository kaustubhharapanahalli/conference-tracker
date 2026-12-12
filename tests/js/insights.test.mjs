// Tests for site/insights.js (cards #13, #14, #15): figures a researcher
// reads off a venue — acceptance trend, review time, usual deadline month,
// software tracks, next edition, special issues — and the explorer's sorts.

import { test } from "node:test";
import assert from "node:assert/strict";
import {
  acceptanceSeries,
  latestAcceptance,
  reviewDays,
  usualMonth,
  acceptsSoftware,
  nextEdition,
  specialIssues,
  sortVenues,
  SORTS,
} from "../../site/insights.js";

const DAY = 86_400_000;
const acc = (submitted, accepted) => ({ submitted, accepted, source_url: "https://s.org", via_url: "https://v.org" });
const ed = (year, deadlines, extra = {}) => ({ year, source_url: "https://x.org", verified: "2026-12-11", deadlines, ...extra });
const dl = (kind, due, estimated = false) => ({ kind, due, ...(estimated ? { estimated } : {}) });

const VENUE = {
  id: "conf",
  acronym: "CONF",
  editions: [
    ed(2024, [dl("paper", "2024-05-15T23:59:00-12:00"), dl("notification", "2024-09-25T00:00:00+00:00")], { acceptance: acc(1000, 250) }),
    ed(2022, [dl("abstract", "2022-05-10T23:59:00-12:00"), dl("paper", "2022-05-17T23:59:00-12:00"), dl("notification", "2022-09-15T00:00:00+00:00")], { acceptance: acc(800, 240) }),
    ed(2023, [dl("paper", "2023-06-01T23:59:00-12:00"), dl("notification", "2023-09-01T00:00:00+00:00")]),
    ed(2027, [dl("paper", "2027-05-14T23:59:00-12:00", true), dl("notification", "2027-12-31T00:00:00+00:00", true)], { location: "Lisbon, Portugal", start: "2027-12-06" }),
  ],
};
const NOW = Date.parse("2026-12-11T00:00:00Z");

test("acceptance series is in year order with its rate and sources", () => {
  const s = acceptanceSeries(VENUE);
  assert.deepEqual(s.map((r) => [r.year, r.rate]), [[2022, 0.3], [2024, 0.25]]);
  assert.equal(s[0].source_url, "https://s.org");
  assert.equal(s[0].via_url, "https://v.org");
});

test("latest acceptance is the newest year with counts, or null", () => {
  assert.equal(latestAcceptance(VENUE).year, 2024);
  assert.equal(latestAcceptance({ editions: [ed(2024, [])] }), null);
  assert.equal(latestAcceptance({}), null);
});

test("review time is the median days from the last paper deadline to notification", () => {
  // 2022: 17 May AoE -> 15 Sep UTC = 119.5 days; 2023: 90.5; 2024: 131.5. Median 119.5, rounded to 120.
  assert.deepEqual(reviewDays(VENUE), { median: 120, n: 3 });
});

test("review time ignores estimated dates and impossible gaps", () => {
  const v = {
    editions: [
      ed(2027, [dl("paper", "2027-05-14T23:59:00-12:00", true), dl("notification", "2027-09-01T00:00:00Z", true)]),
      ed(2026, [dl("notification", "2026-01-01T00:00:00Z"), dl("paper", "2026-05-01T00:00:00Z")]), // notification first: no gap
      ed(2025, [dl("paper", "2025-05-01T00:00:00Z")]),
    ],
  };
  assert.equal(reviewDays(v), null);
});

test("review time with an even count takes the mean of the middle two", () => {
  const v = { editions: [ed(2024, [dl("paper", "2024-01-01T00:00:00Z"), dl("notification", "2024-01-11T00:00:00Z")]), ed(2025, [dl("paper", "2025-01-01T00:00:00Z"), dl("notification", "2025-01-21T00:00:00Z")])] };
  assert.deepEqual(reviewDays(v), { median: 15, n: 2 });
});

test("usual month is the commonest month of the paper deadline, as the venue states it", () => {
  // Papers: May 2022, Jun 2023, May 2024 (2027 is estimated, left out).
  assert.deepEqual(usualMonth(VENUE), { month: 5, count: 2, of: 3 });
  assert.equal(usualMonth({ editions: [] }), null);
});

test("usual month breaks a tie by the earlier month in the year", () => {
  const v = { editions: [ed(2024, [dl("paper", "2024-09-01T00:00:00Z")]), ed(2025, [dl("paper", "2025-02-01T00:00:00Z")])] };
  assert.deepEqual(usualMonth(v), { month: 2, count: 1, of: 2 });
});

test("a venue accepts software when one of its tracks does", () => {
  assert.equal(acceptsSoftware(VENUE), false);
  assert.equal(acceptsSoftware({ tracks: [{ kind: "artifact-evaluation", accepts_software: false }] }), false);
  assert.equal(acceptsSoftware({ tracks: [{ kind: "tool-demo", accepts_software: true }] }), true);
});

test("next edition is the one with a deadline still ahead, else the next to start", () => {
  assert.equal(nextEdition(VENUE, NOW).year, 2027);
  const started = { editions: [ed(2026, [dl("paper", "2026-01-01T00:00:00Z")], { start: "2027-01-10" }), ed(2025, [])] };
  assert.equal(nextEdition(started, NOW).year, 2026);
  assert.equal(nextEdition({ editions: [ed(2024, [dl("paper", "2024-01-01T00:00:00Z")])] }, NOW), null);
});

test("special issues still open are listed soonest first, as deadline rows", () => {
  const si = (title, due) => ({ title, due, url: "https://si.org", source_url: "https://si.org", verified: "2026-12-11" });
  const j1 = { id: "j1", type: "journal", special_issues: [si("Late", "2027-06-01T23:59:00-12:00"), si("Gone", "2026-01-01T00:00:00Z")] };
  const j2 = { id: "j2", type: "journal", special_issues: [si("Soon", "2027-01-15T23:59:00-12:00")] };
  const rows = specialIssues([j1, j2, VENUE], NOW);
  assert.deepEqual(rows.map((r) => [r.venue.id, r.label, r.kind]), [["j2", "Soon", "special-issue"], ["j1", "Late", "special-issue"]]);
  assert.equal(rows[0].ms, Date.parse("2027-01-15T23:59:00-12:00"));
  assert.equal(rows[0].source_url, "https://si.org");
});

test("sorts: by acceptance rate (venues without counts last), by next deadline, by name", () => {
  const a = { id: "a", acronym: "A", editions: [ed(2024, [], { acceptance: acc(100, 50) })] };
  const b = { id: "b", acronym: "B", editions: [ed(2024, [], { acceptance: acc(100, 10) })] };
  const c = { id: "c", acronym: "C", editions: [ed(2027, [dl("paper", "2027-01-01T00:00:00Z")])] };
  const d = { id: "d", acronym: "D", editions: [ed(2027, [dl("paper", "2027-02-01T00:00:00Z")])] };
  const ids = (key) => sortVenues([d, c, b, a], key, NOW).map((v) => v.id);
  assert.deepEqual(ids("acceptance"), ["b", "a", "c", "d"]);
  assert.deepEqual(ids("deadline"), ["c", "d", "a", "b"]);
  assert.deepEqual(ids("name"), ["a", "b", "c", "d"]);
  assert.ok(SORTS.some((s) => s.id === "rank"));
});

test("sorting does not change its input and gives the same order twice", () => {
  const list = [VENUE, { id: "z", acronym: "Z" }];
  const copy = JSON.stringify(list);
  assert.deepEqual(sortVenues(list, "acceptance", NOW), sortVenues(list, "acceptance", NOW));
  assert.equal(JSON.stringify(list), copy);
});

test("an unknown sort is refused rather than silently ignored", () => {
  assert.throws(() => sortVenues([VENUE], "popularity", NOW), RangeError);
});
