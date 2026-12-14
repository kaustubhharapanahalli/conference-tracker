// Faceted filters for the venue lists (card #26): the filter state, the facts
// each venue is filtered on, the test a venue must pass, "venues like one you
// know", the summary line above the results and the suggestions shown when a
// list comes out empty.
//
// Pure functions over the site data (no DOM), tested with Node's test runner:
// node --test tests/js/*.test.mjs. The page wiring is in app.js.

import { coreRank, topArea } from "./filters.js";
import { acceptsSoftware, latestAcceptance, nextEdition } from "./insights.js";

const DAY = 86_400_000;

/** CORE rank choices: at least this tier. */
export const RANKS = [
  ["all", "Any rank"],
  ["astar", "A* only"],
  ["a", "A or A*"],
  ["b", "B or higher"],
];
const RANK_TIER = { astar: 0, a: 1, b: 2 };
const TIERS = ["A*", "A", "B", "C"];

/** Acceptance-rate ceilings, in percent; 0 means any rate. */
export const ACCS = [
  [0, "Any rate"],
  [20, "20% or less"],
  [30, "30% or less"],
  [40, "40% or less"],
];

/** Venue kinds. */
export const TYPES = [
  ["conference", "Conferences"],
  ["journal", "Journals"],
  ["workshop", "Workshops"],
];

/** Deadline windows, in days; 0 means any time. */
export const WINDOWS = [
  [0, "Any time"],
  [30, "next 30 days"],
  [90, "next 90 days"],
  [182, "next 6 months"],
  [365, "next 12 months"],
];

/**
 * Facts about submitting that can be filtered on (`venue.submission`). Each
 * key is optional in the data: absent means unknown, false means no.
 */
export const FACTS = [
  ["double_blind", "Double-blind review"],
  ["rebuttal", "Has a rebuttal"],
  ["preprints_allowed", "Preprints allowed"],
  ["open_access", "Open access"],
];

/** Short names for the top-level areas, so a summary line stays one line. */
export const SHORT = {
  systems: "Systems",
  ai: "AI",
  theory: "Theory",
  "software-pl": "SE and PL",
  security: "Security",
  data: "Data",
  hci: "HCI",
  interdisciplinary: "Interdisciplinary",
  "engineering-non-cs": "Engineering",
  none: "Not yet sorted",
};

/**
 * Regions, matched against an edition's location text. The last two are
 * special: "online" must be the whole location, and "unknown" never matches
 * (it is what a venue gets when no location is announced).
 */
export const REGIONS = [
  ["na", "North America", /\b(USA|United States?|Canada|Mexico|Utah|Colorado|Panama|Barbados|, CA)\b/i],
  ["eu", "Europe", /\b(Italy|Germany|UK|United Kingdom|England|Scotland|Wales|Spain|Greece|Netherlands|Portugal|France|Ireland|Poland|Sweden|Belgium|Austria|Cyprus|Denmark|Switzerland|Czech|Czechia|Hungary|Estonia|Finland|Lithuania|Slovakia|Norway|Croatia|Slovenia|Romania|Luxembourg|Malta|Iceland|Serbia|Bulgaria|Latvia)\b/i],
  ["asia", "Asia", /\b(China|Japan|Singapore|Vietnam|Malaysia|Korea|India|Taiwan|Indonesia|Cambodia|Thailand|Hong Kong|Macau|Macao|UAE|United Arab Emirates|Israel|Qatar|Saudi|Philippines|Turkey|Türkiye)\b/i],
  ["oc", "Oceania", /\b(Australia|New Zealand)\b/i],
  ["sa", "South America", /\b(Brazil|Uruguay|Argentina|Chile|Colombia|Peru)\b/i],
  ["af", "Africa", /\b(Morocco|South Africa|Egypt|Kenya|Rwanda|Tunisia|Nigeria)\b/i],
  ["online", "Online only", /^\s*(virtual|online)\s*$/i],
  ["unknown", "Location not announced", /$^/],
];

