// Venue browser (card #6): venues grouped by area, ranked within each group,
// with filters for area, rank, type and rank edition; and the upcoming
// deadlines view (card #8). The logic lives in filters.js and countdown.js,
// which have their own tests; this file only reads and writes the page.
import { KINDS, countdown, inZone, stated, upcoming } from "./countdown.js";
import { timeline } from "./timeline.js";
import { nearbyNodes, notificationOf, resubmitNext } from "./resubmit.js";
import { editionRows, rateText } from "./venuepage.js";
import { encode, has, inWatch, load, merge, parseHash, save, toggle } from "./watchlist.js";
import { DEFAULT_STATE, NONE, TIERS, buildTree, categoryLabels, coreRank, feedFor, filterOptions, groupByArea, matches, nextDeadline } from "./filters.js";

const $ = (id) => document.getElementById(id);

function websiteOf(v) {
  const eds = (v.editions || []).filter((e) => e.url).sort((a, b) => b.year - a.year);
  return eds.length ? eds[0].url : v.homepage ? v.homepage.url : null;
}

// A link to the venue's own page on this site (card #12).
function venueLink(v, text = v.acronym || v.name) {
  const a = Object.assign(document.createElement("a"), { href: `#venue=${encodeURIComponent(v.id)}`, textContent: text });
  a.title = `${v.name}: past editions and acceptance rates`;
  return a;
}

function option(value, text) {
  const o = document.createElement("option");
  o.value = value;
  o.textContent = text;
  return o;
}

function fillSelect(id, entries) {
  $(id).append(...entries.map(([value, text]) => option(value, text)));
}

function depth(tree, id) {
  let d = 0;
  for (let n = tree.byId.get(id); n && n.parent; n = tree.byId.get(n.parent)) d++;
  return d;
}

function readState() {
  return {
    ...DEFAULT_STATE,
    q: $("q").value,
    area: $("area").value,
    rank: $("rank").value,
    type: $("type").value,
    edition: $("edition").value,
    legacy: $("legacy").checked,
  };
}

// A date as the venue states it, e.g. "Abstract: Fri 22 Jan 2027, 23:59 AoE".
function deadlineText(d) {
  return `${KIND_LABEL.get(d.kind) || d.kind}${d.estimated ? " (estimated)" : ""}: ${stated(d.due, d.timezone_label)}`;
}

// --- watchlist (card #10) ---------------------------------------------------------

// localStorage can be missing or refuse access (some private modes); then the
// watchlist lasts for this visit only.
function storage() {
  try {
    const s = window.localStorage;
    s.getItem("conftrack.watchlist");
    return s;
  } catch {
    const m = new Map();
    return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) };
  }
}

function star(v) {
  const on = has(MINE.watch, "venues", v.id);
  const b = Object.assign(document.createElement("button"), { type: "button", className: "star", textContent: on ? "★" : "☆" });
  b.setAttribute("aria-pressed", String(on));
  b.title = `${on ? "Remove" : "Add"} ${v.acronym || v.name} ${on ? "from" : "to"} my watchlist`;
  b.addEventListener("click", () => change(toggle(MINE.watch, "venues", v.id)));
  return b;
}

function change(watch) {
  MINE.watch = watch;
  if (!save(STORE, watch, KNOWN)) $("share-out").textContent = "This browser would not save the watchlist; it lasts for this visit only.";
  rerender();
}

// The watchlist in use: a shared one while it is being looked at, else one's own.
const active = () => SHARED.watch || MINE.watch;

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function renderWatch(area, tree) {
  const w = active();
  const n = w.venues.length + w.areas.length;
  $("watched-label").textContent = SHARED.watch ? `Shared watchlist only (${n})` : `My watchlist only (${n})`;
  const b = $("watch-area");
  b.hidden = !tree.byId.has(area) || !!SHARED.watch;
  if (!b.hidden) {
    const on = has(MINE.watch, "areas", area);
    b.textContent = `${on ? "★ Watching" : "☆ Watch"} ${tree.byId.get(area).name}`;
    b.setAttribute("aria-pressed", String(on));
  }
  $("share").hidden = !!SHARED.watch;
  $("shared").hidden = !SHARED.watch;
  if (SHARED.watch) {
    const s = SHARED.watch;
    $("shared-text").textContent = `This link shares a watchlist of ${plural(s.venues.length, "venue")} and ${plural(s.areas.length, "area")}, shown below. Your own watchlist is unchanged.`;
  }
}

