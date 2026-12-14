"""Functional test: import -> (offline) extract-themes -> apply-themes -> validate -> build-site (card #23).

The network is replaced by canned pages; everything else runs through the CLI
on the invented CORE fixture, a small taxonomy and a two-theme vocabulary.
"""

import csv
import json
from pathlib import Path

import pytest
import yaml

from conftrack import cli
from conftrack.cli import main
from conftrack.linkcheck import Page
from conftrack.themes import load_themes
from conftrack.taxonomy import load_taxonomy

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.functional

TAXONOMY = """
nodes:
  - id: systems
    name: Systems
  - id: computer-architecture
    name: Computer Architecture
    parent: systems
  - id: hardware-accelerators
    name: Hardware Accelerators
    parent: computer-architecture
"""

THEMES = """
themes:
  - id: mlsys
    name: ML systems and hardware
    keywords: ["fpga", "ml accelerator"]
    core_nodes: [hardware-accelerators]
    related_nodes: [computer-architecture]
  - id: av
    name: Autonomous vehicles
    keywords: ["autonomous driving"]
    core_nodes: []
    related_nodes: [computer-architecture]
"""

PAGES = {
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    "https://espd.example.org/": Page(200, "https://espd.example.org/", '<a href="/cfp">Call for Papers</a>'),
    "https://espd.example.org/cfp": Page(
        200,
        "https://espd.example.org/cfp",
        "<p>Topics of interest include:</p><ul><li>FPGA design for secret-phrase workloads</li>"
        "<li>Processors for autonomous driving</li></ul>",
    ),
}


def fetch(url):
    if url not in PAGES:
        raise OSError("unreachable")
    return PAGES[url]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    data = tmp_path / "data"
    venues = data / "venues"
    venues.mkdir(parents=True)
    (data / "taxonomy.yaml").write_text(TAXONOMY)
    (data / "themes.yaml").write_text(THEMES)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["homepage"] = {"url": "https://espd.example.org/", "source_url": "https://espd.example.org/", "verified": "2026-12-10"}
    v["categories"] = [{"node": "computer-architecture", "source_url": "https://espd.example.org/cfp", "verified": "2026-12-11", "basis": "cfp-topics"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    monkeypatch.setattr(cli, "http_fetcher", lambda: fetch)
    return data


def run_extract(repo, out, review=None):
    args = ["extract-themes", str(repo / "venues"), "--out", str(out), "--delay", "0"]
    if review:
        args += ["--review", str(review)]
    assert main(args) == 0


def test_extract_apply_validate_build(repo, tmp_path):
    out, review = tmp_path / "theme-proposals.yaml", tmp_path / "theme-review.csv"
    run_extract(repo, out, review)
    doc = yaml.safe_load(out.read_text())
    espd = doc["venues"]["espd"]
    assert espd["status"] == "ok"
    assert [(p["theme"], p["level"], p["basis"]) for p in espd["proposals"]] == [
        ("mlsys", "named", "cfp-keywords"),
        ("av", "named", "cfp-keywords"),
    ]
    assert "secret-phrase" not in out.read_text() + review.read_text()  # no page text is kept
    [row] = list(csv.DictReader(review.open()))
    assert row["id"] == "espd" and row["named"] == "mlsys; av"

    assert main(["apply-themes", str(repo / "venues"), str(out), "--date", "2026-12-12"]) == 0
    v = yaml.safe_load((repo / "venues" / "espd.yaml").read_text())
    assert v["themes"] == [
        {"theme": "mlsys", "level": "named", "via": ["fpga"], "source_url": "https://espd.example.org/cfp", "verified": "2026-12-12", "basis": "cfp-keywords"},
        {"theme": "av", "level": "named", "via": ["autonomous driving"], "source_url": "https://espd.example.org/cfp", "verified": "2026-12-12", "basis": "cfp-keywords"},
    ]
    assert main(["validate", str(repo / "venues")]) == 0

    site = tmp_path / "site" / "data" / "venues.json"
    assert main(["build-site", str(repo / "venues"), str(site), "--linked-only", "--generated", "2026-12-12"]) == 0
    data = json.loads(site.read_text())
    assert data["themes"] == [{"id": "mlsys", "name": "ML systems and hardware"}, {"id": "av", "name": "Autonomous vehicles"}]
    [pub] = [x for x in data["venues"] if x["id"] == "espd"]
    assert pub["themes"] == [{"t": "mlsys", "level": "named", "via": ["fpga"]}, {"t": "av", "level": "named", "via": ["autonomous driving"]}]


def test_rerunning_extract_and_apply_changes_nothing(repo, tmp_path):
    """Determinism: same pages give the same proposals, and re-applying is a no-op."""
    a, b = tmp_path / "a.yaml", tmp_path / "b.yaml"
    run_extract(repo, a)
    run_extract(repo, b)
    assert a.read_text() == b.read_text()
    assert main(["apply-themes", str(repo / "venues"), str(a), "--date", "2026-12-12"]) == 0
    first = {p.name: p.read_text() for p in (repo / "venues").glob("*.yaml")}
    assert main(["apply-themes", str(repo / "venues"), str(b), "--date", "2027-02-01"]) == 0
    assert {p.name: p.read_text() for p in (repo / "venues").glob("*.yaml")} == first


def test_apply_refuses_a_theme_outside_the_vocabulary(repo, tmp_path):
    bad = tmp_path / "bad.yaml"
    prop = {"theme": "nope", "level": "named", "via": ["x"], "basis": "cfp-keywords", "source_url": "https://x.org"}
    bad.write_text(yaml.safe_dump({"venues": {"espd": {"status": "ok", "proposals": [prop]}}}))
    before = (repo / "venues" / "espd.yaml").read_text()
    assert main(["apply-themes", str(repo / "venues"), str(bad)]) == 1
    assert (repo / "venues" / "espd.yaml").read_text() == before


def test_validate_rejects_a_theme_missing_from_the_vocabulary(repo, capsys):
    """Guard: validate reads data/themes.yaml beside the venues directory."""
    p = repo / "venues" / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["themes"] = [{"theme": "quantum-everything", "level": "named", "via": [], "source_url": "https://x.org", "verified": "2026-12-10", "basis": "hand"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    assert main(["validate", str(repo / "venues")]) == 1
    assert "quantum-everything" in capsys.readouterr().err


def test_validate_rejects_a_vocabulary_naming_an_unknown_node(repo, capsys):
    (repo / "themes.yaml").write_text(THEMES.replace("[hardware-accelerators]", "[no-such-node]"))
    assert main(["validate", str(repo / "venues")]) == 1
    assert "no-such-node" in capsys.readouterr().err


# --- the committed vocabulary ---


def test_committed_vocabulary_loads_against_the_committed_taxonomy():
    themes = load_themes(ROOT / "data" / "themes.yaml", load_taxonomy(ROOT / "data" / "taxonomy.yaml"))
    assert [t.id for t in themes] == [
        "av", "robots", "llm", "trust", "st", "graphs", "edge", "wireless", "mlsys", "health", "chain", "edu", "data-sets",
    ]


# Single words that appear in calls for papers whatever the topic; each one
# named a theme on venues it does not fit (see the comments in data/themes.yaml).
TOO_BROAD = ["traffic", "social", "spatial", "sensing", "tracking", "benchmark", "education", "fairness", "manipulation", "transformer", "generative", "decentralized", "health"]


@pytest.mark.parametrize("word", TOO_BROAD)
def test_committed_vocabulary_avoids_too_broad_single_words(word):
    themes = load_themes(ROOT / "data" / "themes.yaml")
    assert all(word not in t.keywords for t in themes)
