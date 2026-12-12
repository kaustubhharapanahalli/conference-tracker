// The page: dashboard, venue explorer, deadline list, year timeline, plan a
// submission, compare, about, and a page per venue. The logic lives in the
// modules imported below, which have their own tests (tests/js/); this file
// only reads and writes the page.
import { KINDS, countdown, inZone, stated, upcoming } from "./countdown.js";
import { timeline } from "./timeline.js";
import { nearbyNodes, notificationOf, resubmitNext } from "./resubmit.js";
import { editionRows, rateText } from "./venuepage.js";
import { COMPARE_MAX, encode, has, inWatch, load, merge, parseHash, save, toggle } from "./watchlist.js";
import { DEFAULT_STATE, NONE, TIERS, buildTree, categoryLabels, coreRank, feedFor, filterOptions, groupByArea, matches, nextDeadline } from "./filters.js";
import { SORTS, acceptanceSeries, acceptsSoftware, latestAcceptance, nextEdition, reviewDays, sortVenues, specialIssues, usualMonth } from "./insights.js";
import { rateBars, sparkline } from "./charts.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter((k) => k !== null && k !== undefined && k !== false));
  return e;
};
const ext = (href, text) => el("a", { href, rel: "noopener noreferrer", textContent: text });
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DASHBOARD_DAYS = 60;
const DAY = 86_400_000;

function websiteOf(v) {
  const eds = (v.editions || []).filter((e) => e.url).sort((a, b) => b.year - a.year);
  return eds.length ? eds[0].url : v.homepage ? v.homepage.url : null;
}

// A link to the venue's own page on this site.
function venueLink(v, text = v.acronym || v.name) {
  const a = el("a", { href: `#venue=${encodeURIComponent(v.id)}`, textContent: text });
  a.title = `${v.name}: deadlines, acceptance rates and past editions`;
  return a;
}

function option(value, text) {
  return el("option", { value, textContent: text });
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
    software: $("software").checked,
  };
}

const LOCAL = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const KIND_LABEL = new Map([...KINDS.map((k) => [k.id, k.label]), ["special-issue", "Special issue"]]);
const kindText = (d) => `${KIND_LABEL.get(d.kind) || d.kind}${d.estimated ? " (estimated)" : ""}`;

// A date as the venue states it, e.g. "Abstract: Fri 22 Jan 2027, 23:59 AoE".
function deadlineText(d) {
  return `${kindText(d)}: ${stated(d.due, d.timezone_label)}`;
}

// Where a date comes from, for its tooltip. A deadline's own source_url is the
// page it was found on; WikiCFP-sourced dates point at WikiCFP.
function provenance(d) {
  const source = d.source || d.source_url;
  const how = d.estimated
    ? "Estimated from the previous edition's date; not announced yet."
    : d.kind === "special-issue"
      ? "From the journal's call for this special issue."
      : d.basis === "wikicfp"
        ? "From WikiCFP; not yet found on the venue's own page."
        : d.checked
          ? "Found on the venue's own page."
          : "From ccf-deadlines; not yet found on the venue's own page.";
  return `${d.label ? d.label + ". " : ""}${how}${source ? `\nSource: ${source}` : ""}`;
}

// --- watchlist --------------------------------------------------------------------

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
  const b = el("button", { type: "button", className: "star", textContent: on ? "★" : "☆" });
  b.setAttribute("aria-pressed", String(on));
  b.title = `${on ? "Remove" : "Add"} ${v.acronym || v.name} ${on ? "from" : "to"} my watchlist`;
  b.setAttribute("aria-label", b.title);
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
  const viewPart = view() === "dashboard" ? "" : `view=${view()}`;
  const hash = [viewPart, params].filter(Boolean).join("&");
  return `${location.origin}${location.pathname}${hash ? "#" + hash : ""}`;
}

// --- shared pieces: rank badge, figures ---------------------------------------------

function rankBadge(v) {
  const r = coreRank(v);
  if (!r) return null;
  const tier = { "A*": "astar", A: "a", B: "b", C: "c" }[r.value] || "other";
  const b = el("span", { className: `badge tier-${tier}${r.current ? "" : " legacy"}`, textContent: r.value });
  b.title = `CORE rank ${r.value}, ${r.edition}${r.current ? "" : " (not the current edition)"}${r.advisory ? `. ${r.advisory}` : ""}`;
  return b;
}

const tag = (text, cls = "", title = "") => el("span", { className: `tag ${cls}`.trim(), textContent: text, title });
const typeTag = (v) => (v.type && v.type !== "conference" ? tag(v.type === "journal" ? "Journal" : "Workshop") : null);
const softwareTag = (v) => (acceptsSoftware(v) ? tag("Accepts software", "software", softwareTitle(v)) : null);

