// Links that leave the site open in a new tab, so a reader comparing venues
// keeps their filters and place in the list (owner's request, 2026-12-14).
// One rule here rather than a target on every link the views build: views add
// links in many places, and one missed link would quietly behave differently.

/**
 * Whether a link goes to another site.
 * @param {string|null|undefined} href  The link's href attribute as written.
 * @param {string} origin  This site's origin, e.g. location.origin.
 * @returns {boolean} True for an http(s) address on another origin. Relative
 *   links, hashes, downloads from this site and mailto: are not external, and
 *   an address that does not parse is treated as not external.
 */
export function isExternal(href, origin) {
  if (!href) return false;
  let u;
  try {
    u = new URL(href, origin);
  } catch {
    return false;
  }
  return (u.protocol === "http:" || u.protocol === "https:") && u.origin !== new URL(origin).origin;
}

/**
 * Mark every external link under root to open in a new tab.
 * A link with a data-same-tab attribute is left alone: the links back to the
 * owner's portfolio are navigation, not a side trip.
 * @param {ParentNode} root  Where to look, e.g. document.
 * @param {string} origin  This site's origin.
 * @returns {number} How many links were newly marked (0 on a second pass).
 */
export function markExternal(root, origin) {
  let n = 0;
  for (const a of root.querySelectorAll("a[href]")) {
    if (a.hasAttribute("data-same-tab") || !isExternal(a.getAttribute("href"), origin)) continue;
    if (a.getAttribute("target") === "_blank") continue;
    a.setAttribute("target", "_blank");
    a.setAttribute("rel", "noopener noreferrer");
    n += 1;
  }
  return n;
}

/**
 * Mark the page's external links now and whenever a view adds more.
 * @param {Document} doc
 */
export function watchExternalLinks(doc) {
  const origin = doc.location.origin;
  markExternal(doc, origin);
  new MutationObserver(() => markExternal(doc, origin)).observe(doc.body, { childList: true, subtree: true });
}
