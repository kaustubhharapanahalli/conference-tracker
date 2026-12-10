// Skeleton venue list (card #1). The full browser with categories and filters is card #6.
const TIER_ORDER = { "A*": 0, A: 1, B: 2, C: 3 };

const coreRank = (v) => (v.ranks || []).find((r) => r.system === "core");

function websiteOf(v) {
  const eds = (v.editions || []).filter((e) => e.url).sort((a, b) => b.year - a.year);
  return eds.length ? eds[0].url : v.homepage ? v.homepage.url : null;
}

function sortKey(v) {
  const r = coreRank(v);
  const current = r && r.current ? 0 : 1;
  const tier = r && r.value in TIER_ORDER ? TIER_ORDER[r.value] : 9;
  return [current, tier, (v.acronym || v.name).toLowerCase()];
}

function cmp(a, b) {
  const ka = sortKey(a), kb = sortKey(b);
  for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i] < kb[i] ? -1 : 1;
  return 0;
}

function render(venues) {
  const q = document.getElementById("q").value.trim().toLowerCase();
  const showLegacy = document.getElementById("legacy").checked;
  const rows = venues.filter((v) => {
    const r = coreRank(v);
    if (!showLegacy && !(r && r.current)) return false;
    return !q || v.name.toLowerCase().includes(q) || (v.acronym || "").toLowerCase().includes(q);
  });
  const tbody = document.getElementById("rows");
  tbody.replaceChildren(
    ...rows.map((v) => {
      const r = coreRank(v) || {};
      const tr = document.createElement("tr");
      for (const text of [v.acronym || "", v.name, r.value || "", r.edition || ""]) {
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
      return tr;
    }),
  );
  document.getElementById("count").textContent = `${rows.length} of ${venues.length} venues`;
}

const data = await (await fetch("data/venues.json")).json();
document.getElementById("generated").textContent = data.generated;
// Attribution links come from the data file, so CORE's URLs live in one place (build.py).
for (const a of document.querySelectorAll("a[data-attr]")) {
  const href = data.attribution.core[a.dataset.attr];
  if (href) Object.assign(a, { href, rel: "noopener", target: "_blank" });
}
const venues = data.venues.slice().sort(cmp);
for (const id of ["q", "legacy"]) document.getElementById(id).addEventListener("input", () => render(venues));
render(venues);