/** The region a location names, or null when none of the rules matches. */
export function regionOf(loc) {
  if (!loc || !loc.trim()) return null;
  for (const [k, , re] of REGIONS) if (re.test(loc)) return k;
  return null;
}

const SETS = ["areas", "subs", "themes", "types", "regions", "facts"];

/** Filters with nothing chosen: every venue with a current rank (or none) is shown. */
export function emptyFilters() {
  return {
    areas: new Set(),
    subs: new Set(),
    rank: "all",
    legacy: false,
    edition: "",
    themes: new Set(),
    related: false,
    acc: 0,
    accUnknown: false,
    regions: new Set(),
    regionUnknown: false,
    types: new Set(),
    sw: false,
    decided: false,
    facts: new Set(),
    factsUnknown: false,
    within: 0,
    watched: false,
    like: "",
    incl: false,
  };
}

/** A copy that shares no set with the original. */
export function cloneFilters(f) {
  const g = { ...f };
  for (const k of SETS) g[k] = new Set(f[k]);
  return g;
}

/** "Clear all": a fresh, empty state (the argument is ignored, and kept for symmetry). */
export function clearAll() {
  return emptyFilters();
}

/** The state as plain JSON, for localStorage. */
export function toJSON(f) {
  const o = { ...f };
  for (const k of SETS) o[k] = [...f[k]].sort();
  return o;
}

/**
 * State read back from storage. Anything malformed or no longer in the data
 * (an area, topic or venue that was removed) is dropped rather than kept,
 * so a stale saved filter cannot empty the list with no visible cause.
 *
 * @param {object|null} o Parsed JSON, or null.
 * @param {{areas?: Set, themes?: Set, venues?: Set}} known Ids in the data.
 */
export function fromJSON(o, known = {}) {
  const f = emptyFilters();
  if (!o || typeof o !== "object") return f;
  const keep = (k, ok) => new Set((Array.isArray(o[k]) ? o[k] : []).filter((x) => typeof x === "string" && ok(x)));
  const inSet = (s) => (x) => !s || s.has(x);
  f.areas = keep("areas", (x) => x === "none" || inSet(known.areas)(x));
  f.subs = keep("subs", inSet(known.areas));
  f.themes = keep("themes", inSet(known.themes));
  f.types = keep("types", (x) => TYPES.some(([k]) => k === x));
  f.regions = keep("regions", (x) => REGIONS.some(([k]) => k === x));
  f.facts = keep("facts", (x) => FACTS.some(([k]) => k === x));
  if (RANKS.some(([k]) => k === o.rank)) f.rank = o.rank;
  if (ACCS.some(([n]) => n === o.acc)) f.acc = o.acc;
  if (WINDOWS.some(([n]) => n === o.within)) f.within = o.within;
  if (typeof o.edition === "string") f.edition = o.edition;
  if (typeof o.like === "string" && inSet(known.venues)(o.like)) f.like = o.like;
  for (const k of ["legacy", "related", "accUnknown", "regionUnknown", "sw", "decided", "factsUnknown", "watched", "incl"]) f[k] = o[k] === true;
  return f;
}

/** The next abstract or paper deadline after `now`, with its edition. */
function nextDue(v, now) {
  let best = null;
  for (const ed of v.editions || []) {
    for (const d of ed.deadlines || []) {
      if (d.kind !== "abstract" && d.kind !== "paper") continue;
      const ms = Date.parse(d.due);
      if (ms > now && (!best || ms < best.ms)) best = { ms, d, ed };
    }
  }
  return best;
}

/**
 * Work out, once, the facts a venue is filtered on. Sets fields that start
 * with "_" on the venue itself and returns it.
 *
 * - `_rank`, `_tier`: the CORE rank shown and its tier (0 for A* to 3 for C,
 *   9 for none or a rank outside A* to C);
 * - `_areas`: top-level areas; `_nodes`: every node tagged and its ancestors;
 *   `_subs`: the tagged nodes that are not top-level;
 * - `_themes`: `[{t, level, via}]` from the data, or [] when it has none;
 * - `_acc`: the newest acceptance figure, or null;
 * - `_region`: the region of the edition one would submit to (the one whose
 *   deadline is next, else the next edition), or "unknown";
 * - `_next`: when the next abstract or paper deadline falls, or null;
 * - `_decides`: an announced (not estimated) notification is still ahead;
 * - `_sw`: a track accepts software as the contribution.
 */