function shareLink() {
  const params = encode(MINE.watch);
  const viewPart = view() === "venues" ? "" : `view=${view()}`;
  const hash = [viewPart, params].filter(Boolean).join("&");
  return `${location.origin}${location.pathname}${hash ? "#" + hash : ""}`;
}

function row(v, tree, now) {
  const r = coreRank(v) || {};
  const next = nextDeadline(v, now);
  const tr = document.createElement("tr");
  const cells = [v.acronym || "", v.name, r.value || "", r.edition || "", next ? deadlineText(next) : "", categoryLabels(v, tree).join(", ")];
  for (const text of cells) {
    const td = document.createElement("td");
    td.textContent = text;
    if (!r.current) td.className = "legacy";
    tr.append(td);
  }
  if (v.acronym) tr.children[0].replaceChildren(venueLink(v));
  tr.children[0].prepend(star(v), " ");
  // Link the name to the newest edition's page, else the series homepage.
  // The schema only admits http(s) URLs, so href cannot be a script URL.
  const link = websiteOf(v);
  if (link) {
    const a = document.createElement("a");
    a.href = link;
    a.rel = "noopener noreferrer";
    a.textContent = v.name;
    tr.children[1].replaceChildren(a);
  }
  if (r.advisory) {
    const cell = tr.children[3];
    cell.classList.add("advisory");
    cell.title = r.advisory;
    cell.textContent += " ⚠";
  }
  const ics = feedFor("venues", v.id, FEEDS);
  if (ics) {
    const a = Object.assign(document.createElement("a"), { href: ics, className: "ics", textContent: "calendar" });
    a.title = `All of ${v.acronym || v.name}'s deadlines as a calendar feed (.ics)`;
    tr.children[4].append(" ", a);
  }
  if (next) {
    const cell = tr.children[4];
    if (next.estimated) cell.classList.add("estimated");
    const how = next.estimated
      ? "Estimated from the previous edition's date; not announced yet."
      : next.checked
        ? "Found on the venue's own page."
        : "From ccf-deadlines; not yet found on the venue's own page.";
    cell.title = `${next.label ? next.label + ". " : ""}${how}\nSource: ${next.source}`;
  }
  // Each category was read from a call for papers: its source is a tooltip.
  const sources = (v.categories || []).map((c) => `${c.node}: ${c.source_url} (${c.basis}, ${c.verified})`);
  if (sources.length) tr.children[5].title = sources.join("\n");
  return tr;
}

function table(group, tree, now) {
  const section = document.createElement("section");
  const h = document.createElement("h2");
  h.textContent = `${group.name} (${group.venues.length})`;
  const t = document.createElement("table");
  t.innerHTML =
    "<thead><tr><th>Acronym</th><th>Name</th><th>Rank (ICORE/CORE)</th><th>Rank edition</th><th>Next deadline</th><th>Categories</th></tr></thead>";
  const body = document.createElement("tbody");
  body.append(...group.venues.map((v) => row(v, tree, now)));
  t.append(body);
  section.append(h, t);
  return section;
}

// --- upcoming deadlines (card #8) ---------------------------------------------

const LOCAL = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const KIND_LABEL = new Map(KINDS.map((k) => [k.id, k.label]));

function provenance(d) {
  const how = d.estimated
    ? "Estimated from the previous edition's date; not announced yet."
    : d.checked
      ? "Found on the venue's own page."
      : "From ccf-deadlines; not yet found on the venue's own page.";
  return `${d.label ? d.label + ". " : ""}${how}\nSource: ${d.source}`;
}

