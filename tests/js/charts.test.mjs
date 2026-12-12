// Tests for site/charts.js: the acceptance-rate sparkline and bar chart.

import { test } from "node:test";
import assert from "node:assert/strict";
import { sparkline, rateBars } from "../../site/charts.js";

const S = [
  { year: 2022, rate: 0.3, accepted: 240, submitted: 800 },
  { year: 2023, rate: 0.2, accepted: 200, submitted: 1000 },
  { year: 2024, rate: 0.25, accepted: 250, submitted: 1000 },
];

test("a sparkline needs two years; fewer draws nothing", () => {
  assert.equal(sparkline([]), "");
  assert.equal(sparkline(S.slice(0, 1)), "");
  assert.match(sparkline(S), /^<svg[^>]*role="img"/);
});

test("the sparkline's points run left to right, higher rate drawn higher, on a zero baseline", () => {
  const svg = sparkline(S, { width: 100, height: 20, pad: 0 });
  const pts = /points="([^"]+)"/.exec(svg)[1].split(" ").map((p) => p.split(",").map(Number));
  assert.deepEqual(pts.map((p) => p[0]), [0, 50, 100]);
  // Zero is the bottom (y = 20); 0.3 is the top of the scale (y = 0).
  assert.deepEqual(pts.map((p) => p[1]), [0, 6.67, 3.33]);
  assert.match(svg, /aria-label="Acceptance rate 2022–2024: 30\.0% to 25\.0%"/);
});

test("the bar chart has one bar per year with its rate and counts in a tooltip", () => {
  const svg = rateBars(S);
  assert.equal((svg.match(/<rect /g) || []).length, 3);
  assert.match(svg, /<title>2023: 20\.0% \(200 of 1,000\)<\/title>/);
  assert.match(svg, />2022</);
  assert.equal(rateBars([]), "");
});

test("charts are the same text for the same data", () => {
  assert.equal(rateBars(S), rateBars(S));
  assert.equal(sparkline(S), sparkline(S));
});