export function prep(v, tree, now) {
  const r = coreRank(v);
  v._rank = r;
  v._tier = r && TIERS.includes(r.value) ? TIERS.indexOf(r.value) : 9;
  const nodes = (v.categories || []).map((c) => c.node).filter((n) => tree.byId.has(n));
  v._areas = [...new Set(nodes.map((n) => topArea(tree, n)))];
  v._nodes = new Set();
  for (const n of nodes) for (let x = n; x; x = tree.byId.get(x)?.parent) v._nodes.add(x);
  v._subs = [...v._nodes].filter((n) => tree.byId.get(n)?.parent);
  v._themes = Array.isArray(v.themes) ? v.themes : [];
  v._acc = latestAcceptance(v);
  const nd = nextDue(v, now);
  const ed = nd ? nd.ed : nextEdition(v, now);
  v._region = (ed && ed.location && regionOf(ed.location)) || "unknown";
  v._next = nd ? nd.ms : null;
  v._decides = (v.editions || []).some((e) => (e.deadlines || []).some((d) => d.kind === "notification" && !d.estimated && Date.parse(d.due) > now));
  v._sw = acceptsSoftware(v);
  return v;
}

/**
 * Whether venue `v` is like venue `L`: the same field of research (a shared
 * FoR code, when `L` has any), and a shared sub-area or a topic named in both
 * calls. A shared sub-area alone is not enough when the fields differ: VLDB
 * and CP mention machine learning in their calls but are not "like ICML".
 * A venue is never like itself. Both must have been through `prep`.
 */
export function similar(v, L) {
  if (v === L || v.id === L.id) return false;
  const codes = L.for_codes || [];
  if (codes.length && !(v.for_codes || []).some((c) => codes.includes(c))) return false;
  const named = L._themes.filter((t) => t.level === "named").map((t) => t.t);
  if (!L._subs.length && !named.length) return true;
  return L._subs.some((n) => v._nodes.has(n)) || named.some((t) => v._themes.some((u) => u.t === t && u.level === "named"));
}

/** The value a venue gives for a submission fact: true, false, or null when unknown. */
export function factOf(v, key) {
  const s = v.submission;
  if (!s || typeof s !== "object" || !(key in s) || s[key] === null || s[key] === undefined) return null;
  return s[key] === true;
}

// One test per facet. Each takes a prepped venue and the state.
const OK = {
  areas: (v, f) =>
    (!f.areas.size && !f.subs.size) ||
    v._areas.some((a) => f.areas.has(a)) ||
    (f.areas.has("none") && !v._areas.length) ||
    [...f.subs].some((n) => v._nodes.has(n)) ||
    (f.incl && !v._areas.length),
  rank: (v, f) => {
    if (!f.legacy && v._rank && !v._rank.current) return false;
    if (f.edition && !(v._rank && v._rank.edition === f.edition)) return false;
    return f.rank === "all" || v._tier <= RANK_TIER[f.rank] || (f.incl && v._tier === 9);
  },
  themes: (v, f) => !f.themes.size || v._themes.some((t) => f.themes.has(t.t) && (f.related || t.level === "named")),
  types: (v, f) => !f.types.size || f.types.has(v.type),
  acc: (v, f) => !f.acc || (v._acc ? v._acc.rate <= f.acc / 100 : f.accUnknown),
  regions: (v, f) => !f.regions.size || f.regions.has(v._region) || (f.regionUnknown && v._region === "unknown"),
  sw: (v, f) => !f.sw || v._sw,
  decided: (v, f) => !f.decided || v._decides,
  facts: (v, f) => [...f.facts].every((k) => {
    const x = factOf(v, k);
    return x === null ? f.factsUnknown : x;
  }),
};

