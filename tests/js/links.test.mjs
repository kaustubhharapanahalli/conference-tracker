// Links that leave the site open in a new tab (owner's request, 2026-12-14).
import { test } from "node:test";
import assert from "node:assert/strict";
import { isExternal, markExternal } from "../../site/links.js";

const HERE = "https://conference-tracker.kaustubhharapanahalli.me";

test("a link to another site is external", () => {
  assert.equal(isExternal("https://icml.cc/Conferences/2027", HERE), true);
  assert.equal(isExternal("http://www.wikicfp.com", HERE), true);
});

test("links within the site, downloads, hashes and mail are not external", () => {
  for (const h of ["#venues", "data/ics/venues/icml.ics", `${HERE}/#plan`, "mailto:x@example.org", "", null, undefined]) {
    assert.equal(isExternal(h, HERE), false, String(h));
  }
});

test("guard: a malformed address is not external and does not throw", () => {
  assert.equal(isExternal("http://[bad", HERE), false);
});

function fakeLink(href, attrs = {}) {
  const a = { ...attrs, href };
  return { getAttribute: (k) => (k === "href" ? href : a[k] ?? null), setAttribute: (k, v) => (a[k] = v), hasAttribute: (k) => k in a, attrs: a };
}
const root = (links) => ({ querySelectorAll: (sel) => (assert.equal(sel, "a[href]"), links) });

test("external links get a new tab and a safe rel; internal ones are left alone", () => {
  const out = fakeLink("https://icml.cc/");
  const inside = fakeLink("#venues");
  assert.equal(markExternal(root([out, inside]), HERE), 1);
  assert.equal(out.attrs.target, "_blank");
  assert.equal(out.attrs.rel, "noopener noreferrer");
  assert.equal(inside.hasAttribute("target"), false);
});

test("guard: a link marked data-same-tab stays in this tab", () => {
  const home = fakeLink("https://kaustubhharapanahalli.me/", { "data-same-tab": "" });
  assert.equal(markExternal(root([home]), HERE), 0);
  assert.equal(home.hasAttribute("target"), false);
});

test("marking is deterministic and idempotent", () => {
  const a = fakeLink("https://icml.cc/");
  markExternal(root([a]), HERE);
  const once = { ...a.attrs };
  assert.equal(markExternal(root([a]), HERE), 0);
  assert.deepEqual(a.attrs, once);
});
