// Venue browser (card #6): venues grouped by area, ranked within each group,
// with filters for area, rank, type and rank edition. The logic lives in
// filters.js, which has its own tests; this file only reads and writes the page.
import { DEFAULT_STATE, NONE, TIERS, buildTree, categoryLabels, coreRank, filterOptions, groupByArea, matches } from "./filters.js";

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

function row(v, tree) {
  const r = coreRank(v) || {};
  const tr = document.createElement("tr");
  const cells = [v.acronym || "", v.name, r.value || "", r.edition || "", categoryLabels(v, tree).join(", ")];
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
  // Each category was read from a call for papers: its source is a tooltip.
  const sources = (v.categories || []).map((c) => `${c.node}: ${c.source_url} (${c.basis}, ${c.verified})`);
  if (sources.length) tr.children[4].title = sources.join("\n");
  return tr;
}

function table(group, tree) {
  const section = document.createElement("section");
  const h = document.createElement("h2");
  h.textContent = `${group.name} (${group.venues.length})`;
  const t = document.createElement("table");
  t.innerHTML =
    "<thead><tr><th>Acronym</th><th>Name</th><th>Rank (ICORE/CORE)</th><th>Rank edition</th><th>Categories</th></tr></thead>";
  const body = document.createElement("tbody");
  body.append(...group.venues.map((v) => row(v, tree)));
  t.append(body);
  section.append(h, t);
  return section;
}

function render(venues, tree) {
  const state = readState();
  const shown = venues.filter((v) => matches(v, state, tree));
  $("groups").replaceChildren(...groupByArea(shown, tree, state.area).map((g) => table(g, tree)));
  $("count").textContent = `${shown.length} of ${venues.length} venues`;
}

const data = await (await fetch("data/venues.json")).json();
$("generated").textContent = data.generated;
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

for (const id of ["q", "area", "rank", "type", "edition", "legacy"]) $(id).addEventListener("input", () => render(data.venues, tree));
render(data.venues, tree);