/** The facet keys, in the order they are tested. */
export const FACETS = [...Object.keys(OK), "within", "like"];

/**
 * Whether a prepped venue passes every filter in `f`.
 *
 * Venues not yet sorted by area, or with no CORE tier, pass the area and
 * rank filters when `f.incl` is on. The watchlist filter needs the page's
 * watchlist, so the page applies it; this function ignores `f.watched`.
 *
 * @param {object} v A venue after `prep`.
 * @param {object} f The filter state.
 * @param {{skip?: string, byId?: Map, now?: number}} [opt] `skip` leaves one
 *   facet out; `byId` resolves the "like" venue (the filter is ignored
 *   without it, or when the id is unknown); `now` anchors the deadline window.
 */
export function passes(v, f, opt = {}) {
  const { skip = "", byId = null, now = Date.now() } = opt;
  for (const k in OK) if (k !== skip && !OK[k](v, f)) return false;
  if (skip !== "within" && f.within && !(v._next !== null && v._next - now <= f.within * DAY)) return false;
  if (skip !== "like" && f.like && byId && byId.has(f.like) && !similar(v, byId.get(f.like))) return false;
  return true;
}

/**
 * The sum of `weight(v, f)` over venues that pass `test` under state `f`. With
 * `weight` = 1 this is a venue count; with a venue's deadline count it is a
 * deadline count. This is the one number the page shows for a filter: the
 * results heading, "Show N" on a phone, and whether an option is dimmed.
 */
export function countWith(venues, f, test, weight = () => 1) {
  let n = 0;
  for (const v of venues) if (test(v, f)) n += weight(v, f);
  return n;
}

/** Whether changing the state with `mod` would empty the list (an option is then dimmed). */
export function wouldEmpty(venues, f, mod, test, weight = () => 1) {
  const g = cloneFilters(f);
  mod(g);
  for (const v of venues) if (test(v, g) && weight(v, g)) return false;
  return true;
}

const or = (xs) => xs.join(" or ");

/**
 * The filters that are on, in words, each with the key that removes it.
 *
 * @param {object} f The filter state.
 * @param {{theme?: Function, node?: Function, venue?: Function, watch?: string}} names
 *   Display names for ids; each defaults to the id itself.
 * @returns {{k: string, text: string}[]}
 */
export function filterParts(f, names = {}) {
  const theme = names.theme || ((id) => id);
  const node = names.node || ((id) => id);
  const venue = names.venue || ((id) => id);
  const parts = [];
  const add = (k, text) => parts.push({ k, text });
  if (f.like) add("like", `like ${venue(f.like)} (same field, shared topic)`);
  if (f.themes.size) add("themes", `about ${or([...f.themes].map(theme))}${f.related ? " (and related areas)" : ""}`);
  const areas = [...f.areas].map((a) => SHORT[a] || node(a)).concat([...f.subs].map(node));
  if (areas.length) add("areas", `in ${or(areas)}`);
  if (f.rank !== "all") add("rank", `CORE rank ${RANKS.find(([k]) => k === f.rank)[1].replace(" only", "")}`);
  if (f.edition) add("edition", `ranked in ${f.edition}`);
  if (f.legacy) add("legacy", "with old CORE ranks too");
  if (f.acc) add("acc", `accepts ${f.acc}% or less${f.accUnknown ? " (or rate unknown)" : ""}`);
  if (f.types.size) add("types", or(TYPES.filter(([k]) => f.types.has(k)).map(([, t]) => t.toLowerCase())));
  if (f.regions.size) add("regions", `in ${or(REGIONS.filter(([k]) => f.regions.has(k)).map(([, t]) => t))}${f.regionUnknown ? " (or not announced)" : ""}`);
  if (f.within) add("within", `deadline in the ${WINDOWS.find(([n]) => n === f.within)[1]}`);
  if (f.facts.size) add("facts", `${FACTS.filter(([k]) => f.facts.has(k)).map(([, t]) => t.toLowerCase()).join(", ")}${f.factsUnknown ? " (or unknown)" : ""}`);
  if (f.sw) add("sw", "accepts software");
  if (f.decided) add("decided", "decision date announced");
  if (f.watched) add("watched", names.watch || "on my watchlist");
  if (f.incl) add("incl", "plus venues not yet sorted");
  return parts;
}