function softwareTitle(v) {
  const names = (v.tracks || []).filter((t) => t.accepts_software).map((t) => t.name || t.kind);
  return `Software, a tool or a dataset can be the contribution in: ${names.join(", ")}.`;
}

function acceptanceFact(v) {
  const a = latestAcceptance(v);
  if (!a) return null;
  const dd = el("dd", {}, el("span", { textContent: `${(100 * a.rate).toFixed(1)}% (${a.year})` }));
  dd.title = `${rateText(a)} in ${a.year}.\nSource: ${a.source_url}\nVia: ${a.via_url}`;
  const svg = sparkline(acceptanceSeries(v));
  if (svg) dd.insertAdjacentHTML("beforeend", svg);
  return [el("dt", { textContent: "Accepted" }), dd];
}

function reviewFact(v) {
  const r = reviewDays(v);
  if (!r) return null;
  const dd = el("dd", { textContent: `~${r.median} days` });
  dd.title = `Median days from paper deadline to notification, over ${plural(r.n, "edition")} with both dates announced.`;
  return [el("dt", { textContent: "To decision" }), dd];
}

// One edition is not a habit: "usually" needs at least two.
const usual = (v) => {
  const u = usualMonth(v);
  return u && u.of >= 2 ? u : null;
};

function monthFact(v) {
  const u = usual(v);
  if (!u) return null;
  const dd = el("dd", { textContent: MONTH_NAMES[u.month - 1] });
  dd.title = `The paper deadline fell in ${MONTH_NAMES[u.month - 1]} in ${u.count} of ${plural(u.of, "edition")} with an announced date.`;
  return [el("dt", { textContent: "Deadline usually" }), dd];
}

function editionPlace(ed) {
  if (!ed) return null;
  const when = ed.start ? ` · ${ed.start}${ed.end && ed.end !== ed.start ? ` to ${ed.end}` : ""}` : "";
  return ed.location ? `${ed.location} (${ed.year})${when}` : null;
}

function placeFact(v, now) {
  const text = editionPlace(nextEdition(v, now));
  return text ? [el("dt", { textContent: "Next edition" }), el("dd", { textContent: text })] : null;
}

function journalFact(v) {
  if (!v.journal) return null;
  const j = v.journal;
  const text = `${j.rolling ? "Rolling" : "By issue"}${j.first_decision_weeks ? ` · first decision ~${j.first_decision_weeks} weeks` : ""}`;
  const dd = el("dd", { textContent: text, title: `As the journal states it.\nSource: ${j.source_url} (checked ${j.verified})` });
  return [el("dt", { textContent: "Submission" }), dd];
}

function facts(v, now) {
  const rows = [journalFact(v), acceptanceFact(v), reviewFact(v), monthFact(v), placeFact(v, now)].filter(Boolean).flat();
  return rows.length ? el("dl", { className: "facts" }, ...rows) : null;
}

function dueBlock(d, now, zone) {
  if (!d) return el("div", { className: "due none", textContent: "No upcoming deadline on record" });
  const ms = d.ms ?? new Date(d.due).getTime();
  const left = countdown(ms, now);
  const box = el(
    "div",
    { className: `due${d.estimated ? " estimated" : ""}` },
    el("span", {}, el("span", { className: `left ${left.urgency || ""}`, textContent: left.text }), " ", el("span", { className: "kind", textContent: d.kind === "special-issue" ? d.label : kindText(d) }), el("span", { className: "when", textContent: stated(d.due, d.timezone_label) })),
  );
  box.title = `Your time: ${inZone(ms, zone)}\n${provenance(d)}`;
  return box;
}

function categoryChips(v, tree, max = 3) {
  const labels = categoryLabels(v, tree);
  if (!labels.length) return null;
  const ul = el("ul", { className: "chips" }, ...labels.slice(0, max).map((l) => el("li", {}, tag(l))));
  if (labels.length > max) ul.append(el("li", {}, tag(`+${labels.length - max}`, "", labels.slice(max).join(", "))));
  const sources = (v.categories || []).map((c) => `${c.node}: ${c.source_url} (${c.basis}, ${c.verified})`);
  ul.title = sources.join("\n");
  return ul;
}

// One venue as a card: rank, name, its next (or given) deadline, and figures.
function card(v, tree, now, zone, d = undefined) {
  const next = d === undefined ? nextDeadline(v, now) : d;
  const c = el(
    "article",
    { className: `card${next && next.estimated ? " estimated" : ""}` },
    el("div", { className: "card-top" }, rankBadge(v), typeTag(v), softwareTag(v), el("span", { className: "spacer" }), star(v)),
    el("h3", {}, venueLink(v)),
    el("p", { className: "name", textContent: v.name, title: v.name }),
    dueBlock(next, now, zone),
    facts(v, now),
    categoryChips(v, tree),
  );
  return c;
}

