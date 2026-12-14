// The page: Deadlines (list, calendar, timeline), Venues, Compare, the venue
// page, Plan (the submission planner) and About, routed by the address hash.
// The logic lives in the modules imported below, each with its own tests
// (tests/js/); this file only reads and writes the page.
import { buildTree, coreRank, feedFor, filterOptions } from "./filters.js";
import { acceptanceSeries, latestAcceptance, nextEdition, reviewDays, usualMonth } from "./insights.js";
import { candidates, decisionFor, decode, encode as encodePlan, findStep, gapCheck, paperSteps, toICS, toMarkdown, track } from "./planner.js";
import { countdown, inZone, stated } from "./countdown.js";
import { timeline } from "./timeline.js";
import { sparkline } from "./charts.js";
import { icon } from "./icons.js";
import { editionRows, rateText, submissionFacts } from "./venuepage.js";
import { COMPARE_MAX, encode as encodeWatch, has, inWatch, load, merge, parseHash, save, toggle } from "./watchlist.js";
import { ACCS, FACTS, RANKS, REGIONS, SHORT, TYPES, WINDOWS, clearAll, cloneFilters, countWith, emptyFilters, emptyFixes, filterParts, fromJSON, passes, prep, toJSON, without, wouldEmpty } from "./facets.js";
import { describe } from "./describe.js";
import { mountThemeSwitch } from "./theme.js";
import { watchExternalLinks } from "./links.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false && k !== ""));
  return e;
};
const attr = (e, a) => {
  for (const [k, v] of Object.entries(a)) e.setAttribute(k, v);
  return e;
};
const svg = (name) => {
  const s = document.createElement("span");
  s.innerHTML = icon(name);
  return s.firstChild;
};
const vh = (text) => el("span", { className: "vh", textContent: text });
const ext = (href, text) => el("a", { href, rel: "noopener noreferrer", textContent: text });
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const DAY = 86_400_000;
const RECENT = 45 * DAY; // a rejection plan stays useful for weeks after the decision
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const MON = MONTHS.map((m) => m.slice(0, 3));
const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const TIERS = ["A*", "A", "B", "C"];

// --- remembered state: one reader's conveniences, kept in this browser only ---------

// localStorage can be missing or refuse access (some private modes); then
// everything lasts for this visit only.
function storage() {
  try {
    const s = window.localStorage;
    s.getItem("conftrack.watchlist");
    return s;
  } catch {
    const m = new Map();
    return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)) };
  }
}
const STORE = storage();
const store = {
  get(k, d) {
    try {
      const v = STORE.getItem(`conftrack.${k}`);
      return v === null ? d : JSON.parse(v);
    } catch {
      return d;
    }
  },
  set(k, v) {
    try {
      STORE.setItem(`conftrack.${k}`, JSON.stringify(v));
    } catch {
      // Storage refused: it lasts this visit.
    }
  },
};

const S = {
  zone: store.get("zone", Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"),
  est: store.get("est", true),
  onboarded: store.get("onboarded", false),
  mode: ["list", "calendar", "timeline"].includes(store.get("mode", "list")) ? store.get("mode", "list") : "list",
  q: "",
  sort: null,
  picked: new Set(),
  comparing: false,
  all: false,
  open: new Set(),
  openMonths: new Set(),
  detail: null,
  keep: null,
  cal: null,
  day: null,
  tlAll: false,
  pp: store.get("plan", { steps: [], revise: 14 }),
  pf: null,
  ppSort: "date",
  ppQ: "",
  ppWin: 120,
  ppMore: false,
  ppText: null,
  ppMsg: "",
  ppNotes: [],
  incoming: null,
  planfOpen: false,
  shareMsg: "",
};
if (!S.pp || !Array.isArray(S.pp.steps)) S.pp = { steps: [], revise: 14 };
const savePrefs = () => {
  store.set("zone", S.zone);
  store.set("est", S.est);
  store.set("onboarded", S.onboarded);
  store.set("mode", S.mode);
};

// The filter state (card #26), saved as "conftrack.filters"; the panel's own state is not saved.
let F = null;
const UI = { open: "", openP: "", openAreas: new Set(), desc: "", descNote: "", likeNote: "", sheet: false, focus: null, announce: false, live: "" };

let data, TREE, V, BY, THEMES_D, HAS_FACTS, EDITIONS, KIND_SET, FEEDS, KNOWN;
const MINE = { watch: null };
const SHARED = { watch: null };
const active = () => SHARED.watch || MINE.watch;
const NOW = () => Date.now();

// --- small pieces ---------------------------------------------------------------------

const SUBMIT = (d) => d.kind === "abstract" || d.kind === "paper";
const msOf = (d) => Date.parse(d.due);
// Only short track, round or cycle names earn space on a row; the full label is in the date details.
const showTrack = (t) => !!t && t.length <= 24 && /track|round|cycle/i.test(t) && !/deadline/i.test(t);

/** The next abstract or paper deadline, with its edition. */
function nextDue(v, now) {
  let best = null;
  for (const ed of v.editions || []) {
    for (const d of ed.deadlines || []) {
      const ms = msOf(d);
      if (SUBMIT(d) && ms > now && (!best || ms < best.ms)) best = { ms, d, ed };
    }
  }
  return best;
}

/**
 * The decision a submitter is waiting on: a future notification whose own
 * track's deadlines have all passed (the whole edition's, when unlabelled).
 */
function pending(v, now, back = 0) {
  let best = null;
  for (const ed of v.editions || []) {
    const all = (ed.deadlines || []).filter(SUBMIT);
    for (const n of (ed.deadlines || []).filter((d) => d.kind === "notification" && msOf(d) > now - back)) {
      const t = track(n);
      let subs = t ? all.filter((d) => track(d) === t) : all;
      if (!subs.length) subs = all;
      if (!subs.length || subs.some((d) => msOf(d) > Math.min(now, msOf(n)))) continue;
      const ms = msOf(n);
      if (!best || ms < best.ms) best = { ed, n, ms, track: showTrack(t) ? t : "", weeks: Math.round((ms - Math.max(...subs.map(msOf))) / (7 * DAY)) };
    }
  }
  return best;
}

// Dates are shown as the call announces them: the calendar day its due time names in its own zone.
const ann = (due) => {
  const [y, m, d] = due.slice(0, 10).split("-").map(Number);
  return { y, m, d, wd: WD[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] };
};
const thisYear = () => new Date().getFullYear();
const dm = (due) => {
  const a = ann(due);
  return `${a.d} ${MON[a.m - 1]}`;
};
const dmy = (due) => {
  const a = ann(due);
  return `${a.d} ${MON[a.m - 1]} ${a.y}`;
};
const smart = (due) => (ann(due).y === thisYear() ? dm(due) : dmy(due));
const isAoE = (due) => due.endsWith("-12:00");
const zoneTag = (d) => (isAoE(d.due) ? "" : d.timezone_label || `UTC${d.due.slice(19) === "Z" ? "" : d.due.slice(19)}`);

/** Where a date comes from, in words (card #18: a WikiCFP date cites WikiCFP). */
function provenance(d) {
  if (d.estimated) return "Estimated from the previous edition, not announced yet.";
  if (d.kind === "special issue") return "From the journal's call for this special issue.";
  if (d.basis === "wikicfp") return "From WikiCFP; not yet found on the venue's own page.";
  if (d.source_url) return "Found on the venue's own page.";
  return "From ccf-deadlines; not yet found on the venue's own page.";
}

/** Time left, exact in the reader's time; one colour, within a week. */
function left(ms, now) {
  const days = Math.floor((ms - now) / DAY);
  const text = days >= 2 ? `${days} days` : countdown(ms, now).text;
  const n = el("span", { className: `left${ms - now < 7 * DAY ? " soon" : ""}`, textContent: text });
  n.dataset.ms = ms;
  return n;
}
// Drop the building ("David L. Lawrence Convention Center") and keep city and country.
const shortPlace = (loc) => {
  const first = loc.split(/;| and /)[0];
  const parts = first
    .split(",")
    .map((x) => x.trim())
    .filter((x) => x && !/\b(cent(er|re)|convention|hotel|resort|university|campus|hall|riocentro)\b/i.test(x));
  return parts.length <= 2 ? parts.join(", ") : `${parts[0]}, ${parts.at(-1)}`;
};
const vlink = (v, text) => el("a", { href: `#venue-${v.id}`, textContent: text || v.acronym || v.name, title: v.acronym ? v.name : "" });
function websiteOf(v) {
  const eds = (v.editions || []).filter((e) => e.url).sort((a, b) => b.year - a.year);
  return eds.length ? eds[0].url : v.homepage ? v.homepage.url : null;
}

/** The CORE rank as a pill, with its edition (and CORE's advice on it) on hover. */
function pill(v, wide = false) {
  const r = v._rank;
  if (!r) return wide ? el("span", { className: "muted", textContent: "No CORE rank" }) : null;
  if (!TIERS.includes(r.value)) return wide ? el("span", { className: "muted", textContent: `CORE lists it as “${r.value}”` }) : null;
  const cls = { "A*": "pill astar", A: "pill a" }[r.value] || "pill";
  return el("span", {
    className: `${cls}${r.current ? "" : " legacy"}`,
    textContent: wide ? `CORE ${r.value}` : r.value,
    title: `CORE ${r.value}, ${r.edition}${r.current ? "" : " (an older edition)"}${r.advisory ? `. ${r.advisory}` : ""}`,
  });
}

// --- watchlist (card #10) ---------------------------------------------------------------

function changeWatch(w, focus) {
  MINE.watch = w;
  if (!save(STORE, w, KNOWN)) S.shareMsg = "This browser would not save the watchlist; it lasts for this visit only.";
  UI.focus = focus;
  render();
}
function star(v, worded = false) {
  const on = has(MINE.watch, "venues", v.id);
  const name = `Follow ${v.acronym || v.name}`;
  const b = attr(el("button", { type: "button", className: worded ? "btn" : "star", title: name }), { "aria-pressed": String(on), "aria-label": name, "data-k": `star:${v.id}${worded ? ":w" : ""}` });
  b.append(svg("star"));
  if (worded) b.append(on ? "Following" : "Follow");
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    changeWatch(toggle(MINE.watch, "venues", v.id), b.dataset.k);
  });
  return b;
}
const shareLink = (view) => {
  const params = encodeWatch(MINE.watch);
  return `${location.origin}${location.pathname}#view=${view === "venues" ? "venues" : "deadlines"}${params ? `&${params}` : ""}`;
};