function deadlineRow(d, now, zone) {
  const r = coreRank(d.venue) || {};
  const left = countdown(d.ms, now);
  const tr = document.createElement("tr");
  if (d.estimated) tr.classList.add("estimated");
  const cells = [
    left.text,
    inZone(d.ms, zone),
    stated(d.due, d.timezone_label),
    d.venue.acronym || d.venue.name,
    r.value ? `${r.value} (${r.edition})` : "",
    (KIND_LABEL.get(d.kind) || d.kind) + (d.estimated ? " (estimated)" : ""),
    String(d.year),
  ];
  for (const text of cells) {
    const td = document.createElement("td");
    td.textContent = text;
    tr.append(td);
  }
  if (left.urgency) tr.children[0].classList.add(left.urgency);
  tr.children[2].title = provenance(d);
  tr.children[3].title = d.venue.name;
  const link = websiteOf(d.venue);
  if (link) {
    const a = document.createElement("a");
    a.href = link;
    a.rel = "noopener noreferrer";
    a.textContent = tr.children[3].textContent;
    tr.children[3].replaceChildren(a);
  }
  tr.children[3].prepend(star(d.venue), " ");
  return tr;
}

function chosenDeadlines(shown, now) {
  const kinds = new Set([...document.querySelectorAll("#kinds input:checked")].map((i) => i.value));
  return upcoming(shown, now, { kinds, estimated: $("estimated").checked });
}

function renderDeadlines(shown) {
  const now = Date.now();
  const rows = chosenDeadlines(shown, now);
  const zone = $("zone").value;
  $("deadlines").querySelector("tbody").replaceChildren(...rows.map((d) => deadlineRow(d, now, zone)));
  return rows.length;
}

// Year timeline (card #11): one card per month, deadlines as the venue states them.
function timelineItem(d, zone) {
  const li = document.createElement("li");
  if (d.estimated) li.classList.add("estimated");
  // "Fri 22 Jan 2027, 23:59 AoE" -> "Fri 22, 23:59 AoE": the card names the month.
  const when = Object.assign(document.createElement("span"), { className: "when", textContent: stated(d.due, d.timezone_label).replace(/ [A-Z][a-z]{2} \d{4},/, ",") });
  // Round labels can be long free text, so they go in the hover, not the card.
  when.title = [d.label, `Your time: ${inZone(d.ms, zone)}`, provenance(d)].filter(Boolean).join("\n");
  const name = websiteOf(d.venue)
    ? Object.assign(document.createElement("a"), { href: websiteOf(d.venue), rel: "noopener noreferrer", textContent: d.venue.acronym || d.venue.name })
    : document.createTextNode(d.venue.acronym || d.venue.name);
  const kind = `${KIND_LABEL.get(d.kind) || d.kind}${d.label ? "*" : ""}${d.estimated ? " (estimated)" : ""}`;
  li.append(when, " ", star(d.venue), name, ` ${kind}`);
  return li;
}

function renderTimeline(shown) {
  const now = Date.now();
  const t = timeline(chosenDeadlines(shown, now), now);
  const zone = $("zone").value;
  $("months").replaceChildren(
    ...t.months.map((m) => {
      const card = Object.assign(document.createElement("section"), { className: "month" });
      const h = Object.assign(document.createElement("h3"), { textContent: m.label });
      h.append(Object.assign(document.createElement("span"), { className: "small", textContent: ` (${m.rows.length || "none"})` }));
      const ul = document.createElement("ul");
      ul.append(...m.rows.map((d) => timelineItem(d, zone)));
      card.append(h, ul);
      return card;
    }),
  );
  $("later").textContent = t.later ? `${t.later} more deadlines fall after ${t.months.at(-1).label}; the "Upcoming deadlines" view lists them.` : "";
  return t.total;
}

// Calendar feeds (card #9): the chosen area's feed, or a pointer to the venue feeds.
function renderFeed(area, tree) {
  const p = $("feed");
  const href = feedFor("areas", area, FEEDS);
  if (!href) {
    p.textContent = "Calendar feeds: choose an area for its submission deadlines, or use a venue's own calendar link.";
    return;
  }
  const a = Object.assign(document.createElement("a"), { href, textContent: `${tree.byId.get(area).name} submission deadlines (.ics)` });
  const url = new URL(href, location.href).href;
  p.replaceChildren("Calendar feed: ", a, `. To subscribe, add ${url} to your calendar app by URL; it then updates itself.`);
}

