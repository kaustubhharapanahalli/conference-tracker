// Personal watchlist (card #10): starred venues and watched areas, kept in this
// browser's localStorage (no accounts) and shareable as a link.
//
// A watchlist is { venues: [ids], areas: [ids] }, each list sorted and without
// repeats, so the same selection always gives the same link. Functions here
// never change their argument; they return a new watchlist.

const KEY = "conftrack.watchlist";
const KINDS = ["venues", "areas"];
const PARAM = { venues: "v", areas: "a" };
// "venues" is the venue explorer; it keeps that id so links made before the
// redesign still open it. The dashboard is the default view.
const VIEWS = ["dashboard", "venues", "deadlines", "timeline", "resubmit", "compare", "about"];
const DEFAULT_VIEW = "dashboard";
/** At most this many venues side by side: more no longer fit on a screen. */
export const COMPARE_MAX = 4;

/** The empty watchlist. Frozen, so no caller can change it for everyone. */
export const EMPTY = Object.freeze({ venues: Object.freeze([]), areas: Object.freeze([]) });

const tidy = (ids) => [...new Set(ids)].sort();
const make = (venues, areas) => ({ venues: tidy(venues), areas: tidy(areas) });

/** Whether `id` is in the watchlist's `kind` ("venues" or "areas"). */
export function has(watch, kind, id) {
  return watch[kind].includes(id);
}

/** Star `id` if it is not starred, else unstar it. */
export function toggle(watch, kind, id) {
  const ids = has(watch, kind, id) ? watch[kind].filter((x) => x !== id) : [...watch[kind], id];
  return { ...make(watch.venues, watch.areas), [kind]: tidy(ids) };
}

/** Everything in either watchlist. */
export function merge(a, b) {
  return make([...a.venues, ...b.venues], [...a.areas, ...b.areas]);
}

/**
 * Whether a venue is watched: starred itself, or categorised in a watched area
 * or any area below one.
 */
export function inWatch(venue, watch, tree) {
  if (watch.venues.includes(venue.id)) return true;
  if (!watch.areas.length) return false;
  for (const c of venue.categories || []) {
    for (let n = tree.byId.get(c.node); n; n = n.parent ? tree.byId.get(n.parent) : null) {
      if (watch.areas.includes(n.id)) return true;
    }
  }
  return false;
}

/** The watchlist as address parameters, e.g. "v=icml,osdi&a=ml"; "" when empty. */
export function encode(watch) {
  return KINDS.filter((k) => watch[k].length)
    .map((k) => `${PARAM[k]}=${tidy(watch[k]).join(",")}`)
    .join("&");
}

/**
 * Read a watchlist from address parameters. Only ids this build publishes are
 * kept (`known`: {venues: Set, areas: Set}); anything else in a shared link is
 * dropped rather than trusted.
 */
export function decode(params, known) {
  const p = new URLSearchParams(params);
  const ids = (k) => (p.get(PARAM[k]) || "").split(",").filter((id) => known[k].has(id));
  return make(ids("venues"), ids("areas"));
}

/**
 * The view, any shared watchlist, any venue, and any venues to compare, named
 * in the address hash.
 *
 * A bare view name ("#deadlines", the form used before card #10, "#timeline",
 * "#resubmit", "#compare", "#about") opens that view; "#venue=<id>" opens that
 * venue's page, "#view=resubmit&venue=<id>" the resubmit view from that venue,
 * and "#compare=<id>,<id>" the compare view with those venues (known ids only,
 * once each, at most `COMPARE_MAX`). An unknown view, or a venue this build
 * does not publish, opens the default view, the dashboard.
 *
 * @returns {{view: "dashboard"|"venues"|"deadlines"|"timeline"|"resubmit"|"compare"|"about"|"venue",
 *   shared: object|null, venue: string|null, compare: string[]}}
 */
export function parseHash(hash, known) {
  const raw = hash.replace(/^#/, "");
  if (VIEWS.includes(raw)) return { view: raw, shared: null, venue: null, compare: [] };
  const p = new URLSearchParams(raw);
  if (p.has("compare")) {
    const ids = [...new Set(p.get("compare").split(",").filter((id) => known.venues.has(id)))].slice(0, COMPARE_MAX);
    return { view: "compare", shared: null, venue: null, compare: ids };
  }
  const venue = known.venues.has(p.get("venue")) ? p.get("venue") : null;
  if (p.has("venue") && !p.has("view")) return { view: venue ? "venue" : DEFAULT_VIEW, shared: null, venue, compare: [] };
  const shared = decode(raw, known);
  return {
    view: VIEWS.includes(p.get("view")) ? p.get("view") : DEFAULT_VIEW,
    shared: shared.venues.length || shared.areas.length ? shared : null,
    venue,
    compare: [],
  };
}

// What is stored, as written; a corrupt or foreign value reads as null.
function stored(storage) {
  let value;
  try {
    value = JSON.parse(storage.getItem(KEY));
  } catch {
    return null;
  }
  if (!value || !KINDS.every((k) => Array.isArray(value[k]) && value[k].every((x) => typeof x === "string"))) return null;
  return make(value.venues, value.areas);
}

/**
 * This browser's watchlist, keeping only ids this build publishes. A corrupt
 * stored value reads as empty and is left untouched until the next save.
 */
export function load(storage, known) {
  const w = stored(storage) || EMPTY;
  return make(
    w.venues.filter((id) => known.venues.has(id)),
    w.areas.filter((id) => known.areas.has(id)),
  );
}

/**
 * Save the watchlist. Given `known`, ids already stored that this build does
 * not publish are kept: a venue may leave the site for a build and come back,
 * and its star should not be lost meanwhile.
 *
 * @returns {boolean} false if the browser refused to store it (private mode,
 *   storage full); the page keeps working for this visit.
 */
export function save(storage, watch, known = null) {
  let out = make(watch.venues, watch.areas);
  const before = known && stored(storage);
  if (before) {
    out = make(
      [...out.venues, ...before.venues.filter((id) => !known.venues.has(id))],
      [...out.areas, ...before.areas.filter((id) => !known.areas.has(id))],
    );
  }
  try {
    storage.setItem(KEY, JSON.stringify(out));
    return true;
  } catch {
    return false;
  }
}
