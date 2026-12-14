import { test } from "node:test";
import assert from "node:assert/strict";
import { ICONS, icon } from "../../site/icons.js";

test("an icon is a decorative Lucide outline: 24-unit box, hidden from screen readers", () => {
  const svg = icon("star");
  assert.match(svg, /^<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">/);
  assert.match(svg, /<\/svg>$/);
});

test("every icon the site uses exists, and none is empty", () => {
  for (const name of ["star", "arrow-right", "arrow-left", "x", "globe", "calendar-plus", "route", "columns-2", "sliders-horizontal", "link", "chevron-left", "chevron-right", "calendar", "download", "copy", "printer", "plus", "corner-down-right", "alert-triangle"]) {
    assert.ok(ICONS[name] && ICONS[name].length > 10, name);
  }
});

test("guard: an unknown icon name throws instead of drawing nothing", () => {
  assert.throws(() => icon("no-such-icon"), /unknown icon/);
});

test("the same name always gives the same markup", () => {
  assert.equal(icon("globe"), icon("globe"));
});