// --- dashboard ----------------------------------------------------------------------

function stat(label, value, detail, textValue = false) {
  return el("div", { className: "stat" }, el("div", { className: "label", textContent: label }), el("div", { className: `value${textValue ? " text" : ""}`, textContent: value }), detail ? el("div", { className: "detail", textContent: detail }) : null);
}

function renderDashboard(shown, tree) {
  const now = Date.now();
  const zone = $("zone").value;
  const rows = upcoming(shown, now, { kinds: new Set(["abstract", "paper"]), estimated: $("estimated").checked });
  const within = (days) => rows.filter((r) => r.ms - now <= days * DAY);
  const venuesIn = (rs) => new Set(rs.map((r) => r.venue.id)).size;
  const watchRows = within(30).filter((r) => inWatch(r.venue, active(), tree));
  const w = active();
  $("db-stats").replaceChildren(
    stat("Next 7 days", String(within(7).length), `${plural(venuesIn(within(7)), "venue")}`),
    stat("Next 30 days", String(within(30).length), `${plural(venuesIn(within(30)), "venue")}`),
    stat("Next 90 days", String(within(90).length), `${plural(venuesIn(within(90)), "venue")}`),
    w.venues.length || w.areas.length
      ? stat("Watchlist, 30 days", String(watchRows.length), watchRows[0] ? `next: ${watchRows[0].venue.acronym || watchRows[0].venue.name}, ${countdown(watchRows[0].ms, now).text}` : "nothing due")
      : stat("Watchlist", "Empty", "Star a venue (☆) to follow it here.", true),
  );
  // One card per venue, at its first deadline in the window.
  const seen = new Set();
  const first = within(DASHBOARD_DAYS).filter((r) => !seen.has(r.venue.id) && seen.add(r.venue.id));
  $("db-cards").replaceChildren(...first.map((r) => card(r.venue, tree, now, zone, r)));
  if (!first.length) $("db-cards").append(el("p", { className: "small", textContent: "No abstract or paper deadlines in the next 60 days for these filters." }));
  const si = specialIssues(shown, now);
  $("db-special-wrap").hidden = !si.length;
  $("db-special").replaceChildren(...si.map((r) => card(r.venue, tree, now, zone, r)));
  return `${plural(first.length, "venue")} with a deadline in the next ${DASHBOARD_DAYS} days`;
}

// --- explorer ------------------------------------------------------------------------

function row(v, tree, now) {
  const r = coreRank(v) || {};
  const next = nextDeadline(v, now);
  const a = latestAcceptance(v);
  const tr = document.createElement("tr");
  const cells = [v.acronym || "", v.name, r.value || "", r.edition || "", next ? deadlineText(next) : "", a ? `${(100 * a.rate).toFixed(1)}% (${a.year})` : "", categoryLabels(v, tree).join(", ")];
  for (const text of cells) {
    const td = el("td", { textContent: text });
    if (r.value && !r.current) td.className = "legacy";
    tr.append(td);
  }
  tr.children[0].replaceChildren(star(v), " ", venueLink(v, v.acronym || v.id));
  // Link the name to the newest edition's page, else the series homepage.
  // The schema only admits http(s) URLs, so href cannot be a script URL.
  const link = websiteOf(v);
  if (link) tr.children[1].replaceChildren(ext(link, v.name));
  if (r.advisory) {
    const cell = tr.children[3];
    cell.classList.add("advisory");
    cell.title = r.advisory;
    cell.textContent += " ⚠";
  }
  const ics = feedFor("venues", v.id, FEEDS);
  if (ics) {
    const f = el("a", { href: ics, className: "ics", textContent: "calendar" });
    f.title = `All of ${v.acronym || v.name}'s deadlines as a calendar feed (.ics)`;
    tr.children[4].append(" ", f);
  }
  if (next) {
    if (next.estimated) tr.children[4].classList.add("estimated");
    tr.children[4].title = provenance(next);
  }
  if (a) tr.children[5].title = `${rateText(a)}\nSource: ${a.source_url}`;
  const sources = (v.categories || []).map((c) => `${c.node}: ${c.source_url} (${c.basis}, ${c.verified})`);
  if (sources.length) tr.children[6].title = sources.join("\n");
  return tr;
}