/** A banner while a shared watchlist is being looked at: add it to one's own, or go back. */
function sharedBanner() {
  if (!SHARED.watch) return null;
  const s = SHARED.watch;
  const add = attr(el("button", { type: "button", className: "btn", textContent: "Add to my watchlist" }), { "data-k": "shared-add" });
  add.addEventListener("click", () => {
    const w = merge(MINE.watch, SHARED.watch);
    leaveShared();
    changeWatch(w, "fsum-lab");
  });
  const back = attr(el("button", { type: "button", className: "linkbtn", textContent: "Back to my watchlist" }), { "data-k": "shared-close" });
  back.addEventListener("click", () => {
    leaveShared();
    render();
  });
  return el(
    "p",
    { className: "banner incoming", role: "status" },
    svg("star"),
    `This link shares a watchlist of ${plural(s.venues.length, "venue", "venues")} and ${plural(s.areas.length, "area", "areas")}, shown below. Your own watchlist is unchanged.`,
    el("span", { className: "grow" }),
    add,
    back,
  );
}
function leaveShared() {
  SHARED.watch = null;
  F = { ...cloneFilters(F), watched: false };
  saveFilters();
  if (/^#?view=/.test(location.hash)) history.replaceState(null, "", "#deadlines");
}

/** For each followed venue, what comes next: a pending decision, else its next deadline. */
function following(now, view) {
  const w = active();
  const rows = [];
  for (const id of w.venues) {
    const v = BY.get(id);
    if (!v) continue;
    const p = pending(v, now);
    if (p) {
      rows.push({ v, ms: p.ms, due: p.n.due, text: `Decision${p.track ? `, ${p.track}` : ""} for ${p.ed.year}`, est: p.n.estimated });
      continue;
    }
    const n = nextDue(v, now);
    if (n) rows.push({ v, ms: n.ms, due: n.d.due, text: `${showTrack(track(n.d)) ? `${track(n.d)}, ` : ""}${n.d.kind === "abstract" ? "abstract" : "paper"} deadline`, est: n.d.estimated });
    else rows.push({ v, ms: Infinity, due: null, text: "No date on record" });
  }
  rows.sort((a, b) => a.ms - b.ms || a.v.id.localeCompare(b.v.id));
  const head = el("div", { className: "pinned-h" }, el("h2", { textContent: SHARED.watch ? "Shared watchlist" : "Following" }));
  if (!SHARED.watch) {
    const share = attr(el("button", { type: "button", className: "linkbtn" }, svg("link"), " Copy a link to my watchlist"), { "data-k": "share" });
    share.addEventListener("click", () => {
      const link = shareLink(view);
      // Show the link at once: the clipboard can refuse, or never answer.
      S.shareMsg = `Link: ${link}`;
      UI.focus = "share-out";
      render();
      navigator.clipboard?.writeText(link).then(
        () => {
          if (S.shareMsg === `Link: ${link}`) {
            S.shareMsg = `Copied: ${link}`;
            const o = document.querySelector('[data-k="share-out"]');
            if (o) o.textContent = S.shareMsg;
          }
        },
        () => {},
      );
    });
    head.append(share);
  }
  const areas = w.areas.filter((a) => TREE.byId.has(a));
  return el(
    "section",
    { className: "pinned" },
    head,
    S.shareMsg && !SHARED.watch ? attr(el("p", { className: "note share-out", tabIndex: -1, textContent: S.shareMsg }), { "data-k": "share-out", role: "status" }) : null,
    areas.length ? el("p", { className: "note" }, `Watching ${areas.length === 1 ? "an area" : "areas"}: `, areas.map((a, i) => [i ? ", " : "", SHORT[a] || TREE.byId.get(a).name])) : null,
    el(
      "ul",
      { className: "list" },
      rows.map((r) =>
        el(
          "li",
          { className: "dl" },
          el("span", { className: "date plain" }, r.due ? el("b", { textContent: r.ms - now < 330 * DAY ? dm(r.due) : dmy(r.due) }) : ""),
          el("span", { className: "who" }, el("span", { className: "acr" }, vlink(r.v)), pill(r.v)),
          el("span", { className: "what" }, r.text[0].toUpperCase() + r.text.slice(1), r.est ? el("span", { className: "est", textContent: " est." }) : null),
          r.due ? left(r.ms, now) : el("span"),
          star(r.v),
        ),
      ),
    ),
  );
}

// --- sentence controls: a phrase opens a small menu --------------------------------------

function menu(id, label, build) {
  const sum = attr(el("summary", { textContent: label }), { "data-k": `menu:${id}`, "aria-haspopup": "true" });
  const d = el("details", { className: "pick" }, sum, el("div", { className: "menu", role: "group", ariaLabel: label }, build()));
  d.open = S.keep === id;
  d.addEventListener("toggle", () => {
    if (!d.isConnected) return; // an old menu, replaced by a redraw
    if (d.open) for (const o of document.querySelectorAll("details.pick[open]")) if (o !== d) o.open = false;
  });
  return d;
}
const choice = (id, text, on, act) => {
  const b = attr(el("button", { type: "button", className: "opt", textContent: text }), { "aria-pressed": String(on), "data-k": `opt:${id}:${text}` });
  b.addEventListener("click", () => {
    act();
    UI.focus = UI.focus || `menu:${id}`;
    render();
  });
  return b;
};
const windowWords = (n) => (n ? WINDOWS.find(([x]) => x === n)[1] : "any time");
/** The deadline window in the sentence: the same state as the panel's "Next deadline" filter. */
function rangeMenu() {
  return menu("range", windowWords(F.within), () =>
    WINDOWS.map(([n, t]) =>
      choice("range", t[0].toUpperCase() + t.slice(1), F.within === n, () => {
        F = { ...cloneFilters(F), within: n };
        saveFilters();
        UI.focus = "menu:range";
        UI.announce = true;
      }),
    ),
  );
}

// --- deadlines: one item per venue edition -----------------------------------------------

function items(now, until, keep) {
  const out = [];
  for (const v of V) {
    if (!keep(v)) continue;
    for (const ed of v.editions || []) {
      const ds = (ed.deadlines || [])
        .filter((d) => SUBMIT(d) && (S.est || !d.estimated))
        .map((d) => ({ ...d, ms: msOf(d) }))
        .filter((d) => d.ms > now && d.ms <= until)
        .sort((a, b) => a.ms - b.ms);
      if (!ds.length) continue;
      const first = ds[0];
      // An abstract pairs with the paper of the same track that follows it, never a later round's.
      const pair = first.kind === "abstract" ? ds.find((d) => d.kind === "paper" && track(d) === track(first)) : null;
      const papers = new Set(ds.filter((d) => d.kind === "paper" && d !== pair && d !== first).map((d) => d.due));
      out.push({ v, year: ed.year, first, pair, more: papers.size, ms: first.ms, src: ed.source_url, key: `${v.id}|${ed.year}` });
    }
    for (const s of v.special_issues || []) {
      const ms = Date.parse(s.due);
      if (ms > now && ms <= until) out.push({ v, year: null, special: true, first: { kind: "special issue", label: s.title, due: s.due, timezone_label: s.timezone_label, ms, source_url: s.source_url }, ms, more: 0, key: `${v.id}|si|${s.due}` });
    }
  }
  return out.sort((a, b) => a.ms - b.ms || a.key.localeCompare(b.key));
}
const until = (f, now) => (f.within ? now + f.within * DAY : Infinity);

/** Why a venue passed the topic filter: a keyword its call matched, or a related area. */
function whyTheme(v, f) {
  if (!f.themes.size) return null;
  const m = v._themes.filter((t) => f.themes.has(t.t) && (f.related || t.level === "named"));
  if (!m.length) return null;
  const best = m.find((t) => t.level === "named") || m[0];
  const via = (best.via || [])
    .map((x) => (TREE.byId.has(x) ? TREE.byId.get(x).name : x))
    .slice(0, 2)
    .join(", ");
  return el("span", { className: `why ${best.level}`, title: best.level === "named" ? "The call for papers matched this" : "Tagged with an area where this work is often sent", textContent: best.level === "named" ? `call: ${via}` : `related: ${via}` });
}
function what(it) {
  const f = it.first;
  const bits = [];
  const t = showTrack(track(f)) && !it.special ? track(f) : "";
  if (it.special) bits.push(el("span", { className: "si", textContent: `Special issue: ${(f.label || "").replace(/^special issue (on|in|about)\s+/i, "")}` }));
  else {
    if (t) bits.push(el("span", { className: "trk", textContent: t }));
    if (f.kind === "abstract") bits.push(it.pair ? el("span", {}, "Abstract, then paper ", el("b", { textContent: dm(it.pair.due) })) : "Abstract only");
  }
  if (f.estimated) bits.push(el("span", { className: "est", textContent: bits.length ? "est." : "Estimated date" }));
  if (it.more) bits.push(el("span", { className: "muted", textContent: `+${it.more} more ${it.more === 1 ? "round" : "rounds"}` }));
  const z = zoneTag(f);
  if (z) bits.push(el("span", { className: "zone", textContent: z }));
  bits.push(whyTheme(it.v, F));
  return el("span", { className: "what" }, bits);
}
function dateBtn(it, label) {
  const a = ann(it.first.due);
  const b = attr(el("button", { type: "button", className: "date" }, label || [el("span", { className: "wd", textContent: a.wd }), " ", el("b", { textContent: String(a.d) })]), {
    "aria-expanded": String(S.detail === it.key),
    "aria-label": `${smart(it.first.due)}, ${it.v.acronym || it.v.name}: show time, zone and source`,
    "data-k": `date:${it.key}`,
  });
  b.addEventListener("click", () => {
    S.detail = S.detail === it.key ? null : it.key;
    UI.focus = b.dataset.k;
    render();
  });
  return b;
}
/** The line a date opens: what the call says, what that is for the reader, and where it was read. */
function detail(it) {
  const ds = [it.first, it.pair].filter(Boolean);
  return el(
    "li",
    { className: "detail" },
    ds.map((d) =>
      el(
        "p",
        {},
        el("b", { textContent: `${d.kind === "special issue" ? "Special issue" : d.kind === "abstract" ? "Abstract" : "Paper"}: ` }),
        d.label && d.kind !== "special issue" ? `${d.label}. ` : "",
        `${stated(d.due, d.timezone_label)} as stated; ${inZone(d.ms || msOf(d), S.zone)} for you. `,
        `${provenance(d)} `,
        d.source_url || it.src || websiteOf(it.v) ? el("a", { href: d.source_url || it.src || websiteOf(it.v), rel: "noopener noreferrer", textContent: "Source" }) : null,
      ),
    ),
  );
}
const row = (it, now, label) => {
  const li = el("li", { className: "dl" }, dateBtn(it, label), el("span", { className: "who" }, el("span", { className: "acr" }, vlink(it.v)), pill(it.v)), what(it), left(it.ms, now), star(it.v));
  return S.detail === it.key ? [li, detail(it)] : [li];
};

// Workshops of one host and year fold into one line (card #16).
function groupRow(g, now) {
  const id = `${g.host.id}-${g.year}`;
  const open = S.open.has(id);
  const name = `${g.items.length} workshops at ${g.host.acronym || g.host.name}`;
  const tog = attr(el("button", { type: "button", className: "toggle", textContent: open ? "Hide" : "Show" }), { "aria-expanded": String(open), "aria-label": `${open ? "Hide" : "Show"} ${name}`, "data-k": `grp:${id}` });
  tog.addEventListener("click", () => {
    open ? S.open.delete(id) : S.open.add(id);
    UI.focus = tog.dataset.k;
    render();
  });
  const lastDue = g.items.at(-1).first.due;
  const a = ann(g.items[0].first.due);
  const li = el(
    "li",
    { className: "group" },
    el(
      "div",
      { className: "dl" },
      el("span", { className: "date plain" }, el("span", { className: "wd", textContent: a.wd }), " ", el("b", { textContent: String(a.d) })),
      el("span", { className: "who" }, el("span", { className: "acr" }, `${g.items.length} workshops at `, vlink(g.host))),
      el("span", { className: "what" }, dm(lastDue) !== dm(g.items[0].first.due) ? `to ${dm(lastDue)}` : ""),
      left(g.ms, now),
      tog,
    ),
  );
  if (open) li.append(el("ul", { className: "list sub" }, g.items.flatMap((it) => row(it, now))));
  return li;
}
function fold(list) {
  const by = new Map();
  for (const it of list) {
    if (it.v.type === "workshop" && it.v.parent && BY.has(it.v.parent)) {
      const k = `${it.v.parent}|${it.year}`;
      by.set(k, [...(by.get(k) || []), it]);
    }
  }
  const out = [];
  const done = new Set();
  for (const it of list) {
    const k = `${it.v.parent}|${it.year}`;
    const grp = it.v.type === "workshop" && by.get(k);
    if (grp && grp.length > 1) {
      if (!done.has(k)) {
        done.add(k);
        out.push({ group: true, host: BY.get(it.v.parent), year: it.year, items: grp, ms: grp[0].ms });
      }
    } else out.push(it);
  }
  return out;
}

function onboarding() {
  const chip = (id) => {
    const on = F.areas.has(id);
    const b = attr(el("button", { type: "button", className: "chip", textContent: SHORT[id] || TREE.byId.get(id).name }), { "aria-pressed": String(on), "data-k": `chip:${id}` });
    b.addEventListener("click", () => {
      const g = cloneFilters(F);
      on ? g.areas.delete(id) : g.areas.add(id);
      setFilters(g, b.dataset.k);
    });
    return b;
  };
  const done = attr(el("button", { type: "button", className: "linkbtn", textContent: F.areas.size ? "Done" : "Skip, show everything" }), { "data-k": "onboard-done" });
  done.addEventListener("click", () => {
    S.onboarded = true;
    savePrefs();
    UI.focus = "menu:range";
    render();
  });
  return el(
    "div",
    { className: "onboard" },
    el("p", { className: "lab", textContent: "Which areas do you work in? This sets the Research area filter, which you can change any time." }),
    el("div", { className: "chips" }, TREE.nodes.filter((t) => !t.parent).map((t) => chip(t.id)), done),
  );
}

/** Calendar feeds (card #9): one area's feed when exactly one area is chosen, with a watch button. */
function feedLine() {
  const area = oneArea();
  const href = feedFor("areas", area, FEEDS);
  const p = el("p", { className: "note feed" });
  if (!href) {
    p.append(svg("calendar-plus"), " Calendar feeds: choose one research area for its feed of submission deadlines, or use a venue's own calendar link on its page.");
    return p;
  }
  const name = TREE.byId.get(area).name;
  const url = new URL(href, location.href).href;
  p.append(svg("calendar-plus"), " Calendar feed: ", el("a", { href, textContent: `${name} submission deadlines (.ics)` }), `. To subscribe, add ${url} to your calendar app by URL; it then updates itself. `);
  if (!SHARED.watch) {
    const on = has(MINE.watch, "areas", area);
    const w = attr(el("button", { type: "button", className: "linkbtn", textContent: on ? `Stop watching ${name}` : `Watch ${name}` }), { "aria-pressed": String(on), "data-k": "watch-area" });
    w.addEventListener("click", () => changeWatch(toggle(MINE.watch, "areas", area), "watch-area"));
    p.append(w);
  }
  return p;
}
function oneArea() {
  const all = [...F.areas, ...F.subs].filter((a) => a !== "none");
  return all.length === 1 && F.areas.size + F.subs.size === 1 ? all[0] : "";
}

// --- the view contexts: what a view counts, for the panel, the summary and "Show N" -----

const watchOK = (v, f) => !f.watched || inWatch(v, active(), TREE);
const testMain = (v, f) => passes(v, f, { byId: BY, now: NOW() }) && watchOK(v, f);
/** A weight from each venue's item times: under `f`, the items inside its deadline window. */
function weightFrom(list, now) {
  const m = new Map();
  for (const it of list) m.set(it.v, [...(m.get(it.v) || []), it.ms]);
  return (v, f) => {
    const ms = m.get(v) || [];
    const u = until(f, now);
    let n = 0;
    for (const t of ms) if (t <= u) n++;
    return n;
  };
}
const countOf = (ctx, f) => countWith(V, f, ctx.test, ctx.weight);

function viewDeadlines() {
  const now = NOW();
  const f = F;
  const keep = (v) => testMain(v, f);
  const list = items(now, until(f, now), keep);
  const rlabel = f.within ? `in the ${windowWords(f.within)}` : "coming up";
  const ctx = { test: testMain, weight: weightFrom(items(now, Infinity, () => true), now), unit: ["deadline", "deadlines"], what: rlabel };
  const out = [el("h1", { className: "vh", textContent: "Deadlines" }), sharedBanner()];
  if (!S.onboarded && !SHARED.watch) out.push(onboarding());
  if (active().venues.length || active().areas.length) out.push(following(now, "deadlines"));
  if (S.mode === "calendar") return out.concat(viewCalendar(f, now));
  if (S.mode === "timeline") return out.concat(viewTimeline(f, now));
  setSide(f, ctx, list.length);

  out.push(
    el(
      "div",
      { className: "sentence-row" },
      el("p", { className: "sentence" }, el("b", { textContent: String(list.length) }), ` ${list.length === 1 ? "deadline" : "deadlines"} ${f.within ? "in the " : ""}`, rangeMenu(), el("span", { className: "aside", textContent: "dates in AoE unless marked" })),
      modeSwitch(),
    ),
    summary(f, ctx, setFilters),
  );
  if (!list.length) out.push(emptyHelp(f, ctx, setFilters));

  // Month groups, each deadline in the month its call states it in (timeline.js, card #11).
  const shown = fold(list);
  const t = timeline(
    shown.map((it) => ({ due: it.group ? it.items[0].first.due : it.first.due, it })),
    now,
    f.within ? Math.min(36, Math.ceil(f.within / 28) + 1) : 36,
  );
  t.months
    .filter((m) => m.rows.length)
    .forEach((m, i) => {
      const [y, mo] = m.key.split("-").map(Number);
      const rows = m.rows.map((r) => r.it);
      const flat = rows.flatMap((it) => (it.group ? it.items : [it]));
      const est = flat.filter((it) => it.first.estimated).length;
      const foldable = (!f.within || f.within > 90) && i >= 2 && list.length > 40;
      const folded = foldable && !S.openMonths.has(m.key);
      const name = `${MONTHS[mo - 1]}${y !== thisYear() ? ` ${y}` : ""}`;
      const h = el("h2", {}, el("span", { textContent: name }), vh(", "), el("span", { className: "n", textContent: `${plural(flat.length, "deadline", "deadlines")}${est ? `, ${est} estimated` : ""}` }));
      const sec = el("section", { className: "month" }, h);
      if (foldable) {
        const b = attr(el("button", { type: "button", className: "toggle", textContent: folded ? "Show" : "Hide" }), { "aria-expanded": String(!folded), "aria-label": `${folded ? "Show" : "Hide"} ${name}`, "data-k": `month:${m.key}` });
        b.addEventListener("click", () => {
          folded ? S.openMonths.add(m.key) : S.openMonths.delete(m.key);
          UI.focus = b.dataset.k;
          render();
        });
        h.append(b);
      }
      if (!folded) sec.append(el("ul", { className: "list" }, rows.flatMap((it) => (it.group ? [groupRow(it, now)] : row(it, now)))));
      out.push(sec);
    });
  if (t.later) out.push(el("p", { className: "note", textContent: `${plural(t.later, "more deadline falls", "more deadlines fall")} after ${t.months.at(-1).label}.` }));
  out.push(feedLine());
  return out;
}

// --- three ways to see the same deadlines --------------------------------------------------

function modeSwitch() {
  const seg = el("div", { className: "seg", role: "group", ariaLabel: "Show deadlines as" });
  for (const [k, t] of [
    ["list", "List"],
    ["calendar", "Calendar"],
    ["timeline", "Timeline"],
  ]) {
    const b = attr(el("button", { type: "button", textContent: t }), { "aria-pressed": String(S.mode === k), "data-k": `mode:${k}` });
    b.addEventListener("click", () => {
      S.mode = k;
      S.day = null;
      UI.focus = b.dataset.k;
      savePrefs();
      render();
    });
    seg.append(b);
  }
  return seg;
}
const iso = (y, m, d) => `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
const todayISO = () => {
  const t = new Date();
  return iso(t.getFullYear(), t.getMonth() + 1, t.getDate());
};
const longDay = (date) => {
  const [y, m, d] = date.split("-").map(Number);
  return `${WD[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]} ${d} ${MONTHS[m - 1]}${y !== thisYear() ? ` ${y}` : ""}`;
};

/** Every abstract and paper deadline (and special issue) whose announced day falls in a month. */
function monthEntries(y, m, keep, u) {
  const out = [];
  for (const v of V) {
    if (!keep(v)) continue;
    for (const ed of v.editions || []) {
      for (const d of ed.deadlines || []) {
        if (!SUBMIT(d) || (!S.est && d.estimated) || msOf(d) > u) continue;
        const a = ann(d.due);
        if (a.y === y && a.m === m) out.push({ v, d, day: a.d, date: d.due.slice(0, 10), host: v.type === "workshop" && v.parent && BY.has(v.parent) ? v.parent : null });
      }
    }
    for (const s of v.special_issues || []) {
      const a = ann(s.due);
      if (a.y === y && a.m === m && Date.parse(s.due) <= u) out.push({ v, d: { kind: "special issue", due: s.due }, day: a.d, date: s.due.slice(0, 10), host: null });
    }
  }
  return out.sort((a, b) => a.day - b.day || a.v._tier - b.v._tier || (a.v.acronym || a.v.name).localeCompare(b.v.acronym || b.v.name));
}

function viewCalendar(f, now) {
  if (!S.cal) {
    const t = new Date(now);
    S.cal = { y: t.getFullYear(), m: t.getMonth() + 1 };
  }
  const { y, m } = S.cal;
  const keep = (v) => testMain(v, f);
  const u = until(f, now);
  const es = monthEntries(y, m, keep, u);
  const mlo = Math.max(now, Date.parse(`${iso(y, m, 1)}T00:00:00+14:00`));
  const mhi = Date.parse(`${iso(y, m, new Date(Date.UTC(y, m, 0)).getUTCDate())}T23:59:59-12:00`);
  const inMonth = (k, hi) =>
    items(mlo, hi, k).filter((it) => {
      const a = ann(it.first.due);
      return a.y === y && a.m === m;
    });
  const up = inMonth(keep, Math.min(mhi, u));
  const ctx = { test: testMain, weight: weightFrom(inMonth(() => true, mhi), now), unit: ["deadline", "deadlines"], what: `still to come in ${MONTHS[m - 1]}` };
  setSide(f, ctx, up.length);
  const step = (k) => {
    const t = new Date(Date.UTC(y, m - 1 + k, 1));
    S.cal = { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1 };
    S.day = null;
  };
  const nav = (k, label, ic) => {
    const b = attr(el("button", { type: "button", className: "iconbtn" }, svg(ic)), { "aria-label": label, "data-k": `cal:${k}` });
    b.addEventListener("click", () => {
      step(k);
      UI.focus = b.dataset.k;
      render();
    });
    return b;
  };
  const t0 = new Date(now);
  const isNow = y === t0.getFullYear() && m === t0.getMonth() + 1;
  const todayB = el("button", { type: "button", className: "linkbtn", textContent: "This month", hidden: isNow });
  todayB.addEventListener("click", () => {
    S.cal = null;
    S.day = null;
    render();
  });
  const out = [
    el(
      "div",
      { className: "sentence-row" },
      el(
        "p",
        { className: "sentence" },
        el("b", { textContent: String(up.length) }),
        ` ${up.length === 1 ? "deadline" : "deadlines"} still to come in `,
        el("span", { className: "monthnav" }, nav(-1, "Previous month", "chevron-left"), el("b", { textContent: `${MONTHS[m - 1]} ${y}` }), nav(1, "Next month", "chevron-right")),
        " ",
        todayB,
      ),
      modeSwitch(),
    ),
    summary(f, ctx, setFilters),
  ];
  if (!up.length) out.push(emptyHelp(f, ctx, setFilters));

  // A Monday-first grid; workshops of one host on one day share a line.
  const first = (new Date(Date.UTC(y, m - 1, 1)).getUTCDay() + 6) % 7;
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const today = todayISO();
  const grid = el("div", { className: "cal", role: "group", ariaLabel: `${MONTHS[m - 1]} ${y}` });
  grid.append(el("div", { className: "cal-row cal-head", ariaHidden: "true" }, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => el("div", { textContent: d }))));
  let rowEl = el("div", { className: "cal-row" });
  for (let i = 0; i < first; i++) rowEl.append(el("div", { className: "cal-cell blank" }));
  for (let d = 1; d <= days; d++) {
    const date = iso(y, m, d);
    const list = es.filter((e) => e.day === d);
    const lines = [];
    const hosts = new Map();
    for (const e of list) {
      if (e.host) {
        hosts.set(e.host, (hosts.get(e.host) || 0) + 1);
        if (hosts.get(e.host) > 1) continue;
      }
      lines.push(e);
    }
    const chips = lines.map((e) => {
      const n = e.host ? hosts.get(e.host) : 0;
      const name = n > 1 ? `${n} ${BY.get(e.host).acronym || BY.get(e.host).name} ws.` : e.v.acronym || e.v.name;
      return el("span", { className: `chip-d${e.d.kind === "abstract" ? " abs" : ""}${e.d.estimated ? " estd" : ""}${e.v._tier === 0 ? " astar" : ""}`, textContent: name, title: `${e.v.acronym || e.v.name}: ${e.d.kind}${e.d.estimated ? ", estimated" : ""}` });
    });
    const MAX = 3;
    const names = [...new Set(list.map((e) => e.v.acronym || e.v.name))];
    const cell = attr(
      el(
        "button",
        { type: "button", className: `cal-cell${date === today ? " today" : ""}${date < today ? " past" : ""}${S.day === date ? " sel" : ""}` },
        el("span", { className: "dn", textContent: String(d) }),
        list.length ? el("span", { className: "cnt", textContent: String(list.length) }) : null,
        el("span", { className: "chips-d" }, chips.slice(0, MAX), chips.length > MAX ? el("span", { className: "more-d", textContent: `+${chips.length - MAX} more` }) : null),
      ),
      {
        "aria-label": `${longDay(date)}: ${list.length ? `${plural(list.length, "deadline", "deadlines")}, ${names.slice(0, 6).join(", ")}${names.length > 6 ? " and more" : ""}` : "no deadlines"}`,
        "aria-pressed": String(S.day === date),
        "data-k": `day:${date}`,
      },
    );
    if (!list.length) cell.disabled = true;
    cell.addEventListener("click", () => {
      S.day = S.day === date ? null : date;
      UI.focus = `day:${date}`;
      render();
    });
    rowEl.append(cell);
    if ((first + d) % 7 === 0) {
      grid.append(rowEl);
      rowEl = el("div", { className: "cal-row" });
    }
  }
  if (rowEl.children.length) {
    while (rowEl.children.length < 7) rowEl.append(el("div", { className: "cal-cell blank" }));
    grid.append(rowEl);
  }
  out.push(
    grid,
    el(
      "p",
      { className: "legend" },
      el("span", { className: "chip-d astar", textContent: "Bold" }),
      " A* ",
      el("span", { className: "chip-d abs", textContent: "Grey" }),
      " abstract ",
      el("span", { className: "chip-d estd", textContent: "Dashed" }),
      " estimated. Pick a day to list its deadlines.",
    ),
  );
  if (S.day) {
    const lo = Date.parse(`${S.day}T00:00:00+14:00`) - 1;
    const hi = Math.min(u, Date.parse(`${S.day}T23:59:59-12:00`));
    const its = items(lo, hi, keep).filter((it) => it.first.due.slice(0, 10) === S.day);
    out.push(
      el(
        "section",
        { className: "month dayl" },
        el("h2", {}, el("span", { textContent: longDay(S.day) }), vh(", "), el("span", { className: "n", textContent: plural(its.length, "deadline", "deadlines") })),
        el("ul", { className: "list" }, fold(its).flatMap((it) => (it.group ? [groupRow(it, now)] : row(it, now)))),
      ),
    );
  }
  return out;
}

// --- month timeline: submission to decision, per edition ------------------------------------

const noon = (date) => Date.parse(`${date}T12:00:00Z`);
/**
 * Rows of marks on a shared month axis. Each row: { label, marks: [{date, kind, soft, title}] }
 * or { head }. kind is abstract, paper or decision; soft marks are estimated or typical.
 */
function gantt(rows, { from, months, caption }) {
  const [fy, fm] = from.split("-").map(Number);
  const a0 = Date.UTC(fy, fm - 1, 1);
  const a1 = Date.UTC(fy, fm - 1 + months, 1);
  const pct = (date) => Math.max(0, Math.min(100, ((noon(date) - a0) / (a1 - a0)) * 100));
  const ticks = Array.from({ length: months }, (_, i) => {
    const t = new Date(Date.UTC(fy, fm - 1 + i, 1));
    return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, at: ((t - a0) / (a1 - a0)) * 100 };
  });
  const lines = el("div", { className: "g-lines", ariaHidden: "true" }, ticks.map((t) => el("span", { style: `left:${t.at}%` })), el("span", { className: "now", style: `left:${pct(todayISO())}%` }));
  const axis = el(
    "div",
    { className: "g-row g-axis", ariaHidden: "true" },
    el("span"),
    el("div", { className: "g-track" }, ticks.map((t, i) => el("span", { style: `left:${t.at}%` }, t.m === 1 || i === 0 ? el("span", { className: "g-yr", textContent: String(t.y) }) : null, MON[t.m - 1]))),
  );
  const body = rows.map((r) => {
    if (r.head) return el("div", { className: "g-row g-head" }, attr(el("span", { textContent: r.head }), { role: "heading", "aria-level": "2" }), el("span"));
    const pos = r.marks.map((k) => pct(k.date));
    const tr = el("div", { className: "g-track" });
    if (pos.length > 1) tr.append(el("span", { className: `g-span${r.marks.at(-1).soft ? " soft" : ""}`, style: `left:${Math.min(...pos)}%;width:${Math.max(...pos) - Math.min(...pos)}%` }));
    r.marks.forEach((k, i) => tr.append(el("span", { className: `g-m ${k.kind}${k.soft ? " soft" : ""}`, style: `left:${pos[i]}%`, title: k.title })));
    return el("div", { className: "g-row" }, el("span", { className: "g-lab" }, r.label), tr, vh(r.marks.map((k) => k.title).join("; ")));
  });
  return el("figure", { className: "gantt" }, el("figcaption", { className: "vh", textContent: caption }), axis, el("div", { className: "g-body" }, lines, body));
}
const markOf = (d, kind) => ({ date: d.due.slice(0, 10), kind, soft: !!d.estimated, title: `${kind[0].toUpperCase() + kind.slice(1)} ${dmy(d.due)}${d.estimated ? " (estimated)" : ""}` });
const HOW = { announced: "announced", estimated: "estimated", typical: "typical review time", assumed: "assumed, no history", yours: "your date" };
const decisionMark = (dec) => ({ date: dec.date, kind: "decision", soft: dec.how !== "announced" && dec.how !== "yours", title: `Decision ${dmy(`${dec.date}T12:00:00Z`)} (${HOW[dec.how]})` });

function viewTimeline(f, now) {
  const keep = (v) => v.type !== "workshop" && testMain(v, f);
  const list = items(now, until(f, now), keep).filter((it) => !it.special);
  const ws = items(now, until(f, now), (v) => v.type === "workshop" && testMain(v, f)).length;
  const tlabel = f.within ? `in the ${windowWords(f.within)}` : "coming up";
  const ctx = {
    test: testMain,
    weight: weightFrom(items(now, Infinity, (v) => v.type !== "workshop").filter((it) => !it.special), now),
    unit: ["conference or journal deadline", "conference and journal deadlines"],
    what: tlabel,
    noWorkshops: true,
  };
  setSide(f, ctx, list.length);
  const rows = [];
  let lastM = "";
  for (const it of list) {
    const a = ann(it.first.due);
    const mk = `${a.y}-${a.m}`;
    if (mk !== lastM) {
      rows.push({ head: `${MONTHS[a.m - 1]}${a.y !== thisYear() ? ` ${a.y}` : ""}` });
      lastM = mk;
    }
    const paper = it.first.kind === "paper" ? it.first : it.pair;
    const marks = [];
    if (it.first.kind === "abstract") marks.push(markOf(it.first, "abstract"));
    if (paper) {
      marks.push(markOf(paper, "paper"));
      const ed = it.v.editions.find((e) => e.year === it.year);
      const dec = decisionFor(it.v, ed, paper, reviewDays(it.v));
      if (dec.how !== "assumed") marks.push(decisionMark(dec));
    }
    rows.push({ label: [el("span", { className: "acr" }, vlink(it.v)), pill(it.v)], marks });
  }
  const cap = 60;
  const many = !S.tlAll && rows.length > cap;
  const shown = many ? rows.slice(0, cap) : rows;
  const t = new Date(now);
  const from = iso(t.getFullYear(), t.getMonth() + 1, 1);
  const latest =
    shown
      .flatMap((r) => (r.marks || []).map((k) => k.date))
      .sort()
      .at(-1) || from;
  const [ly, lm] = latest.split("-").map(Number);
  const [sy, sm] = from.split("-").map(Number);
  const months = Math.min(20, Math.max(4, (ly - sy) * 12 + lm - sm + 1));
  const out = [
    el(
      "div",
      { className: "sentence-row" },
      el("p", { className: "sentence" }, el("b", { textContent: String(list.length) }), ` ${list.length === 1 ? "conference or journal deadline" : "conference and journal deadlines"} ${f.within ? "in the " : ""}`, rangeMenu()),
      modeSwitch(),
    ),
    summary(f, ctx, setFilters),
    el(
      "p",
      { className: "legend" },
      el("span", { className: "g-key abstract" }),
      " abstract ",
      el("span", { className: "g-key paper" }),
      " paper ",
      el("span", { className: "g-key decision" }),
      " decision ",
      el("span", { className: "g-key decision soft" }),
      " estimated or typical. The bar is the wait for a decision.",
      ws ? ` ${ws} workshop deadlines are in the list.` : "",
    ),
  ];
  if (!list.length) out.push(emptyHelp(f, ctx, setFilters));
  else out.push(gantt(shown, { from, months, caption: "Submission and decision dates per venue edition" }));
  if (many) {
    const b = attr(el("button", { type: "button", className: "btn", textContent: `Show all ${list.length}` }), { "data-k": "tl-all" });
    b.addEventListener("click", () => {
      S.tlAll = true;
      render();
    });
    out.push(el("p", { className: "more" }, b));
  }
  return out;
}

// --- filters (card #26): two ways in, one folded line per filter ------------------------

function saveFilters() {
  try {
    STORE.setItem("conftrack.filters", JSON.stringify(toJSON(F)));
  } catch {
    // Storage refused: the filters last for this visit only.
  }
}
const names = () => ({
  theme: (id) => (THEMES_D.find((t) => t.id === id) || { name: id }).name,
  node: (id) => SHORT[id] || TREE.byId.get(id)?.name || id,
  venue: (id) => {
    const v = BY.get(id);
    return v ? v.acronym || v.name : id;
  },
  watch: SHARED.watch ? "on the shared watchlist" : "on my watchlist",
});

/** A change from the panel, the summary or the empty helper: save, announce, re-render, keep focus. */
function setFilters(f, focus) {
  F = f;
  saveFilters();
  UI.focus = focus;
  UI.announce = true;
  render();
}
let SIDE = null;
function setSide(f, ctx, n) {
  SIDE = { f, ctx };
  UI.live = `${plural(n, ctx.unit[0], ctx.unit[1])} ${ctx.what}`;
}
const linkBtn = (text, k) => attr(el("button", { type: "button", className: "linkbtn", textContent: text }), { "data-k": k });
const brief = (xs) => (xs.length <= 2 ? xs.join(", ") : `${xs[0]} +${xs.length - 1}`);
const toggleIn = (set, x, on) => (on ? set.add(x) : set.delete(x));

/**
 * The filter panel for state `f`. `set(g, focusKey)` applies a new state.
 * The main panel (ctx.plan false) has the two ways in and becomes a sheet on
 * phones; the plan's panel is drawn inline and leaves out what a plan does
 * not use (kind, the deadline window, the watchlist, the ways in).
 */
function renderSide(f, ctx, set) {
  const plan = !!ctx.plan;
  const openKey = plan ? "openP" : "open";
  const box = (k, text, on, act, { radio = null, cls = "", disabled = false, mod = null } = {}) => {
    const dead = !on && mod ? wouldEmpty(V, f, mod, ctx.test, ctx.weight) : false;
    const input = attr(el("input", { type: radio ? "radio" : "checkbox", checked: on, disabled }), { "data-k": `${plan ? "p:" : ""}${k}`, ...(radio ? { name: `${plan ? "p-" : ""}${radio}` } : {}) });
    input.addEventListener("change", () => {
      const g = cloneFilters(f);
      act(g, input.checked);
      set(g, input.dataset.k);
    });
    return el("label", { className: `fcx ${cls}${dead ? " zero" : ""}`.trim() }, input, el("span", { className: "ft" }, text, dead ? vh(" (none would show)") : null));
  };
  const fsection = (id, title, value, kids) => {
    const d = el(
      "details",
      { className: "fs", open: UI[openKey] === id },
      attr(el("summary", {}, el("span", { className: "fs-t", textContent: title }), el("span", { className: `fs-v${value ? " on" : ""}`, textContent: value || "Any" })), { "data-k": `${plan ? "p:" : ""}sec:${id}` }),
      el("div", { className: "fs-body" }, kids),
    );
    d.addEventListener("toggle", () => {
      if (!d.isConnected) return;
      if (d.open) {
        UI[openKey] = id;
        for (const o of d.parentElement.querySelectorAll("details.fs[open]")) if (o !== d) o.open = false;
      } else if (UI[openKey] === id) UI[openKey] = "";
    });
    return d;
  };
  const nm = names();
  const topic = THEMES_D.length
    ? fsection("theme", "Topic", brief([...f.themes].map(nm.theme)) + (f.related && f.themes.size ? " +related" : ""), [
        THEMES_D.map((t) => box(`th:${t.id}`, t.name, f.themes.has(t.id), (g, on) => toggleIn(g.themes, t.id, on), { mod: (g) => g.themes.add(t.id) })),
        f.themes.size ? box("th:related", "Also venues in related areas", f.related, (g, on) => (g.related = on), { cls: "sub" }) : null,
      ])
    : null;

  const kids = (id) => TREE.nodes.filter((t) => t.parent === id);
  const under = (n, top) => {
    for (let x = n; x; x = TREE.byId.get(x)?.parent) if (x === top) return true;
    return false;
  };
  const subRows = (id, top, depth) =>
    kids(id).flatMap((t) => [
      box(`ar:${t.id}`, t.name, f.subs.has(t.id) || f.areas.has(top), (g, on) => toggleIn(g.subs, t.id, on), { cls: `d${Math.min(depth, 3)}`, disabled: f.areas.has(top), mod: (g) => g.subs.add(t.id) }),
      ...subRows(t.id, top, depth + 1),
    ]);
  const areaRows = TREE.nodes
    .filter((t) => !t.parent)
    .flatMap((t) => {
      const open = UI.openAreas.has(t.id) || [...f.subs].some((n) => under(n, t.id));
      let more = null;
      if (kids(t.id).length) {
        more = attr(linkBtn(open ? "Hide sub-areas" : "Sub-areas", `${plan ? "p:" : ""}subs:${t.id}`), { "aria-expanded": String(open) });
        more.classList.add("fmore");
        more.addEventListener("click", () => {
          open ? UI.openAreas.delete(t.id) : UI.openAreas.add(t.id);
          UI.focus = more.dataset.k;
          render();
        });
      }
      const setArea = (g, on) => {
        toggleIn(g.areas, t.id, on);
        g.codes = null;
      };
      return [el("div", { className: "frow" }, box(`ar:${t.id}`, SHORT[t.id] || t.name, f.areas.has(t.id), setArea, { mod: (g) => g.areas.add(t.id) }), more), open ? subRows(t.id, t.id, 1) : null];
    });
  const areaNames = [...f.areas].map((a) => SHORT[a] || a).concat([...f.subs].map(nm.node));
  const codesNote = f.codes && f.codes.size && !areaNames.length && f.of ? `${f.of.acronym || f.of.name}'s field` : "";
  const area = fsection("area", "Research area", brief(areaNames) || codesNote, [
    areaRows,
    box("ar:none", "Not yet sorted by area", f.areas.has("none"), (g, on) => toggleIn(g.areas, "none", on), { mod: (g) => g.areas.add("none") }),
  ]);

  const rankWord = (k) => RANKS.find(([x]) => x === k)[1];
  const edSel = attr(el("select", {}, el("option", { value: "", textContent: "Any edition" }), EDITIONS.map((e) => el("option", { value: e, textContent: e, selected: f.edition === e }))), { "data-k": `${plan ? "p:" : ""}rk:edition` });
  edSel.addEventListener("change", () => {
    const g = cloneFilters(f);
    g.edition = edSel.value;
    set(g, edSel.dataset.k);
  });
  const rank = fsection("rank", "CORE rank", [f.rank !== "all" ? rankWord(f.rank) : "", f.edition].filter(Boolean).join(", "), [
    RANKS.map(([k]) => box(`rk:${k}`, rankWord(k), f.rank === k, (g) => (g.rank = k), { radio: "f-rank", mod: (g) => (g.rank = k) })),
    box("rk:legacy", "Also ranks from an old CORE edition", f.legacy, (g, on) => (g.legacy = on), { cls: "sub" }),
    el("label", { className: "fsel sub" }, "Rank edition ", edSel),
  ]);
  const acc = fsection("acc", "Acceptance rate", f.acc ? `${f.acc}% or less` : "", [
    ACCS.map(([n, t]) => box(`ac:${n}`, t, f.acc === n, (g) => (g.acc = n), { radio: "f-acc", mod: (g) => (g.acc = n) })),
    f.acc ? box("ac:unknown", "Also venues that publish no rate", f.accUnknown, (g, on) => (g.accUnknown = on), { cls: "sub" }) : null,
  ]);
  const region = fsection("region", "Location", brief(REGIONS.filter(([k]) => f.regions.has(k)).map(([, t]) => t)), [
    REGIONS.filter(([k]) => k !== "unknown").map(([k, t]) => box(`re:${k}`, t, f.regions.has(k), (g, on) => toggleIn(g.regions, k, on), { mod: (g) => g.regions.add(k) })),
    f.regions.size ? box("re:unknown", "Also where it is not announced yet", f.regionUnknown, (g, on) => (g.regionUnknown = on), { cls: "sub" }) : null,
  ]);
  const kinds = TYPES.filter(([k]) => KIND_SET.has(k) && !(ctx.noWorkshops && k === "workshop" && !f.types.has(k)));
  const kind = plan
    ? null
    : fsection(
        "kind",
        "Kind",
        brief(kinds.filter(([k]) => f.types.has(k)).map(([, t]) => t)),
        kinds.map(([k, t]) => box(`ki:${k}`, ctx.noWorkshops && k === "workshop" ? "Workshops (not on the timeline): untick to see the rest" : t, f.types.has(k), (g, on) => toggleIn(g.types, k, on), { mod: (g) => g.types.add(k) })),
      );

  const wl = active();
  const wn = wl.venues.length + wl.areas.length;
  const moreN = (plan ? [f.sw, f.decided, f.incl] : [f.sw, f.decided, f.within, f.watched, f.incl]).filter(Boolean).length + f.facts.size;
  const other = fsection("other", "More", moreN ? `${moreN} on` : "", [
    box("ot:sw", "Accepts software", f.sw, (g, on) => (g.sw = on), { mod: (g) => (g.sw = true) }),
    box("ot:decided", "Decision date announced", f.decided, (g, on) => (g.decided = on), { mod: (g) => (g.decided = true) }),
    plan ? null : box("ot:watched", `${SHARED.watch ? "Shared" : "My"} watchlist only (${wn})`, f.watched, (g, on) => (g.watched = on), { mod: (g) => (g.watched = true) }),
    box("ot:incl", "Include venues with no area or rank yet", f.incl, (g, on) => (g.incl = on)),
    plan ? null : el("p", { className: "fsub-t", textContent: "Next deadline" }),
    plan ? null : WINDOWS.map(([n, t]) => box(`wi:${n}`, n ? `In the ${t}` : t, f.within === n, (g) => (g.within = n), { radio: "f-within", mod: (g) => (g.within = n) })),
    HAS_FACTS ? el("p", { className: "fsub-t", textContent: "Submitting" }) : null,
    HAS_FACTS ? FACTS.map(([k, t]) => box(`fa:${k}`, t, f.facts.has(k), (g, on) => toggleIn(g.facts, k, on), { mod: (g) => g.facts.add(k) })) : null,
    HAS_FACTS && f.facts.size ? box("fa:unknown", "Also venues where this is unknown", f.factsUnknown, (g, on) => (g.factsUnknown = on), { cls: "sub" }) : null,
  ]);

  const head = el("div", { className: "fside-head" }, el("h2", { id: plan ? "pside-h" : "fside-h", textContent: plan ? "Plan filters" : "Filters" }));
  if (!plan) {
    const skipBtn = linkBtn("Skip to results", "skip");
    skipBtn.classList.add("fskip");
    skipBtn.addEventListener("click", () => document.getElementById("results").focus());
    head.prepend(skipBtn);
    const close = attr(el("button", { type: "button", className: "iconbtn fclose" }, svg("x")), { "aria-label": "Close filters", "data-k": "fclose" });
    close.addEventListener("click", closeSheet);
    head.append(close);
  }
  const n = countOf(ctx, f);
  const show = attr(el("button", { type: "button", className: "btn primary fshow", textContent: `Show ${plural(n, ctx.unit[0], ctx.unit[1])}` }), { "data-k": "fshow" });
  show.addEventListener("click", closeSheet);
  const aside = el(
    "aside",
    { className: `fside${plan ? " inline" : ""}${UI.sheet && !plan ? " sheet" : ""}`, id: plan ? "pside" : "fside", ariaLabel: plan ? "Plan filters" : "Filters" },
    head,
    plan ? null : waysIn(),
    el("div", { className: "fsecs" }, topic, area, rank, acc, region, kind, other),
    plan ? null : el("div", { className: "fside-end" }, show),
  );
  if (UI.sheet && !plan) attr(aside, { role: "dialog", "aria-modal": "true", "aria-labelledby": "fside-h" });
  return aside;
}