/** The state with one summary part removed. */
export function without(f, k) {
  const g = cloneFilters(f);
  const drop = {
    like: () => (g.like = ""),
    themes: () => {
      g.themes.clear();
      g.related = false;
    },
    areas: () => {
      g.areas.clear();
      g.subs.clear();
    },
    rank: () => (g.rank = "all"),
    edition: () => (g.edition = ""),
    legacy: () => (g.legacy = false),
    acc: () => {
      g.acc = 0;
      g.accUnknown = false;
    },
    types: () => g.types.clear(),
    regions: () => {
      g.regions.clear();
      g.regionUnknown = false;
    },
    within: () => (g.within = 0),
    facts: () => {
      g.facts.clear();
      g.factsUnknown = false;
    },
    sw: () => (g.sw = false),
    decided: () => (g.decided = false),
    watched: () => (g.watched = false),
    incl: () => (g.incl = false),
  }[k];
  if (!drop) throw new Error(`unknown filter: ${k}`);
  drop();
  return g;
}

/**
 * What to change when a list is empty. Loosening comes first (a wider rate,
 * a lower rank, unknowns let in, related areas), then dropping one filter;
 * dropping the topic, the reader's own subject, is offered last. Only changes
 * that would show something are returned.
 *
 * @param {object} f The filter state.
 * @param {(g: object) => number} count The view's count under a state.
 * @param {object} [names] As for `filterParts`.
 * @returns {{k: string, text: string, f: object, n: number}[]}
 */
export function emptyFixes(f, count, names = {}) {
  const out = [];
  const t = (k, text, mod) => {
    const g = cloneFilters(f);
    mod(g);
    const n = count(g);
    if (n) out.push({ k, text, f: g, n });
  };
  const accs = ACCS.map(([n]) => n).filter(Boolean);
  if (f.acc && f.acc < accs.at(-1)) {
    const nx = accs[accs.indexOf(f.acc) + 1];
    t("acc+", `Accepting ${nx}% or less`, (g) => (g.acc = nx));
  }
  if (f.acc && !f.accUnknown) t("accU", "Also venues with no published rate", (g) => (g.accUnknown = true));
  if (f.facts.size && !f.factsUnknown) t("factsU", "Also venues where this is unknown", (g) => (g.factsUnknown = true));
  if (f.regions.size && !f.regionUnknown) t("regU", "Also where the location is not announced", (g) => (g.regionUnknown = true));
  const wins = WINDOWS.map(([n]) => n).filter(Boolean);
  if (f.within && f.within < wins.at(-1)) {
    const nx = wins[wins.indexOf(f.within) + 1];
    t("within+", `Deadline in the ${WINDOWS.find(([n]) => n === nx)[1]}`, (g) => (g.within = nx));
  }
  const lower = { astar: "a", a: "b" }[f.rank];
  if (lower) t("rank+", `CORE rank ${RANKS.find(([k]) => k === lower)[1]}`, (g) => (g.rank = lower));
  if (f.themes.size && !f.related) t("rel", "Also venues in related areas", (g) => (g.related = true));
  if (!f.incl) t("incl", "Include venues not yet sorted", (g) => (g.incl = true));
  const last = ["areas", "themes"];
  const parts = filterParts(f, names).sort((a, b) => last.indexOf(a.k) - last.indexOf(b.k));
  for (const p of parts) {
    const g = without(f, p.k);
    const n = count(g);
    if (n) out.push({ k: `drop:${p.k}`, text: `Without “${p.text}”${p.k === "themes" ? " (drops your topic)" : ""}`, f: g, n });
  }
  return out;
}