function table(group, tree, now) {
  const t = el("table");
  t.innerHTML = "<thead><tr><th>Acronym</th><th>Name</th><th>Rank (ICORE/CORE)</th><th>Rank edition</th><th>Next deadline</th><th>Accepted</th><th>Categories</th></tr></thead>";
  t.append(el("tbody", {}, ...group.venues.map((v) => row(v, tree, now))));
  return el("section", {}, el("h2", { textContent: `${group.name} (${group.venues.length})` }), el("div", { className: "table-wrap" }, t));
}

function renderExplore(shown, tree, area) {
  const now = Date.now();
  const asTable = document.querySelector("input[name=layout]:checked").value === "table";
  $("explore-cards").hidden = asTable;
  $("groups").hidden = !asTable;
  $("sort").disabled = asTable;
  if (asTable) {
    $("groups").replaceChildren(...groupByArea(shown, tree, area).map((g) => table(g, tree, new Date(now))));
    $("explore-cards").replaceChildren();
  } else {
    const zone = $("zone").value;
    $("explore-cards").replaceChildren(...sortVenues(shown, $("sort").value, now).map((v) => card(v, tree, now, zone)));
    $("groups").replaceChildren();
  }
}

// Calendar feeds: the chosen area's feed, or a pointer to the venue feeds.
function renderFeed(area, tree) {
  const p = $("feed");
  const href = feedFor("areas", area, FEEDS);
  if (!href) {
    p.textContent = "Calendar feeds: choose an area for its submission deadlines, or use a venue's own calendar link.";
    return;
  }
  const a = el("a", { href, textContent: `${tree.byId.get(area).name} submission deadlines (.ics)` });
  const url = new URL(href, location.href).href;
  p.replaceChildren("Calendar feed: ", a, `. To subscribe, add ${url} to your calendar app by URL; it then updates itself.`);
}

// --- deadline list and timeline ------------------------------------------------------

function deadlineRow(d, now, zone) {
  const r = coreRank(d.venue) || {};
  const left = countdown(d.ms, now);
  const tr = document.createElement("tr");
  if (d.estimated) tr.classList.add("estimated");
  const cells = [left.text, inZone(d.ms, zone), stated(d.due, d.timezone_label), d.venue.acronym || d.venue.name, r.value ? `${r.value} (${r.edition})` : "", d.kind === "special-issue" ? `Special issue: ${d.label}` : kindText(d), String(d.year ?? "")];
  for (const text of cells) tr.append(el("td", { textContent: text }));
  if (left.urgency) tr.children[0].classList.add(left.urgency);
  tr.children[2].title = provenance(d);
  tr.children[3].replaceChildren(star(d.venue), " ", venueLink(d.venue));
  return tr;
}

function chosenDeadlines(shown, now) {
  const kinds = new Set([...document.querySelectorAll("#kinds input:checked")].map((i) => i.value));
  const rows = upcoming(shown, now, { kinds, estimated: $("estimated").checked });
  if (!kinds.has("special-issue")) return rows;
  return [...rows, ...specialIssues(shown, now)].sort((a, b) => a.ms - b.ms);
}

function renderDeadlines(shown) {
  const now = Date.now();
  const rows = chosenDeadlines(shown, now);
  const zone = $("zone").value;
  $("deadlines").querySelector("tbody").replaceChildren(...rows.map((d) => deadlineRow(d, now, zone)));
  return `${plural(rows.length, "upcoming deadline")} from ${shown.length} venues`;
}

// One card per month, deadlines as the venue states them.
function timelineItem(d, zone) {
  const li = el("li", { className: d.estimated ? "estimated" : "" });
  // "Fri 22 Jan 2027, 23:59 AoE" -> "Fri 22, 23:59 AoE": the card names the month.
  const when = el("span", { className: "when", textContent: stated(d.due, d.timezone_label).replace(/ [A-Z][a-z]{2} \d{4},/, ",") });
  // Round labels can be long free text, so they go in the hover, not the card.
  when.title = [d.label, `Your time: ${inZone(d.ms, zone)}`, provenance(d)].filter(Boolean).join("\n");
  const kind = `${KIND_LABEL.get(d.kind) || d.kind}${d.label && d.kind !== "special-issue" ? "*" : ""}${d.estimated ? " (estimated)" : ""}`;
  li.append(when, " ", star(d.venue), venueLink(d.venue), ` ${kind}`);
  return li;
}