function waysIn() {
  const di = attr(el("input", { type: "text", className: "fin", value: UI.desc, placeholder: "e.g. autonomous driving, A or better, Europe, 6 months" }), { "data-k": "desc", "aria-label": "Describe your paper" });
  const run = () => {
    UI.desc = di.value.trim();
    if (!UI.desc) return;
    const { f, got } = describe(UI.desc, { themes: THEMES_D, facts: HAS_FACTS, names: names() });
    f.watched = F.watched;
    UI.descNote = got.length ? "" : "No filter matched those words. Try a topic, a rank (A or better), a region or a time (6 months).";
    setFilters(got.length ? f : F, "desc");
  };
  di.addEventListener("keydown", (e) => e.key === "Enter" && run());
  const go = attr(el("button", { type: "button", className: "btn", textContent: "Apply" }), { "data-k": "desc-go" });
  go.addEventListener("click", run);
  const likeV = BY.get(F.like);
  const li = attr(el("input", { type: "text", className: "fin", value: likeV ? likeV.acronym || likeV.name : "", placeholder: "e.g. ICML", autocomplete: "off" }), { list: "venue-list", "data-k": "like", "aria-label": "Venues like one you know" });
  li.addEventListener("change", () => {
    const q = li.value.trim().toLowerCase();
    const v = V.find((x) => (x.acronym || "").toLowerCase() === q) || V.find((x) => x.name.toLowerCase() === q);
    UI.likeNote = q && !v ? `No venue called “${li.value.trim()}”.` : "";
    const g = cloneFilters(F);
    g.like = v ? v.id : "";
    setFilters(g, "like");
  });
  return el(
    "div",
    { className: "ways" },
    el("label", { className: "way" }, el("span", { className: "way-t", textContent: "Describe your paper" }), el("span", { className: "way-row" }, di, go)),
    UI.descNote ? el("p", { className: "fwarn", textContent: UI.descNote }) : null,
    el("label", { className: "way" }, el("span", { className: "way-t", textContent: "Venues like one you know" }), li),
    UI.likeNote ? el("p", { className: "fwarn", textContent: UI.likeNote }) : null,
  );
}
function openSheet() {
  UI.sheet = true;
  UI.focus = "fclose";
  render();
}
function closeSheet() {
  UI.sheet = false;
  UI.focus = "fopen";
  render();
}

