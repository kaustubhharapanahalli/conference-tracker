"""Functional tests: the site data, built through the CLI, read by the page's own code under Node.

- Card #6: import -> categories -> build-site -> ``site/filters.js`` groups and filters.
- Card #8: import -> seed-deadlines -> build-site -> ``site/countdown.js`` lists,
  counts down and converts deadlines.
- Card #11: import -> seed-deadlines -> build-site -> ``site/timeline.js`` lays
  the deadlines out by month.
- Card #10: import -> categories -> build-site -> ``site/watchlist.js`` saves a
  watchlist, shares it in a link, and filters the built venues by it.
- Card #12: import -> categories -> seed-deadlines -> seed-history -> build-site
  -> ``site/planner.js`` dates the rejecting venue's decision and lists where to
  submit next, the plan's area filter (``site/facets.js``) keeps it to the same
  area, and ``site/venuepage.js`` lists a venue's editions. The planner replaced
  the old resubmit view (``site/resubmit.js``).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from conftrack.cli import main
from conftrack.deadlines import CCF_BLOB

pytestmark = pytest.mark.functional
ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests/fixtures/core_sample.csv"
NODE = shutil.which("node")

TAXONOMY = """
nodes:
  - id: systems
    name: Systems
  - id: computer-architecture
    name: Computer Architecture
    parent: systems
  - id: data
    name: Data
  - id: databases
    name: Databases
    parent: data