function renderTimeline(shown) {
  const now = Date.now();
  const t = timeline(chosenDeadlines(shown, now), now);
  const zone = $("zone").value;
  $("months").replaceChildren(
    ...t.months.map((m) => {
      const h = el("h3", { textContent: m.label }, el("span", { className: "small", textContent: ` (${m.rows.length || "none"})` }));
      return el("section", { className: "month" }, h, el("ul", {}, ...m.rows.map((d) => timelineItem(d, zone))));
    }),
  );
  $("later").textContent = t.later ? `${t.later} more deadlines fall after ${t.months.at(-1).label}; the Deadlines view lists them.` : "";
  return `${plural(t.total, "deadline")} in the next twelve months from ${shown.length} venues`;
}

// --- plan a submission (resubmit) -----------------------------------------------------

const PAGE = { venue: null, compare: [] };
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
      ? "Type the acronym of the venue that rejected your paper (it sets the subfield), and optionally the date the paper is ready."
      : !nodes.size
        ? `${from.acronym || from.name} has no categories yet, so there is no subfield to search.`
        : `${from.acronym || from.name} has no notification date on record; enter the date the paper is ready.`;
    return "";
  }
  const rows = resubmitNext(shown, { from: when, now, nodes, months: Number($("rs-months").value), exclude: from.id, estimated: $("estimated").checked });
  const names = [...new Set((from.categories || []).map((c) => tree.byId.get(c.node)?.name).filter(Boolean))];
  const basis = typed !== null ? "the date entered" : `${from.acronym || from.name} ${note.year}'s notification (${stated(note.due)}${note.estimated ? ", estimated" : ""})`;
  p.textContent = `Abstract and paper deadlines within ${$("rs-months").value} months of ${basis}, at venues in or next to ${names.join(", ")}. Each venue is listed once, at its first deadline.`;
  const zone = $("zone").value;
  body.replaceChildren(
    ...rows.map((d) => {
      const tr = deadlineRow(d, now, zone);
      tr.lastChild.textContent = categoryLabels(d.venue, tree).join(", ");
      return tr;
    }),
  );
  return `${plural(rows.length, "venue")} to submit to`;
}

// --- compare --------------------------------------------------------------------------

function renderCompare(venues, tree) {
  const now = Date.now();
  const zone = $("zone").value;
  const list = PAGE.compare.map((id) => venues.find((v) => v.id === id)).filter(Boolean);
  $("cmp-chips").replaceChildren(
    ...list.map((v) => {
      const x = el("button", { type: "button", className: "chip-x", textContent: "×", title: `Remove ${v.acronym || v.name}` });
      x.setAttribute("aria-label", x.title);
      x.addEventListener("click", () => setCompare(PAGE.compare.filter((id) => id !== v.id)));
      return el("span", { className: "tag" }, v.acronym || v.name, " ", x);
    }),
  );
  $("cmp-note").textContent = list.length ? (list.length >= COMPARE_MAX ? `At most ${COMPARE_MAX} venues; remove one to add another.` : "") : "Add venues by acronym, or compare the venues starred in your watchlist.";
  const t = $("cmp-table");
  t.replaceChildren();
  if (!list.length) return "";
  const head = el("tr", {}, el("th", { textContent: "" }), ...list.map((v) => el("th", { scope: "col" }, venueLink(v))));
  const cell = (node) => el("td", {}, node ?? "—");
  const ddOf = (pair) => (pair ? pair[1].cloneNode(true) : null);
  const lines = [
    ["Name", (v) => v.name],
    ["Rank", (v) => rankBadge(v) || "No CORE rank"],
    ["Type", (v) => v.type],
    ["Categories", (v) => categoryLabels(v, tree).join(", ") || null],
    ["Next deadline", (v) => dueBlock(nextDeadline(v, now), now, zone)],
    ["Deadline usually", (v) => ddOf(monthFact(v))],
    ["Time to decision", (v) => ddOf(reviewFact(v))],
    ["Latest acceptance", (v) => ddOf(acceptanceFact(v))],
    ["Next edition", (v) => editionPlace(nextEdition(v, now))],
    ["Accepts software", (v) => (acceptsSoftware(v) ? softwareTitle(v).replace(/^.*in: /, "") : "No track on record")],
    ["Journal", (v) => (v.journal ? ddOf(journalFact(v)) : null)],
    ["Workshops here", (v) => String(venues.filter((x) => x.parent === v.id).length || "") || null],
  ];
  const body = el("tbody", {}, ...lines.map(([label, f]) => el("tr", {}, el("th", { scope: "row", textContent: label }), ...list.map((v) => cell(f(v))))));
  t.append(el("thead", {}, head), body);
  return `${plural(list.length, "venue")} compared`;
}

function setCompare(ids) {
  PAGE.compare = [...new Set(ids)].filter((id) => KNOWN.venues.has(id)).slice(0, COMPARE_MAX);
  history.replaceState(null, "", hashFor("compare"));
  rerender();
}