/** The parts of a state in words, with the plan's field-of-research scope when it has one. */
function partsOf(f) {
  const parts = filterParts(f, names());
  if (f.codes && f.codes.size && !f.areas.size && !f.subs.size && f.of) parts.unshift({ k: "codes", text: `in ${f.of.acronym || f.of.name}'s field of research` });
  return parts;
}
const drop = (f, k) => (k === "codes" ? { ...cloneFilters(f), codes: null } : without(f, k));

/** The line above the results: what the list shows, in words, each part removable. */
function summary(f, ctx, set) {
  const parts = partsOf(f);
  const plan = !!ctx.plan;
  const line = el("div", { className: "fsum" });
  if (!plan) {
    const open = attr(el("button", { type: "button", className: "btn fopen" }, svg("sliders-horizontal"), parts.length ? `Filters (${parts.length})` : "Filters"), { "data-k": "fopen", "aria-expanded": String(UI.sheet), "aria-controls": "fside" });
    open.addEventListener("click", openSheet);
    line.append(open);
  }
  const k = (x) => `${plan ? "p:" : ""}${x}`;
  if (!parts.length) line.append(el("span", { className: "fsum-none", textContent: plan ? "No plan filters." : "No filters: showing everything." }));
  else {
    line.append(attr(el("span", { className: "fsum-lab", tabIndex: -1, textContent: "Only venues" }), { "data-k": k("fsum-lab") }));
    for (const p of parts) {
      const b = attr(el("button", { type: "button", className: "achip" }, p.text, svg("x")), { "aria-label": `Remove: ${p.text}`, "data-k": k(`off:${p.k}`) });
      b.addEventListener("click", () => set(drop(f, p.k), k("fsum-lab")));
      line.append(b);
    }
    const c = linkBtn(plan ? "Reset" : "Clear all", k("fsum-end"));
    c.addEventListener("click", () => {
      if (plan) return set(ctx.reset(), k("fsum-lab"));
      UI.desc = "";
      UI.descNote = "";
      UI.likeNote = "";
      set({ ...clearAll(), watched: !!SHARED.watch }, "fopen");
    });
    line.append(c);
  }
  const extra = f.incl ? 0 : countOf(ctx, { ...cloneFilters(f), incl: true }) - countOf(ctx, f);
  if (extra <= 0) return line;
  const b = linkBtn("Include them", k("incl-on"));
  b.addEventListener("click", () => set({ ...cloneFilters(f), incl: true }, k("off:incl")));
  return el("div", {}, line, el("p", { className: "fextra" }, `${extra} more from venues with no area or rank yet. `, b));
}