"""

SCRIPT = """
import { readFileSync } from "node:fs";
import { buildTree, matches, groupByArea, DEFAULT_STATE } from "%s";
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const tree = buildTree(data.taxonomy);
const pick = (state) => data.venues.filter((v) => matches(v, { ...DEFAULT_STATE, ...state }, tree));
const groups = (state) => groupByArea(pick(state), tree, state.area || "").map((g) => [g.name, g.venues.map((v) => v.id)]);
console.log(JSON.stringify({ all: groups({ legacy: true }), arch: groups({ legacy: true, area: "systems" }) }));
"""


def categorise(venues: Path, vid: str, node: str) -> None:
    p = venues / f"{vid}.yaml"
    v = yaml.safe_load(p.read_text())
    v["categories"] = [{"node": node, "source_url": "https://x.org/cfp", "verified": "2026-12-10", "basis": "hand"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))


@pytest.mark.skipif(NODE is None, reason="Node.js is needed to run the page's own code")
def test_built_site_data_groups_and_filters_in_the_browser_code(tmp_path):
    data = tmp_path / "data"
    venues = data / "venues"
    venues.mkdir(parents=True)
    (data / "taxonomy.yaml").write_text(TAXONOMY)
    assert main(["import-core", str(FIX), str(venues)]) == 0
    categorise(venues, "espd", "computer-architecture")
    categorise(venues, "edw-r", "databases")
    out = tmp_path / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2026-12-10"]) == 0
    assert [n["id"] for n in json.loads(out.read_text())["taxonomy"]] == ["systems", "computer-architecture", "data", "databases"]

    script = tmp_path / "check.mjs"
    script.write_text(SCRIPT % (ROOT / "site/filters.js").as_uri())
    run = subprocess.run([NODE, str(script), str(out)], capture_output=True, text=True, check=True)
    got = json.loads(run.stdout)

    names = [g[0] for g in got["all"]]
    assert names[:2] == ["Systems", "Data"] and names[-1] == "Uncategorised"
    assert got["all"][0][1] == ["espd"] and got["all"][1][1] == ["edw-r"]
    assert got["arch"] == [["Systems", ["espd"]]]


COUNTDOWN = """
import { readFileSync } from "node:fs";
import { upcoming, countdown, stated, inZone } from "%s";
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const now = Date.parse("2025-10-01T00:00:00Z");
const rows = upcoming(data.venues, now).map((d) => ({
  venue: d.venue.id, kind: d.kind, stated: stated(d.due, d.timezone_label),
  utc: inZone(d.ms, "UTC"), kolkata: inZone(d.ms, "Asia/Kolkata"), left: countdown(d.ms, now).text,
}));
console.log(JSON.stringify(rows));
"""


@pytest.mark.skipif(NODE is None, reason="Node.js is needed to run the page's own code")
def test_seeded_deadlines_count_down_in_the_browser_code(tmp_path):
    venues = tmp_path / "data/venues"
    venues.mkdir(parents=True)
    assert main(["import-core", str(FIX), str(venues)]) == 0
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2026, "source_url": f"{CCF_BLOB}/conference/AI/espd.yml", "verified": "2025-10-01"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    ccf = ROOT / "tests/fixtures/ccfddl"
    assert main(["seed-deadlines", str(venues), str(ccf), "--today", "2025-10-01"]) == 0
    out = tmp_path / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2025-10-01"]) == 0

    script = tmp_path / "countdown.mjs"
    script.write_text(COUNTDOWN % (ROOT / "site/countdown.js").as_uri())
    run = subprocess.run([NODE, str(script), str(out)], capture_output=True, text=True, check=True)
    assert json.loads(run.stdout) == [
        {
            "venue": "espd",
            "kind": "paper",
            "stated": "Fri 14 Nov 2025, 23:59 AoE",
            "utc": "Sat 15 Nov 2025, 11:59 UTC",
            "kolkata": "Sat 15 Nov 2025, 17:29 UTC+5:30",
            "left": "45 days",
        }
    ]


WATCHLIST = """
import { readFileSync } from "node:fs";
import { buildTree } from "%s";
import { encode, inWatch, load, parseHash, save, toggle } from "%s";
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const tree = buildTree(data.taxonomy);
const known = { venues: new Set(data.venues.map((v) => v.id)), areas: new Set(tree.nodes.map((n) => n.id)) };
const m = new Map();
const store = { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) };
let w = toggle(load(store, known), "venues", "edw-r");
w = toggle(w, "areas", "systems");
save(store, w, known);
const mine = load(store, known);
const link = `view=deadlines&${encode(mine)}`;
const opened = parseHash("#" + link + ",nosuch", known);
const watched = (watch) => data.venues.filter((v) => inWatch(v, watch, tree)).map((v) => v.id).sort();
console.log(JSON.stringify({ link, view: opened.view, shared: opened.shared, mine: watched(mine), theirs: watched(opened.shared) }));
"""


@pytest.mark.skipif(NODE is None, reason="Node.js is needed to run the page's own code")
def test_a_watchlist_is_saved_shared_and_filters_the_built_venues(tmp_path):
    data = tmp_path / "data"
    venues = data / "venues"
    venues.mkdir(parents=True)
    (data / "taxonomy.yaml").write_text(TAXONOMY)
    assert main(["import-core", str(FIX), str(venues)]) == 0
    categorise(venues, "espd", "computer-architecture")
    categorise(venues, "edw-r", "databases")
    out = tmp_path / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2026-12-10"]) == 0

    script = tmp_path / "watch.mjs"
    script.write_text(WATCHLIST % ((ROOT / "site/filters.js").as_uri(), (ROOT / "site/watchlist.js").as_uri()))
    runs = [subprocess.run([NODE, str(script), str(out)], capture_output=True, text=True, check=True).stdout for _ in range(2)]
    assert runs[0] == runs[1]  # same data, same link and same venues
    got = json.loads(runs[0])
    assert got["link"] == "view=deadlines&v=edw-r&a=systems"
    assert got["view"] == "deadlines"
    assert got["shared"] == {"venues": ["edw-r"], "areas": ["systems"]}  # the unknown id is dropped
    # espd is watched through its sub-area of Systems; edw-r because it is starred.
    assert got["mine"] == got["theirs"] == ["edw-r", "espd"]


TIMELINE = """
import { readFileSync } from "node:fs";
import { upcoming } from "%s";
import { timeline } from "%s";
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const now = Date.parse(process.argv[3]);
const t = timeline(upcoming(data.venues, now), now);
console.log(JSON.stringify({
  months: t.months.map((m) => [m.key, m.rows.map((r) => `${r.venue.id}:${r.kind}`)]).filter(([, r]) => r.length),
  first: t.months[0].key, last: t.months.at(-1).key, later: t.later, total: t.total,
}));
"""


@pytest.mark.skipif(NODE is None, reason="Node.js is needed to run the page's own code")
def test_seeded_deadlines_lay_out_by_month_in_the_browser_code(tmp_path):
    venues = tmp_path / "data/venues"
    venues.mkdir(parents=True)
    assert main(["import-core", str(FIX), str(venues)]) == 0
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2026, "source_url": f"{CCF_BLOB}/conference/AI/espd.yml", "verified": "2025-10-01"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    assert main(["seed-deadlines", str(venues), str(ROOT / "tests/fixtures/ccfddl"), "--today", "2025-10-01"]) == 0
    out = tmp_path / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2025-10-01"]) == 0

    script = tmp_path / "timeline.mjs"
    script.write_text(TIMELINE % ((ROOT / "site/countdown.js").as_uri(), (ROOT / "site/timeline.js").as_uri()))
    run = lambda now: subprocess.run([NODE, str(script), str(out), now], capture_output=True, text=True, check=True).stdout  # noqa: E731
    first = run("2025-10-01T00:00:00Z")
    assert first == run("2025-10-01T00:00:00Z")  # same data, same timeline
    got = json.loads(first)
    # 1 October 00:00 UTC is still 30 September in AoE, so the window opens in September.
    assert (got["first"], got["last"]) == ("2025-09", "2026-08")
    # The seeded deadline is 14 November 23:59 AoE (15 November in UTC): a November deadline.
    assert got["months"] == [["2025-11", ["espd:paper"]]]
    assert (got["total"], got["later"]) == (1, 0)
    # A window that opens after it has closed holds nothing and counts nothing.
    assert json.loads(run("2025-12-01T12:00:00Z"))["total"] == 0


RESUBMIT = """
import { readFileSync } from "node:fs";
import { buildTree } from "%s";
import { candidates, decisionFor, paperSteps } from "%s";
import { emptyFilters, passes, prep } from "%s";
import { editionRows, rateText } from "%s";
const data = JSON.parse(readFileSync(process.argv[2], "utf8"));
const tree = buildTree(data.taxonomy);
const now = Date.parse("2025-10-01T00:00:00Z");
data.venues.forEach((v) => prep(v, tree, now));
const byId = new Map(data.venues.map((v) => [v.id, v]));
const rejected = byId.get("edw-r");
const step = paperSteps(rejected)[0];
const dec = decisionFor(rejected, step.ed, step.paper, null);
// The plan's filters start from the first venue's area, as the Plan view does.
const f = emptyFilters();
rejected._areas.forEach((a) => f.areas.add(a));
const keep = (v) => passes(v, f, { now });
const ids = (days) => candidates(data.venues, dec.date, { window: days, keep, exclude: new Set([rejected.id]) }).map((c) => `${c.v.id}:${c.paper.kind}`);
console.log(JSON.stringify({
  note: dec.date, how: dec.how, areas: [...f.areas],
  kept: data.venues.filter((v) => v._areas.length && keep(v)).map((v) => v.id).sort(),
  three: ids(92), short: ids(31),
  history: editionRows(byId.get("espd")).map((r) => [r.year, r.location, r.dates.map((d) => d.kind), r.acceptance && rateText(r.acceptance)]),
}));
"""


@pytest.mark.skipif(NODE is None, reason="Node.js is needed to run the page's own code")
def test_built_venues_give_resubmit_choices_and_a_history_page(tmp_path):
    data = tmp_path / "data"
    venues = data / "venues"
    venues.mkdir(parents=True)
    (data / "taxonomy.yaml").write_text(TAXONOMY + """  - id: operating-systems
    name: Operating Systems
    parent: systems