// --- venue page -----------------------------------------------------------------------

function dateCell(d) {
  const td = el("td");
  if (!d) return td;
  td.textContent = stated(d.due, d.timezone_label) + (d.estimated ? " (estimated)" : "");
  if (d.estimated) td.classList.add("estimated");
  if (d.label) td.title = d.label;
  return td;
}

function section(id, title, ...kids) {
  const s = $(id);
  s.replaceChildren(el("h2", { textContent: title }), ...kids);
  s.hidden = false;
}

function renderVenuePage(v, venues, tree) {
  const now = Date.now();
  const zone = $("zone").value;
  const r = coreRank(v) || {};
  $("vp-title").textContent = v.acronym ? `${v.acronym}: ${v.name}` : v.name;
  const host = v.parent ? venues.find((x) => x.id === v.parent) : null;
  $("vp-facts").replaceChildren(
    ...[
      rankBadge(v),
      r.value ? tag(r.edition) : tag("No CORE rank"),
      tag(v.type),
      softwareTag(v),
      host ? el("span", { className: "tag" }, "Co-located with ", venueLink(host)) : null,
      ...categoryLabels(v, tree).map((l) => tag(l)),
    ].filter(Boolean),
  );
  const links = [star(v)];
  const site = websiteOf(v);
  if (site) links.push(ext(site, "Website"));
  const ics = feedFor("venues", v.id, FEEDS);
  if (ics) links.push(el("a", { href: ics, textContent: "Calendar feed (.ics)" }));
  links.push(el("a", { href: `#view=resubmit&venue=${encodeURIComponent(v.id)}`, textContent: "Rejected here? Plan the next venue" }));
  links.push(el("a", { href: `#compare=${encodeURIComponent(v.id)}`, textContent: "Compare with others" }));
  $("vp-links").replaceChildren(...links);

  // Headline figures.
  const next = nextDeadline(v, now);
  const a = latestAcceptance(v);
  const rd = reviewDays(v);
  const um = usual(v);
  const ne = nextEdition(v, now);
  const tiles = [
    next ? stat("Next deadline", countdown(new Date(next.due).getTime(), now).text, `${kindText(next)}: ${stated(next.due, next.timezone_label)}`) : stat("Next deadline", "None on record", "No upcoming deadline is known.", true),
    a ? stat("Accepted", `${(100 * a.rate).toFixed(1)}%`, `${a.accepted.toLocaleString("en-US")} of ${a.submitted.toLocaleString("en-US")} in ${a.year}`) : null,
    rd ? stat("To decision", `~${rd.median} days`, `median over ${plural(rd.n, "edition")}`) : null,
    um ? stat("Deadline usually", MONTH_NAMES[um.month - 1], `${um.count} of ${plural(um.of, "edition")}`, true) : null,
    editionPlace(ne) ? stat(`Edition ${ne.year}`, ne.location, ne.start ? `${ne.start}${ne.end ? ` to ${ne.end}` : ""}` : null, true) : null,
  ].filter(Boolean);
  if (next) tiles[0].title = provenance(next);
  $("vp-stats").replaceChildren(...tiles);

  const series = acceptanceSeries(v);
  $("vp-chart-wrap").hidden = !series.length;
  $("vp-chart").innerHTML = rateBars(series);

  // Journal facts and special issues (card #15).
  $("vp-journal").hidden = true;
  if (v.journal || (v.special_issues || []).length) {
    const kids = [];
    if (v.journal) {
      const j = v.journal;
      kids.push(el("p", {}, `${j.rolling ? "Takes submissions at any time." : "Takes submissions by issue."}${j.first_decision_weeks ? ` Typical time to first decision: about ${j.first_decision_weeks} weeks.` : ""} `, ext(j.source_url, "source"), ` (checked ${j.verified}).`));
    }
    const open = (v.special_issues || []).filter((s) => new Date(s.due).getTime() > now);
    if (open.length) {
      kids.push(
        el("div", { className: "table-wrap" },
          el("table", {},
            el("thead", {}, el("tr", {}, ...["Special issue", "Deadline", "Time left"].map((h) => el("th", { textContent: h })))),
            el("tbody", {}, ...open.map((s) => el("tr", {}, el("td", {}, s.url ? ext(s.url, s.title) : s.title), el("td", { textContent: stated(s.due, s.timezone_label), title: `Source: ${s.source_url}` }), el("td", { textContent: countdown(new Date(s.due).getTime(), now).text })))),
          ),
        ),
      );
    }
    section("vp-journal", "Submitting to this journal", ...kids);
  }

  // Tracks (card #14).
  $("vp-tracks").hidden = true;
  if ((v.tracks || []).length) {
    const items = v.tracks.map((t) =>
      el("li", {}, t.url ? ext(t.url, t.name || t.kind) : t.name || t.kind, " ", tag(t.kind.replace(/-/g, " ")), " ", t.accepts_software ? tag("software can be the contribution", "software") : null, " ", el("span", { className: "small" }, "(", ext(t.source_url, "source"), `, checked ${t.verified})`)),
    );
    section("vp-tracks", "Tracks", el("ul", {}, ...items));
  }

  // Workshops co-located here (card #16).
  $("vp-workshops").hidden = true;
  const ws = venues.filter((x) => x.parent === v.id);
  if (ws.length) {
    const sorted = sortVenues(ws, "deadline", now);
    section("vp-workshops", `Workshops (${ws.length})`, el("div", { className: "cards" }, ...sorted.map((w) => card(w, tree, now, zone))));
  }

  const rows = editionRows(v);
  $("vp-editions").querySelector("tbody").replaceChildren(
    ...rows.map((e) => {
      const year = el("td", { title: `Source: ${e.source_url}` }, e.url ? ext(e.url, String(e.year)) : String(e.year));
      const first = (kind) => e.dates.find((d) => d.kind === kind);
      const acc = el("td");
      if (e.acceptance) acc.append(rateText(e.acceptance), " ", ext(e.acceptance.source_url, "source"), " · ", ext(e.acceptance.via_url, "via ccf-deadlines"));
      return el("tr", {}, year, el("td", { textContent: e.location || "" }), dateCell(first("abstract")), dateCell(first("paper")), dateCell(first("notification")), acc);
    }),
  );
}

