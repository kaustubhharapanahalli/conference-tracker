// The theme switch: System, Light or Dark, saved in this browser.
import test from "node:test";
import assert from "node:assert/strict";
import { THEMES, THEME_KEY, parseTheme, themeAttr, readTheme, saveTheme } from "../../site/theme.js";

const memory = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), m }; };

test("the three choices, System first", () => {
  assert.deepEqual(THEMES.map(([k]) => k), ["system", "light", "dark"]);
});

test("a stored choice is read back as itself", () => {
  for (const k of ["system", "light", "dark"]) assert.equal(parseTheme(k), k);
});

test("guard: an unknown or missing stored value falls back to System", () => {
  for (const bad of [null, undefined, "", "blue", "LIGHT ", 3]) assert.equal(parseTheme(bad), "system");
});

test("System leaves the page to the operating system; Light and Dark force it", () => {
  assert.equal(themeAttr("system"), null);
  assert.equal(themeAttr("light"), "light");
  assert.equal(themeAttr("dark"), "dark");
});

test("saving and reading round-trip through storage", () => {
  const s = memory();
  saveTheme(s, "dark");
  assert.equal(s.m.get(THEME_KEY), "dark");
  assert.equal(readTheme(s), "dark");
  saveTheme(s, "system");
  assert.equal(s.m.has(THEME_KEY), false, "System is the default, so nothing is stored");
  assert.equal(readTheme(s), "system");
});

test("guard: storage that throws (private modes) reads as System and saving does not throw", () => {
  const broken = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); }, removeItem() { throw new Error("denied"); } };
  assert.equal(readTheme(broken), "system");
  assert.doesNotThrow(() => saveTheme(broken, "light"));
  assert.equal(readTheme(null), "system");
});

test("deterministic: the same input gives the same output", () => {
  assert.deepEqual(["light", "x", "dark"].map(parseTheme), ["light", "x", "dark"].map(parseTheme));
});
