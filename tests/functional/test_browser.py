"""Functional test: import -> categories -> build-site -> the browser's own grouping (card #6).

The site data is built through the CLI from the invented CORE fixture, then
``site/filters.js`` (the code the page runs) groups and filters it under Node.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from conftrack.cli import main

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