""")
    assert main(["import-core", str(FIX), str(venues)]) == 0
    categorise(venues, "espd", "computer-architecture")
    categorise(venues, "edw-r", "operating-systems")  # a sibling node of espd's
    categorise(venues, "ecco", "databases")  # another area: never a choice
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2026, "source_url": f"{CCF_BLOB}/conference/AI/espd.yml", "verified": "2025-10-01"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    # The rejecting venue: its notification, 10 October AoE, is the date to plan from.
    p = venues / "edw-r.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2025, "source_url": "https://edw-r.example.org/", "verified": "2025-10-01", "deadlines": [
        {"kind": "paper", "due": "2025-07-01T23:59:00-12:00", "timezone_label": "AoE"},
        {"kind": "notification", "due": "2025-10-10T23:59:00-12:00", "timezone_label": "AoE"}]}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    ccf = tmp_path / "ccfddl"
    shutil.copytree(ROOT / "tests/fixtures/ccfddl", ccf)
    (ccf / "accept_rates/AI").mkdir(parents=True)
    (ccf / "accept_rates/AI/espd.yml").write_text(yaml.safe_dump([{"title": "ESPD", "accept_rates": [
        {"year": 2025, "submitted": 200, "accepted": 50, "source": "https://espd.example.org/statistics"}]}]))
    assert main(["seed-deadlines", str(venues), str(ccf), "--today", "2025-10-01"]) == 0
    assert main(["seed-history", str(venues), str(ccf), "--today", "2025-10-01"]) == 0
    out = tmp_path / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2025-10-01"]) == 0

    script = tmp_path / "resubmit.mjs"
    script.write_text(RESUBMIT % tuple((ROOT / f"site/{m}.js").as_uri() for m in ("filters", "planner", "facets", "venuepage")))
    runs = [subprocess.run([NODE, str(script), str(out)], capture_output=True, text=True, check=True).stdout for _ in range(2)]
    assert runs[0] == runs[1]  # same data, same choices
    got = json.loads(runs[0])
    # The plan dates the next step from the announced notification.
    assert got["note"] == "2025-10-10"
    assert got["how"] == "announced"
    # The same area (Systems, holding espd's node and edw-r's sibling node), and nothing from Data.
    assert got["areas"] == ["systems"]
    # espd is kept; ecco, in Data, is not (edw-r, a legacy CORE 2017 entry, is
    # hidden by the default rank edition, and is the rejecting venue anyway).
    assert got["kept"] == ["espd"]
    # espd's paper deadline, 14 November AoE, is within three months of the notification...
    assert got["three"] == ["espd:paper"]
    # ...but not within one month (10 October to 10 November).
    assert got["short"] == []
    # The 2025 edition, all passed, came from seed-history with its acceptance counts.
    assert got["history"] == [[2026, None, ["paper"], None], [2025, None, ["paper"], "25.0% (50 of 200)"]]