/** When a list is empty: loosen a filter first, then drop one; the topic is offered last. */
function emptyHelp(f, ctx, set) {
  const fixes = emptyFixes(f, (g) => countOf(ctx, g), names());
  const k = (x) => `${ctx.plan ? "p:" : ""}${x}`;
  return el(
    "div",
    { className: "empty" },
    el("p", { className: "empty-h", textContent: `No ${ctx.unit[1]} ${ctx.what} with these filters.` }),
    el("p", { className: "fhelp", textContent: fixes.length ? "To see some, change one thing:" : "Nothing would show by changing one filter; try Clear all." }),
    fixes.length
      ? el(
          "ul",
          { className: "plain fixes" },
          fixes.map((o) => {
            const b = linkBtn(`${o.text}: ${plural(o.n, ctx.unit[0], ctx.unit[1])}`, k(`fix:${o.k}`));
            b.addEventListener("click", () => set(o.f, k("fsum-lab")));
            return el("li", {}, b);
          }),
        )
      : null,
  );
}

// --- submission plan ---------------------------------------------------------------------

const srcName = (u) => (/ccf-deadlines/.test(u) ? "Source: ccf-deadlines" : /wikicfp/.test(u) ? "Source: WikiCFP" : "Call for papers");
const savePlan = () => {
  S.ppNotes = [];
  store.set("plan", S.pp);
  if (location.hash.startsWith("#plan")) history.replaceState(null, "", `#${encodePlan(S.pp)}`);
};
/** The saved plan with venues, deadlines and decision dates filled in; steps that no longer resolve are dropped. */
function resolved() {
  const notes = [];
  const out = S.pp.steps
    .map((s) => {
      const v = BY.get(s.id);
      const st = v && findStep(v, s.date);
      if (!st) {
        notes.push(`${v ? v.acronym || v.name : s.id}'s ${smart(`${s.date}T12:00:00-12:00`)} deadline is no longer on record, so that step was left out.`);
        return null;
      }
      if (st.moved) notes.push(`${v.acronym || v.name}'s paper deadline moved from ${smart(`${s.date}T12:00:00-12:00`)} to ${smart(st.paper.due)}.`);
      return { ...st, ref: s, decision: s.dec ? { date: s.dec, how: "yours" } : decisionFor(v, st.ed, st.paper, reviewDays(v)) };
    })
    .filter(Boolean);
  if (notes.length) {
    // Say it once, then keep the plan as it now stands.
    S.ppNotes = notes;
    S.pp.steps = out.map((x) => ({ ...x.ref, date: x.paper.due.slice(0, 10) }));
    store.set("plan", S.pp);
  }
  return out;
}
const tierRank = (t) => ["a", "b", "all", "all"][t] || "all"; // one tier below where the plan starts
/** A plan looks in the first venue's areas, one tier below it; a venue not yet sorted by area looks in its CORE field of research. */
function planFilter(v) {
  const f = emptyFilters();
  for (const a of v._areas) f.areas.add(a);
  f.rank = tierRank(v._tier);
  f.codes = v._areas.length ? null : new Set(v.for_codes || []);
  f.of = v;
  return f;
}
/** The plan's own filters last across visits, for the plan they were set on. */
function savePf() {
  const f = S.pf;
  if (!f) return;
  store.set("planfilters", { of: f.of.id, f: toJSON({ ...f, codes: undefined, of: undefined }), codes: f.codes ? [...f.codes].sort() : null });
}
function loadPf(v) {
  const x = store.get("planfilters", null);
  if (!x || x.of !== v.id) return null;
  const f = fromJSON(x.f, { areas: KNOWN.areas, themes: new Set(THEMES_D.map((t) => t.id)), venues: KNOWN.venues });
  f.codes = Array.isArray(x.codes) ? new Set(x.codes) : null;
  f.of = v;
  return f;
}
const codesMode = (f) => !!(f.codes && f.codes.size && !f.areas.size && !f.subs.size);
const planKeep = (f) => (v) =>
  v.type !== "workshop" && (codesMode(f) ? passes(v, f, { skip: "areas", byId: BY, now: NOW() }) && (v.for_codes || []).some((c) => f.codes.has(c)) : passes(v, f, { byId: BY, now: NOW() }));
function startPlan(v, st) {
  S.pp = { steps: [{ id: v.id, date: st.paper.due.slice(0, 10), dec: null }], revise: S.pp.revise || 14 };
  S.pf = planFilter(v);
  S.ppMore = false;
  S.ppText = null;
  savePlan();
}
const setPf = (g, focus) => {
  S.pf = g;
  savePf();
  UI.focus = focus;
  UI.announce = true;
  render();
};