// --- about ---------------------------------------------------------------------------

function renderAbout() {
  $("about-sources").replaceChildren(...(data.attribution.sources || []).map((s) => el("tr", {}, el("td", {}, ext(s.url, s.name)), el("td", { textContent: s.used_for }), el("td", { textContent: s.license }))));
  const dl = data.attribution.data_license;
  if (dl) Object.assign($("data-license"), { href: dl.url, textContent: dl.name, rel: "noopener noreferrer" });
}

// --- routing and rendering --------------------------------------------------------------

function view() {
  return PAGE.venue ? "venue" : document.querySelector("input[name=view]:checked").value;
}

// The address names the view, and the venue(s) for a venue page, plan or compare.
function hashFor(v) {
  if (v === "venue") return `#venue=${encodeURIComponent(PAGE.venue)}`;
  if (v === "resubmit") {
    const from = byAcronym(data.venues, $("rs-venue").value);
    return from ? `#view=resubmit&venue=${encodeURIComponent(from.id)}` : "#resubmit";
  }
  if (v === "compare") return PAGE.compare.length ? `#compare=${PAGE.compare.map(encodeURIComponent).join(",")}` : "#compare";
  return v === "dashboard" ? location.pathname : `#${v}`;
}

const PANELS = { dashboard: "dashboard", venues: "explore", deadlines: "deadlines", timeline: "timeline", resubmit: "resubmit", compare: "compare", about: "about", venue: "venue-page" };