// --- resubmit after a rejection, and venue pages (card #12) -----------------------

const PAGE = { venue: null };
const byAcronym = (venues, text) => {
  const t = text.trim().toLowerCase();
  return t ? venues.find((v) => (v.acronym || "").toLowerCase() === t) || venues.find((v) => v.id === t) || null : null;
};

function renderResubmit(venues, shown, tree) {
  const now = Date.now();
  const from = byAcronym(venues, $("rs-venue").value);
  const note = notificationOf(from || {}, now);
  // A typed date counts from the start of that day, Anywhere on Earth.
  const typed = $("rs-date").value ? Date.parse(`${$("rs-date").value}T00:00:00-12:00`) : null;
  const when = typed ?? note?.ms ?? null;
  const nodes = from ? nearbyNodes(tree, (from.categories || []).map((c) => c.node)) : new Set();
  const p = $("rs-note");
  const body = $("resubmit").querySelector("tbody");
  if (!from || !nodes.size || when === null) {
    body.replaceChildren();
    p.textContent = !from
      ? "Type the acronym of the venue that rejected your paper."
      : !nodes.size
        ? `${from.acronym || from.name} has no categories yet, so there is no subfield to search.`
        : `${from.acronym || from.name} has no notification date on record; enter the date you heard back.`;
    return 0;
  }
  const rows = resubmitNext(shown, { from: when, now, nodes, months: Number($("rs-months").value), exclude: from.id, estimated: $("estimated").checked });
  const names = [...new Set((from.categories || []).map((c) => tree.byId.get(c.node)?.name).filter(Boolean))];
  const basis = typed !== null ? `the date entered` : `${from.acronym || from.name} ${note.year}'s notification (${stated(note.due)}${note.estimated ? ", estimated" : ""})`;
  p.textContent = `Abstract and paper deadlines within ${$("rs-months").value} months of ${basis}, at venues in or next to ${names.join(", ")}. Each venue is listed once, at its first deadline.`;
  const zone = $("zone").value;
  body.replaceChildren(
    ...rows.map((d) => {
      const tr = deadlineRow(d, now, zone);
      tr.lastChild.textContent = categoryLabels(d.venue, tree).join(", ");
      return tr;
    }),
  );
  return rows.length;
}

function dateCell(d) {
  const td = document.createElement("td");
  if (!d) return td;
  td.textContent = stated(d.due, d.timezone_label) + (d.estimated ? " (estimated)" : "");
  if (d.estimated) td.classList.add("estimated");
  if (d.label) td.title = d.label;
  return td;
}

function renderVenuePage(v, tree) {
  const r = coreRank(v) || {};
  $("vp-title").textContent = v.acronym ? `${v.acronym}: ${v.name}` : v.name;
  const facts = [r.value ? `Rank ${r.value} (${r.edition})` : "No CORE rank", v.type, categoryLabels(v, tree).join(", ")].filter(Boolean);
  $("vp-facts").textContent = facts.join(" · ");
  const links = [];
  const site = websiteOf(v);
  if (site) links.push(Object.assign(document.createElement("a"), { href: site, rel: "noopener noreferrer", textContent: "website" }));
  const ics = feedFor("venues", v.id, FEEDS);
  if (ics) links.push(Object.assign(document.createElement("a"), { href: ics, textContent: "calendar feed (.ics)" }));
  links.push(Object.assign(document.createElement("a"), { href: `#view=resubmit&venue=${encodeURIComponent(v.id)}`, textContent: "rejected here? venues to resubmit to" }));
  $("vp-links").replaceChildren(star(v), ...links.flatMap((a, i) => (i ? [" · ", a] : [" ", a])));
  const rows = editionRows(v);
  $("venue-page").querySelector("tbody").replaceChildren(
    ...rows.map((e) => {
      const tr = document.createElement("tr");
      const year = document.createElement("td");
      year.append(e.url ? Object.assign(document.createElement("a"), { href: e.url, rel: "noopener noreferrer", textContent: String(e.year) }) : String(e.year));
      year.title = `Source: ${e.source_url}`;
      const place = Object.assign(document.createElement("td"), { textContent: e.location || "" });
      const first = (kind) => e.dates.find((d) => d.kind === kind);
      const acc = document.createElement("td");
      if (e.acceptance) {
        acc.append(
          rateText(e.acceptance), " ",
          Object.assign(document.createElement("a"), { href: e.acceptance.source_url, rel: "noopener noreferrer", textContent: "source" }), " · ",
          Object.assign(document.createElement("a"), { href: e.acceptance.via_url, rel: "noopener noreferrer", textContent: "via ccf-deadlines" }),
        );
      }
      tr.append(year, place, dateCell(first("abstract")), dateCell(first("paper")), dateCell(first("notification")), acc);
      return tr;
    }),
  );
  return rows.length;
}