/** Search score: exact acronym, then acronym prefix, then a word in the name starting with it. */
function score(v, q) {
  const acr = (v.acronym || "").toLowerCase();
  const name = v.name.toLowerCase();
  if (acr === q) return 0;
  if (acr.startsWith(q)) return 1;
  if (new RegExp(`\\b${q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(name)) return 2;
  return name.includes(q) || acr.includes(q) ? 3 : 9;
}

function planPicker(now) {
  const q = S.ppQ.trim().toLowerCase();
  const input = attr(el("input", { type: "search", value: S.ppQ, placeholder: "Venue name or acronym, e.g. ICML", autocomplete: "off" }), { "data-k": "pp-q", "aria-label": "Where are you submitting first?" });
  input.addEventListener("input", () => {
    S.ppQ = input.value;
    UI.focus = "pp-q";
    render();
    const i = document.querySelector('[data-k="pp-q"]');
    if (i) i.setSelectionRange(i.value.length, i.value.length);
  });
  const pool = q
    ? V.filter((v) => score(v, q) < 9)
        .sort((a, b) => score(a, q) - score(b, q) || a._tier - b._tier || a.id.localeCompare(b.id))
        .slice(0, 8)
    : MINE.watch.venues
        .map((id) => BY.get(id))
        .filter(Boolean)
        .slice(0, 8);
  const opts = pool.map((v) => {
    const btns = [];
    const p = pending(v, now, RECENT);
    if (p) {
      const st = paperSteps(v)
        .filter((s) => s.ed === p.ed && s.ms < p.ms)
        .at(-1);
      if (st) btns.push(["Already submitted", `decision ${smart(p.n.due)}`, st]);
    }
    for (const st of paperSteps(v, now).slice(0, 2)) btns.push([`Paper ${smart(st.paper.due)}`, `${showTrack(track(st.paper)) ? track(st.paper) : ""}${st.paper.estimated ? " est." : ""}`, st]);
    return el(
      "li",
      { className: "pick-v" },
      el("span", { className: "who" }, el("b", { textContent: v.acronym || v.name }), pill(v), v.acronym ? el("span", { className: "full", textContent: v.name }) : null),
      el(
        "span",
        { className: "pick-opts" },
        btns.length
          ? btns.map(([a, b, st]) => {
              const x = attr(el("button", { type: "button", className: "btn" }, a, b ? el("span", { className: "muted", textContent: b }) : null), { "data-k": `pp-start:${v.id}:${st.paper.due}` });
              x.addEventListener("click", () => {
                startPlan(v, st);
                S.ppQ = "";
                UI.focus = "pp-step:0";
                render();
              });
              return x;
            })
          : el("span", { className: "muted", textContent: "No dates on record" }),
      ),
    );
  });
  return el(
    "section",
    { className: "plan-start" },
    el("h2", { textContent: "Where are you submitting first?" }),
    input,
    !q && !pool.length ? el("p", { className: "note", textContent: "Type a venue. Venues you follow appear here before you type." }) : null,
    q && !pool.length ? el("p", { className: "note", textContent: `No venue matches “${S.ppQ.trim()}”.` }) : null,
    !q && pool.length ? el("p", { className: "note", textContent: "Venues you follow:" }) : null,
    el("ul", { className: "plain picks" }, opts),
  );
}

function exportBar(steps) {
  const dl = (name, type, text) => {
    const a = el("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
    document.body.append(a);
    a.click();
    a.remove();
  };
  const copy = async (text, whatTxt) => {
    try {
      await navigator.clipboard.writeText(text);
      S.ppMsg = `${whatTxt} copied.`;
      S.ppText = null;
    } catch {
      S.ppText = text;
      S.ppMsg = "Copying is blocked here: select the text below and copy it.";
    }
    UI.focus = "pp-msg";
    render();
  };
  const md = toMarkdown(steps, S.pp.revise);
  const b = (label, ic, fn, k) => {
    const x = attr(el("button", { type: "button", className: "btn" }, svg(ic), label), { "data-k": k });
    x.addEventListener("click", fn);
    return x;
  };
  const link = `${location.href.split("#")[0]}#${encodePlan(S.pp)}`;
  return el(
    "section",
    { className: "export" },
    el("h2", { textContent: "Take the plan with you" }),
    el(
      "div",
      { className: "actions" },
      b("Add to calendar (.ics)", "calendar", () => dl("submission-plan.ics", "text/calendar", toICS(steps, NOW(), NOW())), "pp-ics"),
      b("Download as Markdown", "download", () => dl("submission-plan.md", "text/markdown", md), "pp-md"),
      b("Copy as text", "copy", () => copy(md, "Plan"), "pp-copy"),
      b("Copy link", "link", () => copy(link, "Link"), "pp-link"),
      b("Print", "printer", () => window.print(), "pp-print"),
    ),
    el("p", { className: "note", textContent: "The calendar file puts each deadline still ahead at its exact time, shown in your calendar's zone, with a reminder a week before, and each decision as an all-day event. The link holds the whole plan, so anyone who opens it sees the same steps." }),
    S.ppMsg ? attr(el("p", { className: "note ok", role: "status", tabIndex: -1, textContent: S.ppMsg }), { "data-k": "pp-msg" }) : null,
    S.ppText ? el("textarea", { className: "copytext", readOnly: true, rows: 8, value: S.ppText, onfocus: (e) => e.target.select(), ariaLabel: "The plan as text" }) : null,
  );
}

function viewPlan() {
  const now = NOW();
  const steps = resolved();
  const out = [el("h1", { className: "vhead", textContent: "Submission plan" })];
  if (S.incoming) {
    const inc = S.incoming;
    const nms = inc.steps
      .map((x) => {
        const v = BY.get(x.id);
        return v ? v.acronym || v.name : x.id;
      })
      .join(" → ");
    const take = attr(el("button", { type: "button", className: "btn" }, inc.from ? `Start a new plan from ${nms}` : "Replace my plan with it"), { "data-k": "pp-take" });
    take.addEventListener("click", () => {
      if (inc.from) {
        const v = inc.from;
        S.incoming = null;
        startPlan(v, findStep(v, inc.steps[0].date));
      } else {
        S.pp = { steps: inc.steps, revise: inc.revise };
        S.pf = null;
        S.incoming = null;
        savePlan();
      }
      UI.focus = "pp-step:0";
      render();
    });
    const keepB = attr(el("button", { type: "button", className: "linkbtn", textContent: "Keep mine" }), { "data-k": "pp-keep" });
    keepB.addEventListener("click", () => {
      S.incoming = null;
      savePlan();
      UI.focus = "pp-step:0";
      render();
    });
    out.push(
      el(
        "p",
        { className: "banner incoming", role: "status" },
        svg("route"),
        inc.from ? `You already have a plan. Replace it with a new one starting at ${nms}?` : `This link holds a different plan: ${nms}. Your own plan is shown below until you choose.`,
        el("span", { className: "grow" }),
        take,
        keepB,
      ),
    );
  }
  for (const n of S.ppNotes || []) out.push(el("p", { className: "banner incoming", role: "status" }, svg("alert-triangle"), n));
  out.push(el("p", { className: "lede", textContent: "Start with where you are submitting. For each step the plan lists where the paper could go next if it is rejected: deadlines after the decision, with time to revise." }));
  if (!steps.length) {
    out.push(planPicker(now));
    return out;
  }
  if (!S.pf || S.pf.of !== steps[0].v) S.pf = loadPf(steps[0].v) || planFilter(steps[0].v);

  const revM = menu("revise", `${S.pp.revise / 7} ${S.pp.revise === 7 ? "week" : "weeks"}`, () =>
    [7, 14, 21, 28].map((d) =>
      choice("revise", `${d / 7} ${d === 7 ? "week" : "weeks"}`, S.pp.revise === d, () => {
        S.pp.revise = d;
        savePlan();
      }),
    ),
  );
  const restart = linkBtn("Start over", "pp-restart");
  restart.addEventListener("click", () => {
    S.pp = { steps: [], revise: S.pp.revise };
    S.pf = null;
    S.ppMsg = "";
    S.ppText = null;
    savePlan();
    UI.focus = "pp-q";
    render();
  });
  out.push(el("div", { className: "sentence-row" }, el("p", { className: "sentence" }, `${plural(steps.length, "step", "steps")}, allowing `, revM, " to revise after each decision"), restart));

  // The whole plan on one month axis.
  const first = steps[0].abstract || steps[0].paper;
  const last = steps.at(-1).decision.date;
  const [fy, fm] = first.due.slice(0, 7).split("-").map(Number);
  const [ly, lm] = last.split("-").map(Number);
  const months = Math.max(4, (ly - fy) * 12 + lm - fm + 2);
  out.push(
    gantt(
      steps.map((s, i) => ({
        label: [el("span", { className: "stepn", textContent: String(i + 1) }), el("span", { className: "acr" }, vlink(s.v)), el("span", { className: "g-yr", textContent: String(s.ed.year) })],
        marks: [s.abstract ? markOf(s.abstract, "abstract") : null, markOf(s.paper, "paper"), decisionMark(s.decision)].filter(Boolean),
      })),
      { from: iso(fy, fm, 1), months, caption: "The plan's deadlines and decisions" },
    ),
  );

  const ol = el("ol", { className: "steps" });
  steps.forEach((s, i) => {
    if (i) {
      const g = gapCheck(steps[i - 1].decision.date, s, S.pp.revise);
      ol.append(el("li", { className: `gap ${g.level}` }, svg(g.level === "ok" ? "corner-down-right" : "alert-triangle"), `If rejected: ${g.text}`));
    }
    const name = `${s.v.acronym || s.v.name} ${s.ed.year}`;
    const passed = s.ms < now;
    const dec = attr(el("input", { type: "date", value: s.decision.date }), { "aria-label": `Decision date for ${name}`, "data-k": `pp-dec:${i}` });
    dec.addEventListener("change", () => {
      if (!dec.value) return;
      S.pp.steps[i].dec = dec.value;
      savePlan();
      UI.focus = `pp-dec:${i}`;
      render();
    });
    let undo = null;
    if (s.ref.dec) {
      undo = linkBtn("Use the venue's date", `pp-undo:${i}`);
      undo.addEventListener("click", () => {
        S.pp.steps[i].dec = null;
        savePlan();
        UI.focus = `pp-dec:${i}`;
        render();
      });
    }
    const rm = attr(linkBtn("Remove", `pp-rm:${i}`), { "aria-label": `Remove ${name} from the plan` });
    rm.addEventListener("click", () => {
      S.pp.steps.splice(i, 1);
      if (!S.pp.steps.length) S.pf = null;
      UI.focus = S.pp.steps.length ? (S.pp.steps[i] ? `pp-step:${i}` : "pp-next") : "pp-q";
      savePlan();
      render();
    });
    const t = showTrack(track(s.paper)) ? ` · ${track(s.paper)}` : "";
    const src = s.paper.source_url || s.ed.source_url;
    ol.append(
      el(
        "li",
        { className: "step" },
        el(
          "div",
          { className: "step-h" },
          el("span", { className: "stepn", textContent: String(i + 1) }),
          attr(el("h2", { tabIndex: -1 }, vlink(s.v), ` ${s.ed.year}`), { "data-k": `pp-step:${i}` }),
          pill(s.v),
          s.v._acc ? el("span", { className: "muted", textContent: `${Math.round(100 * s.v._acc.rate)}% accepted in ${s.v._acc.year}` }) : null,
          el("span", { className: "grow" }),
          rm,
        ),
        el(
          "dl",
          { className: "facts" },
          s.abstract ? [el("dt", { textContent: "Abstract" }), el("dd", {}, `${dmy(s.abstract.due)}${s.abstract.estimated ? " est." : ""}`, zoneTag(s.abstract) ? el("span", { className: "zone", textContent: zoneTag(s.abstract) }) : null)] : null,
          el("dt", { textContent: "Paper" }),
          el("dd", {}, `${dmy(s.paper.due)}${s.paper.estimated ? " est." : ""}${t}`, zoneTag(s.paper) ? el("span", { className: "zone", textContent: zoneTag(s.paper) }) : null, passed ? el("span", { className: "muted", textContent: " submitted" }) : left(s.ms, now)),
          el("dt", { textContent: "Decision" }),
          el("dd", {}, dec, el("span", { className: `how ${s.decision.how}`, textContent: HOW[s.decision.how] + (s.decision.how === "typical" ? `, ${s.decision.days} days over ${plural(s.decision.n, "edition", "editions")}` : "") }), undo),
          el("dt", { textContent: "Source" }),
          el("dd", {}, src ? el("a", { href: src, rel: "noopener noreferrer", textContent: srcName(src) }) : "—"),
        ),
      ),
    );
  });
  out.push(ol);

  // Where next, after the last decision.
  const lastS = steps.at(-1);
  const f = S.pf;
  if (steps.length < 6) {
    const winM = menu("win", { 60: "2 months", 120: "4 months", 240: "8 months" }[S.ppWin], () =>
      [
        [60, "2 months"],
        [120, "4 months"],
        [240, "8 months"],
      ].map(([d, txt]) =>
        choice("win", txt, S.ppWin === d, () => {
          S.ppWin = d;
          S.ppMore = false;
        }),
      ),
    );
    const base = { revise: S.pp.revise, window: S.ppWin, estimated: S.est, exclude: new Set(steps.map((s) => s.v.id)) };
    const cs = candidates(V, lastS.decision.date, { ...base, keep: planKeep(f) });
    const reach = new Set(candidates(V, lastS.decision.date, { ...base, keep: (v) => v.type !== "workshop" }).map((c) => c.v));
    const pctx = {
      test: (v, g) => planKeep(g)(v),
      weight: (v) => (reach.has(v) ? 1 : 0),
      unit: ["deadline", "deadlines"],
      what: "in this window",
      plan: true,
      reset: () => planFilter(steps[0].v),
    };
    const fv = steps[0].v;
    const fname = fv.acronym || fv.name;
    const scope = fv._areas.length ? `${fname}'s ${fv._areas.length === 1 ? "area" : "areas"} (${fv._areas.map((a) => SHORT[a] || a).join(", ")})` : `${fname}'s field of research`;
    if (S.ppSort === "rank") cs.sort((a, b) => a.v._tier - b.v._tier || a.ms - b.ms);
    const sortM = menu("ppsort", S.ppSort === "rank" ? "highest rank first" : "soonest first", () =>
      [
        ["date", "Soonest first"],
        ["rank", "Highest rank first"],
      ].map(([k, txt]) =>
        choice("ppsort", txt, S.ppSort === k, () => {
          S.ppSort = k;
        }),
      ),
    );
    const show = S.ppMore ? cs : cs.slice(0, 8);
    const rows = show.map((c) => {
      const add = attr(el("button", { type: "button", className: "btn small" }, svg("plus"), "Add"), { "aria-label": `Add ${c.v.acronym || c.v.name} ${c.ed.year} as step ${steps.length + 1}`, "data-k": `pp-add:${c.v.id}` });
      add.addEventListener("click", () => {
        S.pp.steps.push({ id: c.v.id, date: c.paper.due.slice(0, 10), dec: null });
        S.ppMore = false;
        savePlan();
        UI.focus = "pp-next";
        render();
      });
      return el(
        "li",
        { className: "dl cand" },
        el("span", { className: "date plain" }, el("b", { textContent: dm(c.paper.due) })),
        el("span", { className: "who" }, el("span", { className: "acr" }, vlink(c.v)), pill(c.v)),
        el(
          "span",
          { className: "what" },
          c.abstract ? `Abstract ${dm(c.abstract.due)}` : "",
          c.paper.estimated ? el("span", { className: "est", textContent: c.abstract ? "est." : "Estimated date" }) : null,
          c.early ? el("span", { className: "warn-t", textContent: "abstract before decision" }) : null,
          el("span", { className: c.tight ? "warn-t" : "muted", textContent: `${plural(c.gap, "day", "days")} after decision${c.tight ? ": tight" : ""}` }),
          c.v._acc ? el("span", { className: "muted", textContent: `${Math.round(100 * c.v._acc.rate)}% accepted` }) : null,
        ),
        add,
      );
    });
    const planf = el(
      "details",
      { className: "planf", open: S.planfOpen },
      el("summary", {}, el("b", { textContent: "Plan filters" }), el("span", { className: "ps", textContent: ` · ${partsOf(f).map((p) => p.text).join(" · ") || "none"}` })),
      el("p", { className: "fhelp", textContent: `These belong to this plan only and start from ${scope} at ${RANKS.find(([k]) => k === tierRank(fv._tier))[1]}. Your main filters are not used here.` }),
      summary(f, pctx, setPf),
      renderSide(f, pctx, setPf),
    );
    planf.addEventListener("toggle", () => {
      if (planf.isConnected) S.planfOpen = planf.open;
    });
    const more = S.ppMore || cs.length <= show.length ? null : attr(el("button", { type: "button", className: "btn", textContent: `Show all ${cs.length}` }), { "data-k": "pp-more" });
    if (more)
      more.addEventListener("click", () => {
        S.ppMore = true;
        render();
      });
    out.push(
      el(
        "section",
        { className: "next" },
        attr(el("h2", { tabIndex: -1, textContent: `If ${lastS.v.acronym || lastS.v.name} says no: step ${steps.length + 1}` }), { "data-k": "pp-next" }),
        el("p", { className: "sentence small" }, el("b", { textContent: String(cs.length) }), ` ${cs.length === 1 ? "deadline" : "deadlines"} within `, winM, ` of the decision on ${smart(`${lastS.decision.date}T12:00:00-12:00`)}, `, sortM),
        planf,
        cs.length ? el("ul", { className: "list" }, rows) : emptyHelp(f, pctx, setPf),
        more ? el("p", { className: "more" }, more) : null,
      ),
    );
  }
  out.push(exportBar(steps));
  return out;
}

// --- venues -----------------------------------------------------------------------------

function viewVenues() {
  const now = NOW();
  const f = F;
  const q = S.q.trim().toLowerCase();
  let vs = q ? V.filter((v) => score(v, q) < 9) : V.filter((v) => testMain(v, f));
  const nd = new Map(vs.map((v) => [v, nextDue(v, now)]));
  const sort = S.sort || (f.areas.size ? "next" : "rank");
  const by = {
    rank: (a, b) => a._tier - b._tier || (a.acronym || a.name).localeCompare(b.acronym || b.name),
    name: (a, b) => (a.acronym || a.name).localeCompare(b.acronym || b.name),
    next: (a, b) => (nd.get(a) ? nd.get(a).ms : Infinity) - (nd.get(b) ? nd.get(b).ms : Infinity) || a._tier - b._tier || a.id.localeCompare(b.id),
    acc: (a, b) => (a._acc ? a._acc.rate : 9) - (b._acc ? b._acc.rate : 9) || a.id.localeCompare(b.id),
  }[sort];
  vs = q ? vs.sort((a, b) => score(a, q) - score(b, q) || by(a, b)) : vs.sort(by);
  const cmp = attr(el("button", { type: "button", className: "btn" }, svg("columns-2"), S.comparing ? "Done comparing" : "Compare venues"), { "data-k": "compare" });
  cmp.addEventListener("click", () => {
    S.comparing = !S.comparing;
    if (!S.comparing) S.picked.clear();
    UI.focus = "compare";
    render();
  });
  const th = (k, t, cls = "") => {
    const b = attr(el("button", { type: "button", textContent: t + (sort === k ? " ↓" : "") }), { "data-k": `sort:${k}` });
    b.addEventListener("click", () => {
      S.sort = k;
      UI.focus = b.dataset.k;
      render();
    });
    return attr(el("th", { className: cls, scope: "col" }, b), sort === k ? { "aria-sort": "descending" } : {});
  };
  const shown = S.all ? vs : vs.slice(0, 50);
  const body = shown.map((v) => {
    const a = v._acc;
    let cb = null;
    if (S.comparing) {
      cb = el("input", { type: "checkbox", checked: S.picked.has(v.id), ariaLabel: `Pick ${v.acronym || v.name}` });
      cb.addEventListener("change", () => {
        if (cb.checked) {
          if (S.picked.size < COMPARE_MAX) S.picked.add(v.id);
        } else S.picked.delete(v.id);
        cb.checked = S.picked.has(v.id);
        tray();
      });
    }
    const n = nd.get(v);
    return el(
      "tr",
      {},
      S.comparing ? el("td", { className: "cb" }, cb) : null,
      el("td", { className: "vn" }, el("b", {}, vlink(v)), v.acronym ? el("span", { className: "full", textContent: v.name }) : null),
      el("td", {}, pill(v)),
      el("td", { className: "num", textContent: a ? `${Math.round(100 * a.rate)}%` : "", title: a ? `${rateText(a)} in ${a.year}` : "" }),
      el("td", { className: "num", textContent: n ? smart(n.d.due) + (n.d.estimated ? " est." : "") : "" }),
    );
  });
  const clearQ = linkBtn("Clear search", "clear-q");
  clearQ.addEventListener("click", () => {
    S.q = "";
    $("q").value = "";
    render();
  });
  const vctx = { test: testMain, weight: () => 1, unit: ["venue", "venues"], what: "in the tracker" };
  if (!q) setSide(f, vctx, vs.length);
  else UI.live = plural(vs.length, "venue", "venues");
  const sentence = q
    ? el("p", { className: "sentence" }, el("b", { textContent: String(vs.length) }), ` ${vs.length === 1 ? "venue matches" : "venues match"} “${S.q.trim()}” `, el("span", { className: "aside" }, "in every area and rank"), " ", clearQ)
    : el("p", { className: "sentence" }, el("b", { textContent: String(vs.length) }), ` ${vs.length === 1 ? "venue" : "venues"}`);
  const out = [
    el("h1", { className: "vh", textContent: "Venues" }),
    q ? null : sharedBanner(),
    el("div", { className: "sentence-row" }, sentence, cmp),
    q ? null : summary(f, vctx, setFilters),
    !q && !vs.length ? emptyHelp(f, vctx, setFilters) : null,
    S.comparing ? el("p", { className: "lab", textContent: `Tick two to ${COMPARE_MAX} venues, then press Compare at the bottom.` }) : null,
    el(
      "div",
      { className: "scroll" },
      el(
        "table",
        { className: "venues" },
        el("caption", { className: "vh", textContent: "Venues, with CORE rank, latest acceptance rate and next deadline" }),
        el("thead", {}, el("tr", {}, S.comparing ? el("th", {}, vh("Pick")) : null, th("name", "Venue"), th("rank", "Rank"), th("acc", "Accepted", "num"), th("next", "Next deadline", "num"))),
        el("tbody", {}, body),
      ),
    ),
  ];
  if (!S.all && vs.length > shown.length) {
    const b = attr(el("button", { type: "button", className: "btn", textContent: `Show all ${vs.length}` }), { "data-k": "all" });
    b.addEventListener("click", () => {
      S.all = true;
      render();
    });
    out.push(el("p", { className: "more" }, b));
  }
  if (!q) out.push(feedLine());
  return out;
}
function tray() {
  const n = S.picked.size;
  $("tray").hidden = !S.comparing || !n;
  $("tray-text").textContent = n < 2 ? "Pick one more" : `${n} picked`;
  $("tray-go").href = `#compare-${[...S.picked].join("--")}`;
  $("tray-go").hidden = n < 2;
}

// --- compare ----------------------------------------------------------------------------

function viewCompare(ids) {
  const now = NOW();
  const vs = [...new Set(ids)]
    .map((id) => BY.get(id))
    .filter(Boolean)
    .slice(0, COMPARE_MAX);
  const kind = (d) => (d.kind === "abstract" ? "Abstract" : "Paper");
  const facts = [
    ["Rank", (v) => pill(v, true)],
    [
      "Next deadline",
      (v) => {
        const n = nextDue(v, now);
        const u = usualMonth(v);
        return n ? `${kind(n.d)} ${dmy(n.d.due)}${n.d.estimated ? " (est.)" : ""}${u && u.of >= 2 ? ` · usually ${MONTHS[u.month - 1]}` : ""}` : "—";
      },
    ],
    [
      "Decision",
      (v) => {
        const p = pending(v, now);
        if (p) return `${smart(p.n.due)}, pending for ${p.ed.year}`;
        const n = nextDue(v, now);
        const no = n && (n.ed.deadlines || []).find((d) => d.kind === "notification");
        return no ? `${dmy(no.due)}${no.estimated ? " (est.)" : ""}, for ${n.ed.year}` : "—";
      },
    ],
    ["Accepted", (v) => (v._acc ? `${Math.round(100 * v._acc.rate)}% in ${v._acc.year}` : "—")],
    [
      "Next edition",
      (v) => {
        const e = nextEdition(v, now);
        return e && e.location ? `${shortPlace(e.location)} (${e.year})` : "—";
      },
    ],
    ["Accepts software", (v) => (v._sw ? "Yes" : "—")],
    ["Areas", (v) => v._areas.map((x) => SHORT[x] || x).join(", ") || "Not sorted yet"],
  ];
  return [
    el("a", { className: "back", href: "#venues" }, svg("arrow-left"), "Venues"),
    el("h1", { className: "vhead", textContent: `Comparing ${plural(vs.length, "venue", "venues")}` }),
    el(
      "div",
      { className: "scroll" },
      el(
        "table",
        { className: "compare" },
        el("caption", { className: "vh", textContent: "Venues side by side" }),
        el("thead", {}, el("tr", {}, el("td", {}), vs.map((v) => el("th", { scope: "col" }, vlink(v))))),
        el("tbody", {}, facts.map(([k, fn]) => el("tr", {}, el("th", { scope: "row", className: "muted", textContent: k }), vs.map((v) => el("td", {}, fn(v)))))),
      ),
    ),
  ];
}

// --- venue page -------------------------------------------------------------------------

/** "Submitting": page limit, double-blind, rebuttal, preprints, open access, each with its source (card #24), and a journal's own facts (card #15). */
function submitting(v) {
  const rows = submissionFacts(v, data.generated.slice(0, 10));
  const known = rows.filter((r) => r.value !== null);
  const j = v.journal;
  if (!known.length && !j) return null;
  const dd = (text, src, title) => el("dd", {}, el("span", { className: text === "Unknown" ? "muted" : "" }, text), src ? [" ", attr(ext(src, "source"), { title })] : null);
  return el(
    "section",
    { className: "part" },
    el("h2", { textContent: "Submitting" }),
    el(
      "dl",
      { className: "facts sub-facts" },
      j ? [el("dt", { textContent: "Submission" }), dd(j.rolling ? "Rolling, at any time" : "By issue", j.source_url, `As the journal states it, checked ${j.verified}`)] : null,
      j && j.first_decision_weeks ? [el("dt", { textContent: "First decision" }), dd(`about ${j.first_decision_weeks} weeks`, j.source_url, `As the journal states it, checked ${j.verified}`)] : null,
      rows.map((r) => [el("dt", { textContent: r.label }), dd(r.text, r.source_url, r.source_url ? `${r.year} edition, checked ${r.verified}${r.basis === "rules" ? "" : ` (${r.basis})`}` : "")]),
    ),
    el("p", { className: "note", textContent: "Unknown means the call for papers has not been read for it yet; it is not a no." }),
  );
}

function viewVenue(v) {
  const now = NOW();
  const n = nextDue(v, now);
  const p = pending(v, now);
  const a = v._acc;
  const series = acceptanceSeries(v);
  const ne = n ? n.ed : nextEdition(v, now);
  const host = v.parent && BY.get(v.parent);
  const tile = (k, val, sub, extra) => el("div", { className: "key" }, el("div", { className: "k", textContent: k }), el("div", { className: "v" }, val, extra || null), el("div", { className: "d", textContent: sub }));
  const site = websiteOf(v);
  const actions = [star(v, true), site ? el("a", { className: "btn", href: site, rel: "noopener noreferrer" }, svg("globe"), "Website") : null];
  const ics = feedFor("venues", v.id, FEEDS);
  if (ics) actions.push(el("a", { className: "btn", href: ics, title: `All of ${v.acronym || v.name}'s deadlines as a calendar feed (.ics)` }, svg("calendar-plus"), "Add to calendar"));
  const pr = pending(v, now, RECENT);
  if (v.type !== "journal" && (pr || n)) actions.push(el("a", { className: "btn", href: `#plan-${v.id}` }, svg("route"), pr ? "Rejected? Plan what's next" : "Plan a submission route"));
  const cmp = attr(el("button", { type: "button", className: "btn" }, svg("columns-2"), "Compare with…"), { "data-k": "vp-compare" });
  cmp.addEventListener("click", () => {
    S.comparing = true;
    S.picked = new Set([v.id]);
    location.hash = "#venues";
  });
  actions.push(cmp);
  const meta = [{ conference: "Conference", journal: "Journal", workshop: "Workshop" }[v.type] || v.type, v._areas.map((x) => SHORT[x] || x).join(", "), ne && ne.location ? `${ne.year} in ${shortPlace(ne.location)}` : ""].filter(Boolean).join(" · ");
  const out = [
    el(
      "a",
      {
        className: "back",
        href: "#deadlines",
        onclick: (e) => {
          if (history.length > 1) {
            e.preventDefault();
            history.back();
          }
        },
      },
      svg("arrow-left"),
      "Back",
    ),
    el(
      "div",
      { className: "vhead" },
      el("h1", { textContent: v.acronym || v.name }),
      v.acronym ? el("p", { className: "full", textContent: v.name }) : null,
      el(
        "p",
        { className: "meta" },
        v.type === "workshop" && !v._rank ? null : pill(v, true),
        el("span", { textContent: meta }),
        host ? el("span", {}, "Part of ", vlink(host), v.editions && v.editions.length ? ` ${Math.max(...v.editions.map((e) => e.year))}` : "") : null,
        v._sw ? el("span", { className: "pill sw", textContent: "Accepts software" }) : null,
      ),
      el("div", { className: "actions" }, actions),
    ),
  ];
  const tiles = [];
  if (n) {
    const t = showTrack(track(n.d)) ? `, ${track(n.d)}` : "";
    tiles.push(tile(`Next ${n.d.kind} deadline${t}`, plural(Math.floor((n.ms - now) / DAY), "day", "days"), `${dmy(n.d.due)}${isAoE(n.d.due) ? " AoE" : ` ${zoneTag(n.d)}`}${n.d.estimated ? ", estimated" : ""}`));
  }
  if (p) tiles.push(tile(`Decision for ${v.acronym ? `${v.acronym} ` : ""}${p.ed.year}${p.track ? `, ${p.track}` : ""}`, smart(p.n.due), `${p.weeks} weeks after the paper deadline${p.n.estimated ? ", estimated" : ""}`));
  if (a) {
    const sp = series.length >= 2 ? el("span", { className: "spark" }) : null;
    if (sp) sp.innerHTML = sparkline(series, { width: 64, height: 20 });
    tiles.push(tile("Accepted", `${(100 * a.rate).toFixed(1)}%`, `${a.accepted.toLocaleString("en-US")} of ${a.submitted.toLocaleString("en-US")} in ${a.year}${series.length >= 2 ? `; ${series[0].year} to ${series.at(-1).year} shown` : ""}`, sp));
  }
  if (tiles.length) out.push(el("div", { className: "keys" }, tiles));
  const parts = [];
  const sub = submitting(v);
  if (sub) parts.push(sub);
  if ((v.tracks || []).length)
    parts.push(
      el(
        "section",
        { className: "part" },
        el("h2", { textContent: "Tracks" }),
        el(
          "ul",
          { className: "plain" },
          v.tracks.map((t) => el("li", {}, el("a", { href: t.url || t.source_url, rel: "noopener noreferrer", textContent: t.name || t.kind }), el("span", { className: "muted", textContent: t.kind.replace(/-/g, " ") }), t.accepts_software ? el("span", { className: "pill sw", textContent: "software can be the contribution" }) : null)),
        ),
      ),
    );
  const sis = (v.special_issues || []).filter((s) => Date.parse(s.due) > now).sort((x, y) => Date.parse(x.due) - Date.parse(y.due));
  if (sis.length) parts.push(el("section", { className: "part" }, el("h2", { textContent: "Special issues open" }), el("ul", { className: "plain" }, sis.map((s) => el("li", {}, el("b", { textContent: smart(s.due) }), s.url || s.source_url ? ext(s.url || s.source_url, s.title) : s.title, left(Date.parse(s.due), now))))));
  const eds = editionRows(v).filter((e) => e.dates.length || e.acceptance || e.location);
  if (eds.length) {
    const cell = (x) => (x ? `${dmy(x.due)}${x.estimated ? " est." : ""}` : "");
    const last = (e, k) => e.dates.filter((x) => x.kind === k).at(-1);
    const cols = [
      ["Year", (e) => String(e.year), "", (e) => ext(e.url || e.source_url, String(e.year))],
      ["Place", (e) => (e.location ? shortPlace(e.location) : "")],
      ["Paper", (e) => cell(last(e, "paper"))],
      ["Decision", (e) => cell(last(e, "notification"))],
      ["Accepted", (e) => (e.acceptance ? `${(100 * e.acceptance.rate).toFixed(1)}%` : ""), "num", (e) => (e.acceptance ? attr(ext(e.acceptance.source_url, `${(100 * e.acceptance.rate).toFixed(1)}%`), { title: `${rateText(e.acceptance)}; via ${e.acceptance.via_url}` }) : "")],
    ].filter(([, fn], i) => i === 0 || eds.some((e) => fn(e)));
    const tbl = (rows, cap) =>
      el(
        "div",
        { className: "scroll" },
        el(
          "table",
          {},
          el("caption", { className: "vh", textContent: cap }),
          el("thead", {}, el("tr", {}, cols.map(([t, , c]) => el("th", { scope: "col", textContent: t, className: c || "" })))),
          el("tbody", {}, rows.map((e) => el("tr", {}, cols.map(([, fn, c, node]) => el("td", { className: c || "" }, node ? node(e) : fn(e)))))),
        ),
      );
    const sec = el("section", { className: "part" }, el("h2", { textContent: "Editions" }), tbl(eds.slice(0, 3), "Latest three editions; dates as announced"));
    if (eds.length > 3) sec.append(el("details", {}, el("summary", { textContent: `All ${eds.length} editions` }), tbl(eds.slice(3), "Earlier editions")));
    const checked = (v.editions || [])
      .map((e) => e.verified)
      .filter(Boolean)
      .sort()
      .at(-1);
    if (checked) sec.append(el("p", { className: "note", textContent: `Dates checked ${dmy(`${checked}T00:00:00Z`)}. A year links to the page its dates were read from; a rate links to where it was published.` }));
    parts.push(sec);
  }
  const ws = V.filter((w) => w.parent === v.id)
    .map((w) => ({ w, it: items(now, now + 400 * DAY, (x) => x === w)[0] }))
    .sort((x, y) => (x.it ? x.it.ms : Infinity) - (y.it ? y.it.ms : Infinity) || x.w.id.localeCompare(y.w.id));
  if (ws.length) {
    const dated = ws.filter((x) => x.it);
    const span = dated.length ? `, due ${dm(dated[0].it.first.due)}${dm(dated.at(-1).it.first.due) !== dm(dated[0].it.first.due) ? ` to ${dm(dated.at(-1).it.first.due)}` : ""}` : "";
    parts.push(
      el(
        "section",
        { className: "part" },
        el(
          "details",
          { className: "ws" },
          el("summary", {}, el("h2", { textContent: `${ws.length} workshops${span}` })),
          el(
            "ul",
            { className: "list" },
            ws.flatMap(({ w, it }) => (it ? row(it, now, el("b", { textContent: dm(it.first.due) })) : [el("li", { className: "dl" }, el("span"), el("span", { className: "who" }, vlink(w)), el("span", { className: "what muted", textContent: "No date yet" }), el("span"), star(w))])),
          ),
        ),
      ),
    );
  }
  if (!tiles.length && !parts.length) out.push(el("p", { className: "empty", textContent: "No dates or figures are on record for this venue yet." }));
  out.push(...parts);
  return out;
}

// --- about ------------------------------------------------------------------------------

function viewAbout() {
  const at = data.attribution;
  const c = at.core;
  const li = (b, ...rest) => el("li", {}, b ? el("b", { textContent: `${b}: ` }) : null, ...rest);
  return [
    el(
      "article",
      { className: "prose about" },
      el("h1", { className: "vhead", textContent: "About this site" }),
      el("p", {
        className: "lede",
        textContent:
          "Conference Tracker helps a researcher decide where and when to submit. For each computer science conference, journal and workshop it lists deadlines, rank, acceptance rate, how long reviewing usually takes and where the next edition is held. Every date, link and count names the page it was read from. It is a guide, not the authority: confirm a date on the venue's own page before you rely on it.",
      }),
      el("h2", { textContent: "How dates are shown" }),
      el(
        "ul",
        {},
        li("As announced", "each date is the day the call for papers names, in the call's own zone. Most calls use Anywhere on Earth (AoE, UTC−12): a deadline is open until that day has ended everywhere. A date in another zone carries a small tag, such as UTC+8."),
        li("Countdowns", "the time left is exact in your own time zone, which you can change at the foot of the page."),
        li("est.", "an estimated date: the previous edition's date moved forward a year. The venue has not announced it yet. You can hide estimated dates at the foot of the page."),
        li("Where a date is from", "found on the venue's own page; copied from ccf-deadlines or WikiCFP and not yet found there; or estimated. Pick any date to see which, its stated time, the same moment in your zone, and its source."),
        li("Calendar feeds", "each venue page has a feed of that venue's deadlines (.ics), and choosing one research area offers that area's feed. Subscribe by URL and it updates itself."),
      ),
      el("h2", { textContent: "How the figures are worked out" }),
      el(
        "ul",
        {},
        li("Acceptance rate", "papers accepted over papers submitted, as the cited source counts them."),
        li("Decision date", "the venue's announced notification for that track. Without one, the plan uses the venue's typical review time: the median days from paper deadline to notification over past editions with both dates announced. With no history at all it assumes 90 days and says so."),
        li("Usually in", "the month the paper deadline most often falls in, over editions with an announced date; shown only when there are at least two."),
        li("Accepts software", "the venue has a track where a tool, framework, dataset or other software can itself be the contribution."),
        li("Submitting", "page limit, double-blind review, rebuttal, preprints and open access, read from the call for papers of the edition you would submit to, each with its page. Unknown means not read yet, never no."),
      ),
      el("h2", { textContent: "Submission plans" }),
      el("p", {
        textContent:
          "A plan is a chain of venues: each step is where the paper goes if the one before rejects it. For the next step it lists paper deadlines after the previous decision, and marks as tight those that leave less than your revision time. It warns when an abstract is due before the previous decision, and when a decision date you entered makes two steps overlap, which would be a dual submission. Deadlines that only take papers already reviewed elsewhere, such as ACL Rolling Review commitments, are left out. The plan stays in this browser; export it as a calendar file, Markdown or a link. A link you open never replaces your own plan without asking.",
      }),
      el("h2", { textContent: "Following venues" }),
      el("p", { textContent: "Star a venue to follow it; followed venues, and areas you watch, stay in this browser and head the deadline list. “Copy a link to my watchlist” gives a link that shows the same venues to anyone, without changing their own." }),
      el("h2", { textContent: "About the rankings" }),
      el("p", {}, "Conference ranks come from the ", ext(c.portal, "ICORE Conference Rankings portal"), ", run by Computing Research and Education (CORE). Each rank is shown with the edition it comes from. What A*, A, B and C mean is set out in CORE's ", ext(c.rank_descriptions, "rank descriptions"), "."),
      el(
        "ul",
        {},
        el("li", {}, "A rank applies only to full-length papers in the main track. Short, demo, industry, doctoral and workshop papers do not carry the conference's rank (", ext(c.reporting_guidelines, "CORE's reporting guidelines"), ")."),
        el("li", {}, "Ranks are one input among many. CORE advises against choosing where to submit, or judging a paper or a person, on venue rank alone (", ext(c.usage, "usage of CORE rankings"), ")."),
        el("li", { textContent: "Ranks from the ERA 2010 list are marked: CORE advises that list should not be used." }),
        el("li", { textContent: "Journals, workshops and venues outside computer science have no CORE rank here." }),
      ),
      el("p", { className: "note", textContent: "This site is independent and is not endorsed by CORE or any other source below. Check the portal for the authoritative rank, and report errors in a rank to CORE, not here." }),
      el("h2", { textContent: "Sources and licences" }),
      el(
        "div",
        { className: "scroll" },
        el(
          "table",
          {},
          el("thead", {}, el("tr", {}, ["Source", "Used for", "Licence"].map((t) => el("th", { scope: "col", textContent: t })))),
          el("tbody", {}, (at.sources || []).map((s) => el("tr", {}, el("td", {}, ext(s.url, s.name)), el("td", { textContent: s.used_for }), el("td", { textContent: s.license })))),
        ),
      ),
      el(
        "p",
        {},
        "The deadline data is offered under ",
        ext(at.data_license.url, at.data_license.name),
        ", because part of it is read from ",
        ext(at.wikicfp.url, at.wikicfp.name),
        ` (${at.wikicfp.license}). CORE's ranks are not ours to license: they remain CORE's, credited and linked as CORE asks. The code is MIT licensed. Call-for-papers text is never copied: only names, dates, places, counts and links.`,
      ),
      el("h2", { textContent: "Corrections and contributions" }),
      el("p", {
        textContent:
          "Every venue is one YAML file in the project's repository. To fix a date or add a venue, change its file with a link to the page that states the fact; the contribution guide (CONTRIBUTING.md) explains how, and every change is checked before it is merged.",
      }),
    ),
  ];
}

// --- shell ------------------------------------------------------------------------------

/** Views the nav links to; the address names one, or a page inside one. */
const VIEWS = ["deadlines", "venues", "plan", "about"];
/** Addresses from before this design (watchlist.js parses them) and where they now lead. */
const LEGACY = { dashboard: "deadlines", deadlines: "deadlines", timeline: "deadlines", venues: "venues", resubmit: "plan", compare: "venues", about: "about", venue: "venue" };

/** Read the address: which view, and for which venue, plan or comparison. */
function route() {
  const h = location.hash.slice(1);
  if (!h) return { view: "deadlines" };
  if (VIEWS.includes(h)) return { view: h };
  if (h.startsWith("plan=")) return { view: "plan", plan: decode(h) };
  if (h.startsWith("plan-") && BY.has(h.slice(5))) return { view: "planfrom", v: BY.get(h.slice(5)) };
  if (h.startsWith("venue-") && BY.has(h.slice(6))) return { view: "venue", v: BY.get(h.slice(6)) };
  if (h.startsWith("compare-")) return { view: "compare", ids: h.slice(8).split("--") };
  const o = parseHash(location.hash, KNOWN);
  if (o.view === "venue") return { view: "venue", v: BY.get(o.venue) };
  if (o.view === "compare" && o.compare.length) return { view: "compare", ids: o.compare };
  if (o.view === "resubmit" && o.venue) return { view: "planfrom", v: BY.get(o.venue) };
  return { view: LEGACY[o.view] || "deadlines" };
}
/** Once per address: an old address that names the timeline opens that mode; a shared watchlist is looked at. */
function openHash() {
  const h = location.hash.slice(1);
  if (VIEWS.includes(h) || /^(plan|venue|compare)[-=]/.test(h) || !h) return;
  const o = parseHash(location.hash, KNOWN);
  if (o.view === "timeline") S.mode = "timeline";
  if (o.shared) {
    SHARED.watch = o.shared;
    F = { ...cloneFilters(F), watched: true };
  }
}

function render() {
  const r = route();
  let view = r.view;
  let body;
  SIDE = null;
  UI.live = "";
  if (view === "venues") body = viewVenues();
  else if (view === "venue") body = viewVenue(r.v);
  else if (view === "compare") body = viewCompare(r.ids);
  else if (view === "about") body = viewAbout();
  else if (view === "planfrom") {
    // From a venue page: start a plan there, or ask before replacing one's own.
    const v = r.v;
    const now = NOW();
    const p = pending(v, now, RECENT);
    const st =
      (p &&
        paperSteps(v)
          .filter((x) => x.ed === p.ed && x.ms < p.ms)
          .at(-1)) ||
      paperSteps(v, now)[0];
    const mine = S.pp.steps.length && S.pp.steps[0].id !== v.id;
    if (st && mine) S.incoming = { steps: [{ id: v.id, date: st.paper.due.slice(0, 10), dec: null }], revise: S.pp.revise, from: v };
    else if (st) startPlan(v, st);
    else {
      S.pp = { steps: [], revise: S.pp.revise };
      S.ppQ = v.acronym || v.name;
    }
    history.replaceState(null, "", `#${encodePlan(S.pp)}`);
    view = "plan";
    body = viewPlan();
  } else if (view === "plan") {
    const got = r.plan;
    if (got && encodePlan(got) !== encodePlan(S.pp)) {
      if (S.pp.steps.length) S.incoming = got; // ask first: the reader has a plan of their own
      else {
        S.pp = got;
        S.pf = null;
        store.set("plan", S.pp);
      }
    }
    body = viewPlan();
  } else body = viewDeadlines();
  const content = body.flat(Infinity).filter(Boolean);
  if (SIDE) {
    $("main").replaceChildren(el("div", { className: "withside" }, renderSide(SIDE.f, SIDE.ctx, setFilters), attr(el("div", { className: "content", id: "results", tabIndex: -1 }, content), { "aria-label": "Results" })));
  } else {
    UI.sheet = false;
    $("main").replaceChildren(...content);
  }
  $("main").classList.toggle("wide", !!SIDE);
  document.body.classList.toggle("sheet-open", !!(SIDE && UI.sheet));
  for (const k of VIEWS) $(`nav-${k}`).removeAttribute("aria-current");
  const cur = view === "venues" || view === "compare" ? "venues" : VIEWS.includes(view) ? view : null;
  if (cur) $(`nav-${cur}`).setAttribute("aria-current", "page");
  document.title = view === "venue" ? `${r.v.acronym || r.v.name} · Conference Tracker` : "Conference Tracker";
  tray();
  // Keep the reader's place: re-rendering must not drop focus to the page.
  if (UI.focus) {
    const t = document.querySelector(`[data-k="${CSS.escape(UI.focus)}"]`);
    if (t && !t.closest("[hidden]") && t.offsetParent !== null) t.focus();
    else if (["fopen", "fsum-lab", "p:fsum-lab"].includes(UI.focus)) document.getElementById("results")?.focus();
    UI.focus = null;
  }
  S.keep = null;
  thinAxes();
  if (UI.announce) {
    UI.announce = false;
    $("live").textContent = UI.live;
  }
}
/** Hide month labels that would touch their neighbour; year labels win. Runs after layout, so it fits any width. */
function thinAxes() {
  for (const ax of document.querySelectorAll(".g-axis .g-track")) {
    const ls = [...ax.children];
    for (const l of ls) l.hidden = false;
    const kept = [];
    const fits = (l) => {
      const b = l.getBoundingClientRect();
      return kept.every((k) => b.right + 6 <= k.left || b.left >= k.right + 6);
    };
    for (const pass of [true, false]) {
      for (const l of ls) {
        if (!!l.querySelector(".g-yr") !== pass) continue;
        if (fits(l)) kept.push(l.getBoundingClientRect());
        else l.hidden = true;
      }
    }
  }
}
function tick() {
  const now = NOW();
  for (const n of document.querySelectorAll(".left[data-ms]")) n.replaceWith(left(Number(n.dataset.ms), now));
}

// --- start ------------------------------------------------------------------------------

// The theme switch (System, Light, Dark) sits with the other footer controls; the
// inline script in index.html applied the saved choice before the first paint.
mountThemeSwitch($("foot-ctl"), STORE);
watchExternalLinks(document);

try {
  data = await (await fetch("data/venues.json")).json();
} catch (e) {
  console.error(e);
  $("main").replaceChildren(el("p", { className: "empty", textContent: "The venue data did not load. Reload the page to try again." }));
  throw e;
}
TREE = buildTree(data.taxonomy || []);
({ editions: EDITIONS } = filterOptions(data.venues));
KIND_SET = new Set(filterOptions(data.venues).types);
// Topics and submission facts are optional in the data: without them, their filters are hidden.
THEMES_D = Array.isArray(data.themes) ? data.themes.filter((t) => t && t.id && t.name) : [];
HAS_FACTS = data.venues.some((v) => v.submission && typeof v.submission === "object");
FEEDS = data.feeds;
V = data.venues;
const prepAll = () => V.forEach((v) => prep(v, TREE, NOW()));
prepAll();
BY = new Map(V.map((v) => [v.id, v]));
KNOWN = { venues: new Set(V.map((v) => v.id)), areas: new Set(TREE.nodes.map((n) => n.id)) };
MINE.watch = load(STORE, KNOWN);
F = (() => {
  let saved = null;
  try {
    saved = JSON.parse(STORE.getItem("conftrack.filters"));
  } catch {
    saved = null;
  }
  const f = fromJSON(saved, { areas: KNOWN.areas, themes: new Set(THEMES_D.map((t) => t.id)), venues: KNOWN.venues });
  if (!HAS_FACTS) {
    f.facts.clear();
    f.factsUnknown = false;
  }
  return f;
})();
$("venue-list").append(...V.filter((v) => v.acronym).map((v) => el("option", { value: v.acronym })));
$("built").textContent = `Data built ${data.generated.slice(0, 10)}`;
for (const a of document.querySelectorAll("a[data-attr]")) {
  // Attribution links come from the data file, so CORE's URLs live in one place (build.py).
  const href = data.attribution.core[a.dataset.attr];
  if (href) Object.assign(a, { href, rel: "noopener noreferrer" });
}
{
  const zones = [...new Set([S.zone, "UTC", "America/Los_Angeles", "America/New_York", "Europe/London", "Europe/Berlin", "Asia/Kolkata", "Asia/Shanghai", "Asia/Tokyo", "Australia/Sydney"])];
  $("zone").append(...zones.map((z) => el("option", { value: z, textContent: z.replace("_", " "), selected: z === S.zone })));
  $("zone").addEventListener("change", () => {
    S.zone = $("zone").value;
    savePrefs();
    render();
  });
  $("est").checked = S.est;
  $("est").addEventListener("change", () => {
    S.est = $("est").checked;
    savePrefs();
    render();
  });
  $("q").addEventListener("input", () => {
    S.q = $("q").value;
    S.all = false;
    if (location.hash !== "#venues") location.hash = "#venues";
    else render();
    $("q").focus();
  });
  $("tray-clear").addEventListener("click", () => {
    S.picked.clear();
    render();
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest("details.pick")) for (const o of document.querySelectorAll("details.pick[open]")) o.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (UI.sheet) return closeSheet();
    const o = document.querySelector("details.pick[open]");
    if (o) {
      o.open = false;
      o.querySelector("summary").focus();
      return;
    }
    if (S.detail) {
      UI.focus = `date:${S.detail}`;
      S.detail = null;
      render();
    }
  });
  for (const k of VIEWS)
    $(`nav-${k}`).addEventListener("click", () => {
      S.q = "";
      $("q").value = "";
    });
  window.addEventListener("resize", thinAxes);
  window.addEventListener("hashchange", () => {
    window.scrollTo(0, 0);
    openHash();
    render();
  });
  openHash();
  render();
  // Countdowns move every minute; the facts each venue is filtered on are worked out again hourly.
  setInterval(tick, 60_000);
  setInterval(() => {
    prepAll();
    render();
  }, 3_600_000);
}
