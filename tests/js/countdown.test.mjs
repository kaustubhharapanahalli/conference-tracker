// Unit tests for the deadline countdown view (card #8).
// Run with: node --test tests/js/*.test.mjs
//
// Every time zone below is named explicitly, so the results do not depend on
// the zone of the machine running the tests.
import { test } from "node:test";
import assert from "node:assert/strict";

import { KINDS, countdown, inZone, stated, upcoming, zoneName } from "../../site/countdown.js";

const AOE_JAN22 = "2027-01-22T23:59:59-12:00"; // = 2027-01-23 11:59:59 UTC
const t = (iso) => new Date(iso).getTime();

// --- the time as the venue states it -----------------------------------------

test("a stated time keeps the venue's own wall clock and names its zone", () => {
  assert.equal(stated(AOE_JAN22), "Fri 22 Jan 2027, 23:59 AoE");
  assert.equal(stated("2026-12-25T17:00:00-08:00", "PT"), "Fri 25 Dec 2026, 17:00 PT (UTC−8)");
  assert.equal(stated("2026-05-07T11:59:59+00:00"), "Thu 7 May 2026, 11:59 UTC");
  assert.equal(stated("2026-05-07T11:59:59Z"), "Thu 7 May 2026, 11:59 UTC");
  assert.equal(stated("2027-03-01T09:00:00+05:30"), "Mon 1 Mar 2027, 09:00 UTC+5:30");
});

test("zone names: AoE for -12:00, UTC for zero, hours and minutes otherwise", () => {
  assert.equal(zoneName(-720), "AoE");
  assert.equal(zoneName(0), "UTC");
  assert.equal(zoneName(345), "UTC+5:45");
  assert.equal(zoneName(-420), "UTC−7");
  assert.equal(zoneName(840), "UTC+14");
});

// --- the same instant in the viewer's zone --------------------------------------

test("an AoE deadline falls on the next calendar day for most of the world", () => {
  assert.equal(inZone(t(AOE_JAN22), "UTC"), "Sat 23 Jan 2027, 11:59 UTC");
  assert.equal(inZone(t(AOE_JAN22), "Europe/London"), "Sat 23 Jan 2027, 11:59 UTC");
  assert.equal(inZone(t(AOE_JAN22), "America/Los_Angeles"), "Sat 23 Jan 2027, 03:59 UTC−8");
  assert.equal(inZone(t(AOE_JAN22), "Pacific/Honolulu"), "Sat 23 Jan 2027, 01:59 UTC−10");
});

test("half- and quarter-hour zones", () => {
  assert.equal(inZone(t(AOE_JAN22), "Asia/Kolkata"), "Sat 23 Jan 2027, 17:29 UTC+5:30");
  assert.equal(inZone(t(AOE_JAN22), "Asia/Kathmandu"), "Sat 23 Jan 2027, 17:44 UTC+5:45");
});

test("at UTC+14 an AoE deadline is two calendar days after its stated date", () => {
  assert.equal(inZone(t(AOE_JAN22), "Pacific/Kiritimati"), "Sun 24 Jan 2027, 01:59 UTC+14");
});

test("an AoE deadline on 31 December closes in the new year almost everywhere", () => {
  assert.equal(inZone(t("2026-12-31T23:59:59-12:00"), "Asia/Tokyo"), "Fri 1 Jan 2027, 20:59 UTC+9");
});

test("a leap-day deadline", () => {
  assert.equal(stated("2028-02-29T23:59:59-12:00"), "Tue 29 Feb 2028, 23:59 AoE");
  assert.equal(inZone(t("2028-02-29T23:59:59-12:00"), "Asia/Tokyo"), "Wed 1 Mar 2028, 20:59 UTC+9");
});

test("the viewer's offset follows their daylight saving on the deadline's date, not today's", () => {
  // The European Union moves to summer time on 28 March 2027 at 01:00 UTC.
  assert.equal(inZone(t("2027-03-28T00:30:00Z"), "Europe/Berlin"), "Sun 28 Mar 2027, 01:30 UTC+1");
  assert.equal(inZone(t("2027-03-28T01:30:00Z"), "Europe/Berlin"), "Sun 28 Mar 2027, 03:30 UTC+2");
  // The United States moves to daylight time on 14 March 2027.
  assert.equal(inZone(t("2027-03-15T06:59:59Z"), "America/Los_Angeles"), "Sun 14 Mar 2027, 23:59 UTC−7");
});

test("an unknown viewer zone is an error, not a silent fall back to UTC", () => {
  assert.throws(() => inZone(t(AOE_JAN22), "Mars/Olympus_Mons"), RangeError);
});

// --- countdown ----------------------------------------------------------------

test("countdown text by distance", () => {
  const now = t("2027-01-10T11:59:59Z");
  assert.deepEqual(countdown(t(AOE_JAN22), now), { text: "13 days 0 h", urgency: "near" });
  assert.deepEqual(countdown(t(AOE_JAN22), t("2027-01-21T08:00:00Z")), { text: "2 days 3 h", urgency: "soon" });
  assert.deepEqual(countdown(t(AOE_JAN22), t("2027-01-22T10:00:00Z")), { text: "1 day 1 h 59 min", urgency: "soon" });
  assert.deepEqual(countdown(t(AOE_JAN22), t("2027-01-23T11:17:30Z")), { text: "42 min", urgency: "soon" });
  assert.deepEqual(countdown(t(AOE_JAN22), t("2027-01-23T11:59:30Z")), { text: "under 1 min", urgency: "soon" });
  assert.deepEqual(countdown(t(AOE_JAN22), t("2026-11-01T00:00:00Z")), { text: "83 days", urgency: "" });
});