function view() {
  return PAGE.venue ? "venue" : document.querySelector("input[name=view]:checked").value;
}

// The address names the view, and the venue for a venue page or resubmit view.
function hashFor(v) {
  if (v === "venue") return `#venue=${encodeURIComponent(PAGE.venue)}`;
  if (v === "resubmit") {
    const from = byAcronym(data.venues, $("rs-venue").value);
    return from ? `#view=resubmit&venue=${encodeURIComponent(from.id)}` : "#resubmit";
  }
  return v === "venues" ? location.pathname : `#${v}`;
}

function render(venues, tree) {
  const state = readState();
  const watched = $("watched").checked;
  const shown = venues.filter((v) => matches(v, state, tree) && (!watched || inWatch(v, active(), tree)));
  const v = view();
  const deadlines = v === "deadlines";
  renderFeed(state.area, tree);
  renderWatch(state.area, tree);
  $("groups").hidden = v !== "venues";
  $("deadlines").hidden = !deadlines;
  $("timeline").hidden = v !== "timeline";
  $("resubmit").hidden = v !== "resubmit";
  $("venue-page").hidden = v !== "venue";
  for (const el of [...document.querySelectorAll("main > .controls"), $("feed")]) el.hidden = v === "venue";
  $("deadline-controls").hidden = v === "venues" || v === "venue";
  for (const el of $("deadline-controls").querySelectorAll("#kinds")) el.hidden = v === "resubmit";
  if (v === "venue") {
    const page = venues.find((x) => x.id === PAGE.venue);
    const n = renderVenuePage(page, tree);
    $("count").textContent = "";
    document.title = `${page.acronym || page.name} · Conference Tracker`;
    return n;
  }
  document.title = "Conference Tracker";
  if (v === "resubmit") {
    // The subfield comes from the rejecting venue, so the area filter does not apply.
    const pool = venues.filter((x) => matches(x, { ...state, area: "" }, tree) && (!watched || inWatch(x, active(), tree)));
    const n = renderResubmit(venues, pool, tree);
    $("count").textContent = `${n} venues to resubmit to, from ${pool.length} of ${venues.length} venues`;
  } else if (v === "timeline") {
    const n = renderTimeline(shown);
    $("count").textContent = `${n} deadlines in the next twelve months from ${shown.length} of ${venues.length} venues`;
  } else if (deadlines) {
    const n = renderDeadlines(shown);
    $("count").textContent = `${n} upcoming deadlines from ${shown.length} of ${venues.length} venues`;
  } else {
    $("groups").replaceChildren(...groupByArea(shown, tree, state.area).map((g) => table(g, tree, new Date())));
    $("count").textContent = `${shown.length} of ${venues.length} venues`;
  }
}

const data = await (await fetch("data/venues.json")).json();
$("generated").textContent = data.generated;
const FEEDS = data.feeds;
// Attribution links come from the data file, so CORE's URLs live in one place (build.py).
for (const a of document.querySelectorAll("a[data-attr]")) {
  const href = data.attribution.core[a.dataset.attr];
  if (href) Object.assign(a, { href, rel: "noopener", target: "_blank" });
}

const tree = buildTree(data.taxonomy || []);
const { types, editions } = filterOptions(data.venues);
fillSelect("area", [...tree.nodes.map((n) => [n.id, `${"  ".repeat(depth(tree, n.id))}${n.name}`]), [NONE, "Uncategorised"]]);
fillSelect("rank", [...TIERS.map((t) => [t, t]), ["other", "Other"]]);
fillSelect("type", types.map((t) => [t, t]));
fillSelect("edition", editions.map((e) => [e, e]));

