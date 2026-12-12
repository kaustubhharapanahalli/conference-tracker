// Filtering and grouping for the venue browser (card #6).
//
// Pure functions over the site data (no DOM), so they can be tested with
// Node's test runner: node --test tests/js/*.test.mjs

export const TIERS = ["A*", "A", "B", "C"];
const TIER_ORDER = Object.fromEntries(TIERS.map((t, i) => [t, i]));

/** The special area value for venues with no category. */
export const NONE = "none";

/** Filter state when the page opens: everything shown except legacy-only venues. */
export const DEFAULT_STATE = { q: "", area: "", rank: "", type: "", edition: "", legacy: false, software: false };

/**
 * Index the taxonomy list from venues.json.
 *
 * @param {{id: string, name: string, parent: string|null}[]} nodes In file order.
 * @returns {{nodes: object[], byId: Map, order: Map}}
 * @throws {Error} If a node names a parent that is not in the list: a broken
 *   tree would silently drop venues from their area.
 */
export function buildTree(nodes) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  for (const n of nodes) {
    if (n.parent && !byId.has(n.parent)) throw new Error(`node ${n.id}: parent ${n.parent} missing`);
  }
  return { nodes, byId, order: new Map(nodes.map((n, i) => [n.id, i])) };
}

/** Ids of a node's ancestors, nearest first. */
function ancestors(tree, id) {
  const out = [];
  for (let n = tree.byId.get(id); n && n.parent; n = tree.byId.get(n.parent)) out.push(n.parent);
  return out;
}

/** The top-level area a node belongs to (itself, if it has no parent). */
export function topArea(tree, id) {
  const up = ancestors(tree, id);
  return up.length ? up[up.length - 1] : id;
}

/** The CORE rank shown for a venue: the current one, else the first. */
export function coreRank(v) {
  const ranks = (v.ranks || []).filter((r) => r.system === "core");
  return ranks.find((r) => r.current) || ranks[0] || null;
}

const nodesOf = (v) => (v.categories || []).map((c) => c.node);

/**
 * Whether a venue passes every filter in `state`.
 *
 * An area matches the venue if one of its categories is that node or lies
 * under it. Area `none` matches venues with no category. An area missing
 * from the tree matches nothing.
 */
export function matches(v, state, tree) {
  const r = coreRank(v);
  // "Legacy" hides venues whose CORE ranks are all from old editions. A venue
  // CORE does not rank at all (a journal, a workshop, a non-CS conference) has
  // no stale rank to hide, so it stays.
  if (!state.legacy && r && !r.current) return false;
  if (state.software && !(v.tracks || []).some((t) => t.accepts_software)) return false;
  if (state.q) {
    const q = state.q.trim().toLowerCase();
    if (!v.name.toLowerCase().includes(q) && !(v.acronym || "").toLowerCase().includes(q)) return false;
  }
  if (state.area) {
    const nodes = nodesOf(v);
    if (state.area === NONE) {
      if (nodes.length) return false;
    } else if (!nodes.some((n) => n === state.area || ancestors(tree, n).includes(state.area))) {
      return false;
    }
  }
  if (state.rank) {
    const value = r ? r.value : "";
    const bucket = value in TIER_ORDER ? value : "other";
    if (bucket !== state.rank) return false;
  }
  if (state.type && v.type !== state.type) return false;
  if (state.edition && !(r && r.edition === state.edition)) return false;
  return true;
}

function sortKey(v) {
  const r = coreRank(v);
  return [r && r.current ? 0 : 1, r && r.value in TIER_ORDER ? TIER_ORDER[r.value] : 9, (v.acronym || v.name).toLowerCase(), v.id];
}

/** Rank order: current rank first, then tier (A*, A, B, C, other), then acronym. */
export function compareVenues(a, b) {
  const ka = sortKey(a), kb = sortKey(b);
  for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i] < kb[i] ? -1 : 1;
  return 0;
}