function render(venues, tree) {
  const state = readState();
  const watched = $("watched").checked;
  const shown = venues.filter((v) => matches(v, state, tree) && (!watched || inWatch(v, active(), tree)));
  const v = view();
  for (const [name, id] of Object.entries(PANELS)) $(id).hidden = v !== name;
  $("filters").hidden = ["venue", "compare", "about"].includes(v);
  $("deadline-controls").hidden = !["deadlines", "timeline", "resubmit", "dashboard"].includes(v);
  $("kinds").hidden = v === "resubmit" || v === "dashboard";
  $("explore-controls").hidden = v !== "venues";
  renderWatch(state.area, tree);
  document.title = "Conference Tracker";
  let count = "";
  if (v === "venue") {
    const page = venues.find((x) => x.id === PAGE.venue);
    renderVenuePage(page, venues, tree);
    document.title = `${page.acronym || page.name} · Conference Tracker`;
  } else if (v === "dashboard") {
    count = renderDashboard(shown, tree);
  } else if (v === "venues") {
    renderFeed(state.area, tree);
    renderExplore(shown, tree, state.area);
    count = `${shown.length} of ${venues.length} venues`;
  } else if (v === "resubmit") {
    // The subfield comes from the rejecting venue, so the area filter does not apply.
    const pool = venues.filter((x) => matches(x, { ...state, area: "" }, tree) && (!watched || inWatch(x, active(), tree)));
    count = renderResubmit(venues, pool, tree);
  } else if (v === "timeline") {
    count = renderTimeline(shown);
  } else if (v === "deadlines") {
    count = renderDeadlines(shown);
  } else if (v === "compare") {
    renderCompare(venues, tree);
  } else if (v === "about") {
    renderAbout();
  }
  $("count").textContent = count;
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
fillSelect("area", [...tree.nodes.map((n) => [n.id, `${"  ".repeat(depth(tree, n.id))}${n.name}`]), [NONE, "Uncategorised"]]);
fillSelect("rank", [...TIERS.map((t) => [t, t]), ["other", "Other or none"]]);
fillSelect("type", types.map((t) => [t, t]));
fillSelect("edition", editions.map((e) => [e, e]));
fillSelect("sort", SORTS.map((s) => [s.id, s.label]));

// Deadline kinds: submission dates on by default, the rest a click away.
const DEFAULT_KINDS = new Set(["abstract", "paper"]);
$("kinds").append(
  ...[...KINDS, { id: "special-issue", label: "Special issue" }].map((k) => el("label", {}, el("input", { type: "checkbox", value: k.id, checked: DEFAULT_KINDS.has(k.id) }), ` ${k.label}`)),
);
fillSelect("zone", [[LOCAL, `my time zone (${LOCAL})`], ...(LOCAL === "UTC" ? [] : [["UTC", "UTC"]])]);

// The watchlist lives in this browser; a shared one arrives in the address.
const KNOWN = { venues: new Set(data.venues.map((v) => v.id)), areas: new Set(tree.nodes.map((n) => n.id)) };
const STORE = storage();
const MINE = { watch: load(STORE, KNOWN) };
const SHARED = { watch: null };

$("rs-venues").append(...data.venues.filter((v) => v.acronym).map((v) => option(v.acronym, v.name)));
fillSelect("rs-months", [1, 2, 3, 4, 6, 9, 12].map((n) => [String(n), `${n} month${n === 1 ? "" : "s"}`]));
$("rs-months").value = "3";

function openHash() {
  const o = parseHash(location.hash, KNOWN);
  PAGE.venue = o.view === "venue" ? o.venue : null;
  if (o.view === "compare") PAGE.compare = o.compare;
  // On a venue page no view is chosen, so any view's tab leads back out.
  for (const r of document.querySelectorAll("input[name=view]")) r.checked = r.value === o.view;
  if (o.view === "resubmit" && o.venue) {
    const v = data.venues.find((x) => x.id === o.venue);
    $("rs-venue").value = v.acronym || v.id;
  }
  if (["venue", "compare", "about"].includes(o.view)) window.scrollTo(0, 0);
  return o;
}
const opened = openHash();
if (opened.shared) {
  SHARED.watch = opened.shared;
  $("watched").checked = true;
}
const rerender = () => render(data.venues, tree);
for (const id of ["q", "area", "rank", "type", "edition", "legacy", "software", "kinds", "estimated", "zone", "watched", "rs-date", "rs-months", "sort"]) $(id).addEventListener("input", rerender);
for (const r of document.querySelectorAll("input[name=layout]")) r.addEventListener("input", rerender);
// Typing in the search box from a page without the list opens the explorer.
$("q").addEventListener("input", () => {
  if (["venue", "compare", "about"].includes(view())) {
    PAGE.venue = null;
    document.querySelector("input[name=view][value=venues]").checked = true;
    history.replaceState(null, "", hashFor("venues"));
    rerender();
  }
});
$("rs-venue").addEventListener("input", () => {
  if (!SHARED.watch) history.replaceState(null, "", hashFor("resubmit"));
  rerender();
});
const addCompare = () => {
  const v = byAcronym(data.venues, $("cmp-input").value);
  if (!v) {
    $("cmp-note").textContent = `No venue with the acronym "${$("cmp-input").value}".`;
    return;
  }
  $("cmp-input").value = "";
  setCompare([...PAGE.compare, v.id]);
};
$("cmp-add").addEventListener("click", addCompare);
$("cmp-input").addEventListener("keydown", (e) => e.key === "Enter" && addCompare());
$("cmp-watch").addEventListener("click", () => setCompare(MINE.watch.venues));
window.addEventListener("hashchange", () => {
  openHash();
  rerender();
});
$("vp-back").addEventListener("click", (e) => {
  e.preventDefault();
  if (history.length > 1) return history.back();
  PAGE.venue = null;
  document.querySelector("input[name=view][value=dashboard]").checked = true;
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
// Countdowns move every minute; pages without one are left alone.
setInterval(() => ["dashboard", "deadlines", "timeline", "resubmit"].includes(view()) && rerender(), 60_000);
rerender();