// Deadline kinds: submission dates on by default, the rest a click away.
const DEFAULT_KINDS = new Set(["abstract", "paper"]);
$("kinds").append(
  ...KINDS.map((k) => {
    const label = document.createElement("label");
    const box = Object.assign(document.createElement("input"), { type: "checkbox", value: k.id, checked: DEFAULT_KINDS.has(k.id) });
    label.append(box, ` ${k.label}`);
    return label;
  }),
);
fillSelect("zone", [[LOCAL, `my time zone (${LOCAL})`], ...(LOCAL === "UTC" ? [] : [["UTC", "UTC"]])]);

// The watchlist lives in this browser; a shared one arrives in the address.
const KNOWN = { venues: new Set(data.venues.map((v) => v.id)), areas: new Set(tree.nodes.map((n) => n.id)) };
const STORE = storage();
const MINE = { watch: load(STORE, KNOWN) };
const SHARED = { watch: null };

// The view is kept in the address (#deadlines), so it can be bookmarked.
$("rs-venues").append(...data.venues.filter((v) => v.acronym).map((v) => option(v.acronym, v.name)));
fillSelect("rs-months", [1, 2, 3, 4, 6, 9, 12].map((n) => [String(n), `${n} month${n === 1 ? "" : "s"}`]));
$("rs-months").value = "3";

function openHash() {
  const o = parseHash(location.hash, KNOWN);
  PAGE.venue = o.view === "venue" ? o.venue : null;
  // On a venue page no view is chosen, so any view's radio leads back out.
  for (const r of document.querySelectorAll("input[name=view]")) r.checked = r.value === o.view;
  if (o.view === "resubmit" && o.venue) {
    const v = data.venues.find((x) => x.id === o.venue);
    $("rs-venue").value = v.acronym || v.id;
  }
  if (o.view === "venue") window.scrollTo(0, 0);
  return o;
}
const opened = openHash();
if (opened.shared) {
  SHARED.watch = opened.shared;
  $("watched").checked = true;
}
const rerender = () => render(data.venues, tree);
for (const id of ["q", "area", "rank", "type", "edition", "legacy", "kinds", "estimated", "zone", "watched", "rs-date", "rs-months"]) $(id).addEventListener("input", rerender);
$("rs-venue").addEventListener("input", () => {
  if (!SHARED.watch) history.replaceState(null, "", hashFor("resubmit"));
  rerender();
});
window.addEventListener("hashchange", () => {
  openHash();
  rerender();
});
$("vp-back").addEventListener("click", (e) => {
  e.preventDefault();
  PAGE.venue = null;
  document.querySelector("input[name=view][value=venues]").checked = true;
  history.replaceState(null, "", hashFor(view()));
  rerender();
});
$("watch-area").addEventListener("click", () => change(toggle(MINE.watch, "areas", $("area").value)));
$("share").addEventListener("click", () => {
  const out = $("share-out");
  if (!encode(MINE.watch)) {
    out.textContent = "Your watchlist is empty; star venues or watch an area first.";
    return;
  }
  // Show the link at once: the clipboard can refuse, or never answer, and the
  // link must not depend on it.
  const link = shareLink();
  out.textContent = `Link: ${link}`;
  navigator.clipboard?.writeText(link).then(
    () => out.textContent === `Link: ${link}` && (out.textContent = `Copied: ${link}`),
    () => {},
  );
});
const leaveShared = () => {
  SHARED.watch = null;
  history.replaceState(null, "", hashFor(view()));
  rerender();
};
$("shared-add").addEventListener("click", () => {
  const w = merge(MINE.watch, SHARED.watch);
  leaveShared();
  change(w);
});
$("shared-close").addEventListener("click", leaveShared);
for (const r of document.querySelectorAll("input[name=view]"))
  r.addEventListener("input", () => {
    PAGE.venue = null;
    if (!SHARED.watch) history.replaceState(null, "", hashFor(view()));
    rerender();
  });
setInterval(() => !["venues", "venue"].includes(view()) && rerender(), 60_000);
rerender();