/**
 * Group venues by top-level area, ranked within each group.
 *
 * A venue appears once in each area its categories fall under. Groups follow
 * the taxonomy's order; venues without a category come last. With `area`
 * chosen, all venues form one group named after that area.
 *
 * @returns {{id: string, name: string, venues: object[]}[]}
 */
export function groupByArea(venues, tree, area = "") {
  if (area) {
    const name = area === NONE ? "Uncategorised" : tree.byId.get(area)?.name || area;
    return [{ id: area, name, venues: venues.slice().sort(compareVenues) }];
  }
  const groups = new Map();
  const add = (id, v) => {
    if (!groups.has(id)) groups.set(id, []);
    const list = groups.get(id);
    if (!list.includes(v)) list.push(v);
  };
  for (const v of venues) {
    const nodes = nodesOf(v).filter((n) => tree.byId.has(n));
    if (!nodes.length) add(NONE, v);
    for (const n of nodes) add(topArea(tree, n), v);
  }
  const pos = (id) => (id === NONE ? Infinity : tree.order.get(id));
  return [...groups.keys()]
    .sort((a, b) => pos(a) - pos(b))
    .map((id) => ({
      id,
      name: id === NONE ? "Uncategorised" : tree.byId.get(id).name,
      venues: groups.get(id).sort(compareVenues),
    }));
}

/** Names of a venue's categories, in taxonomy order. */
export function categoryLabels(v, tree) {
  return nodesOf(v)
    .filter((n) => tree.byId.has(n))
    .sort((a, b) => tree.order.get(a) - tree.order.get(b))
    .map((n) => tree.byId.get(n).name);
}

/** The venue types and shown-rank editions present in the data, sorted. */
export function filterOptions(venues) {
  const types = new Set(), editions = new Set();
  for (const v of venues) {
    if (v.type) types.add(v.type);
    const r = coreRank(v);
    if (r && r.edition) editions.add(r.edition);
  }
  return { types: [...types].sort(), editions: [...editions].sort() };
}

const SUBMISSION = new Set(["abstract", "paper"]);

/**
 * A venue's next submission deadline (abstract or paper) after `now`.
 *
 * Deadlines carry their own UTC offset, so "after" is compared in absolute
 * time: 23:59 Anywhere on Earth stays open until 11:59 UTC the next day.
 *
 * @returns {{kind: string, due: string, label?: string, year: number,
 *   estimated: boolean, checked: boolean, basis?: string, source: string}|null}
 *   `checked` is true when the date was found on the venue's own page;
 *   `basis` is "wikicfp" for a date read from WikiCFP; `source` is the page
 *   the date was read on, else the edition's source.
 */
export function nextDeadline(v, now) {
  let best = null;
  for (const ed of v.editions || []) {
    for (const d of ed.deadlines || []) {
      if (!SUBMISSION.has(d.kind)) continue;
      const t = new Date(d.due);
      if (t <= now || (best && t >= best.t)) continue;
      best = {
        t,
        kind: d.kind,
        due: d.due,
        timezone_label: d.timezone_label,
        label: d.label,
        year: ed.year,
        estimated: !!d.estimated,
        // A WikiCFP date cites WikiCFP, not the venue's page (card #18).
        checked: !!d.source_url && d.basis !== "wikicfp",
        basis: d.basis,
        source: d.source_url || ed.source_url,
      };
    }
  }
  if (!best) return null;
  const { t, ...out } = best;
  return out;
}

/**
 * The calendar feed (card #9) for a venue or an area, or null if the build
 * made none for it (no deadlines, or no area chosen).
 *
 * @param {"venues"|"areas"} kind
 * @param {string} id
 * @param {{venues: string[], areas: string[]}} [feeds] As listed in the data file.
 */
export function feedFor(kind, id, feeds) {
  return id && feeds && (feeds[kind] || []).includes(id) ? `data/ics/${kind}/${id}.ics` : null;
}