test("a deadline is closed at its exact time, not a second later", () => {
  assert.deepEqual(countdown(t(AOE_JAN22), t(AOE_JAN22)), { text: "closed", urgency: "closed" });
  assert.deepEqual(countdown(t(AOE_JAN22), t(AOE_JAN22) + 1000), { text: "closed", urgency: "closed" });
});

test("a countdown across a daylight-saving change counts real hours", () => {
  // 24 real hours, though Berlin's clocks show 25 hours apart.
  assert.equal(countdown(t("2027-03-29T00:00:00Z"), t("2027-03-28T00:00:00Z")).text, "1 day 0 h 0 min");
});

// --- the upcoming list ----------------------------------------------------------

const venue = (id, editions, rank = "A*") => ({
  id,
  acronym: id.toUpperCase(),
  name: `Venue ${id}`,
  ranks: [{ system: "core", value: rank, edition: "ICORE2026", current: true }],
  editions,
});
const ed = (year, deadlines) => ({ year, source_url: "https://ccf.example/x.yml", verified: "2026-12-10", deadlines });
const NOW = t("2026-12-10T12:00:00Z");
const VENUES = [
  venue("bbb", [
    ed(2027, [
      { kind: "abstract", due: "2027-01-14T23:59:59-12:00" },
      { kind: "paper", due: "2027-01-22T23:59:59-12:00", source_url: "https://bbb.org/cfp", verified: "2026-12-10" },
      { kind: "notification", due: "2027-05-01T23:59:59-12:00" },
    ]),
  ]),
  venue("aaa", [
    ed(2026, [{ kind: "paper", due: "2026-01-01T23:59:59-12:00" }]),
    ed(2027, [
      { kind: "paper", due: "2027-01-22T23:59:59-12:00" },
      { kind: "camera-ready", due: "2027-06-01T23:59:59-12:00", estimated: true },
    ]),
  ]),
  // Same instant as a different time zone writes it.
  venue("ccc", [ed(2027, [{ kind: "paper", due: "2027-01-23T03:59:59-08:00", timezone_label: "PT" }])]),
];

test("upcoming deadlines are sorted by absolute time, then acronym, then kind order", () => {
  const rows = upcoming(VENUES, NOW);
  assert.deepEqual(
    rows.map((r) => `${r.venue.id} ${r.kind}`),
    ["bbb abstract", "aaa paper", "bbb paper", "ccc paper", "bbb notification", "aaa camera-ready"],
  );
});

test("past deadlines are left out", () => {
  assert.ok(!upcoming(VENUES, NOW).some((r) => r.year === 2026));
  assert.deepEqual(upcoming(VENUES, t("2027-05-10T00:00:00Z")).map((r) => r.kind), ["camera-ready"]);
});

test("each row says whether it was checked or estimated, and where it came from", () => {
  const rows = upcoming(VENUES, NOW);
  const bbbPaper = rows.find((r) => r.venue.id === "bbb" && r.kind === "paper");
  assert.deepEqual([bbbPaper.checked, bbbPaper.estimated, bbbPaper.source], [true, false, "https://bbb.org/cfp"]);
  const cr = rows.find((r) => r.kind === "camera-ready");
  assert.deepEqual([cr.checked, cr.estimated, cr.source], [false, true, "https://ccf.example/x.yml"]);
});

test("kinds can be filtered, and estimated dates left out", () => {
  const only = upcoming(VENUES, NOW, { kinds: new Set(["abstract", "paper"]) });
  assert.deepEqual(only.map((r) => r.kind), ["abstract", "paper", "paper", "paper"]);
  assert.ok(!upcoming(VENUES, NOW, { estimated: false }).some((r) => r.estimated));
});

test("every schema kind has a label, in the order a round runs", () => {
  assert.deepEqual(
    KINDS.map((k) => k.id),
    ["abstract", "paper", "supplementary", "rebuttal-start", "rebuttal-end", "notification", "camera-ready", "other"],
  );
  assert.equal(KINDS.find((k) => k.id === "paper").label, "Full paper");
});

test("the list is the same whatever order the venues arrive in", () => {
  const a = upcoming(VENUES, NOW).map((r) => `${r.venue.id} ${r.kind} ${r.due}`);
  const b = upcoming([...VENUES].reverse(), NOW).map((r) => `${r.venue.id} ${r.kind} ${r.due}`);
  assert.deepEqual(a, b);
});

test("a WikiCFP row is not counted as checked on the venue's page (card #18)", () => {
  const v = {
    id: "w",
    editions: [{ year: 2027, source_url: "https://w.org/", deadlines: [
      { kind: "paper", due: "2027-03-01T23:59:59-12:00", basis: "wikicfp",
        source_url: "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=1" },
    ] }],
  };
  const [row] = upcoming([v], new Date("2027-01-01T00:00:00Z").getTime());
  assert.deepEqual([row.checked, row.basis], [false, "wikicfp"]);
});
