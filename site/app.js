// Venue browser (card #6): venues grouped by area, ranked within each group,
// with filters for area, rank, type and rank edition; and the upcoming
// deadlines view (card #8). The logic lives in filters.js and countdown.js,
// which have their own tests; this file only reads and writes the page.
import { KINDS, countdown, inZone, stated, upcoming } from "./countdown.js";
import { DEFAULT_STATE, NONE, TIERS, buildTree, categoryLabels, coreRank, feedFor, filterOptions, groupByArea, matches, nextDeadline } from "./filters.js";

const $ = (id) => document.getElementById(id);

function websiteOf(v) {
  const eds = (v.editions || []).filter((e) => e.url).sort((a, b) => b.year - a.year);
  return eds.length ? eds[0].url : v.homepage ? v.homepage.url : null;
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
      ? "Estimated from last year's date; not announced yet."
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
    ? "Estimated from last year's date; not announced yet."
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
  return tr;
}

function renderDeadlines(shown) {
  const now = Date.now();
  const kinds = new Set([...document.querySelectorAll("#kinds input:checked")].map((i) => i.value));
  const rows = upcoming(shown, now, { kinds, estimated: $("estimated").checked });
  const zone = $("zone").value;
  $("deadlines").querySelector("tbody").replaceChildren(...rows.map((d) => deadlineRow(d, now, zone)));
  return rows.length;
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

function view() {
  return document.querySelector("input[name=view]:checked").value;
}

function render(venues, tree) {
  const state = readState();
  const shown = venues.filter((v) => matches(v, state, tree));
  const deadlines = view() === "deadlines";
  renderFeed(state.area, tree);
  $("groups").hidden = deadlines;
  $("deadlines").hidden = !deadlines;
  $("deadline-controls").hidden = !deadlines;
  if (deadlines) {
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

// The view is kept in the address (#deadlines), so it can be bookmarked.
if (location.hash === "#deadlines") document.querySelector("input[value=deadlines]").checked = true;
const rerender = () => render(data.venues, tree);
for (const id of ["q", "area", "rank", "type", "edition", "legacy", "kinds", "estimated", "zone"]) $(id).addEventListener("input", rerender);
for (const r of document.querySelectorAll("input[name=view]"))
  r.addEventListener("input", () => {
    history.replaceState(null, "", view() === "deadlines" ? "#deadlines" : location.pathname);
    rerender();
  });
setInterval(() => view() === "deadlines" && rerender(), 60_000);
rerender();
