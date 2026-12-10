"""Functional test: import -> (offline) extract-categories -> apply-categories -> validate (card #5).

The network is replaced by canned pages; everything else runs through the CLI
on the invented CORE fixture and a three-node taxonomy.
"""

import csv
from pathlib import Path

import pytest
import yaml

from conftrack import cli
from conftrack.cli import main
from conftrack.linkcheck import Page

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional

TAXONOMY = """
nodes:
  - id: systems
    name: Systems
  - id: computer-architecture
    name: Computer Architecture
    parent: systems
    keywords: ["computer architecture", "microarchitecture"]
  - id: memory-and-storage
    name: Memory and Storage
    parent: systems
    keywords: ["memory system", "storage system"]
"""

PAGES = {
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    "https://espd.example.org/": Page(200, "https://espd.example.org/", '<a href="/cfp">Call for Papers</a>'),
    "https://espd.example.org/cfp": Page(
        200,
        "https://espd.example.org/cfp",
        "<p>Topics of interest include:</p><ul><li>Microarchitecture</li><li>Computer architecture for AI</li>"
        "<li>Memory systems (persistence)</li><li>Artifact evaluation</li></ul>",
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
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["homepage"] = {"url": "https://espd.example.org/", "source_url": "https://espd.example.org/", "verified": "2026-12-10"}
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    monkeypatch.setattr(cli, "http_fetcher", lambda: fetch)
    return data


def test_extract_then_apply_writes_categories_with_their_source(repo, tmp_path):
    out, review = tmp_path / "proposals.yaml", tmp_path / "review.csv"
    assert main(["extract-categories", str(repo / "venues"), "--out", str(out), "--review", str(review), "--delay", "0"]) == 0
    doc = yaml.safe_load(out.read_text())
    assert doc["venues"]["espd"]["status"] == "ok"
    assert doc["venues"]["espd"]["method"] == "topics"
    assert [p["node"] for p in doc["venues"]["espd"]["proposals"]] == ["computer-architecture", "memory-and-storage"]
    assert doc["venues"]["espd"]["unmatched_topics"] == ["Artifact evaluation"]
    assert "for AI" not in out.read_text() + review.read_text()  # no page text is kept
    [row] = list(csv.DictReader(review.open()))
    assert row["id"] == "espd" and row["proposed"] == "computer-architecture (2); memory-and-storage (1)"

    assert main(["apply-categories", str(repo / "venues"), str(out), "--date", "2026-12-11"]) == 0
    v = yaml.safe_load((repo / "venues" / "espd.yaml").read_text())
    assert v["categories"] == [
        {"node": n, "source_url": "https://espd.example.org/cfp", "verified": "2026-12-11", "basis": "cfp-topics"}
        for n in ("computer-architecture", "memory-and-storage")
    ]
    assert main(["validate", str(repo / "venues")]) == 0


def test_validate_rejects_a_category_missing_from_the_taxonomy(repo, capsys):
    """Guard: validate reads data/taxonomy.yaml beside the venues directory."""
    p = repo / "venues" / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["categories"] = [{"node": "quantum-everything", "source_url": "https://x.org", "verified": "2026-12-10", "basis": "hand"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    assert main(["validate", str(repo / "venues")]) == 1
    assert "quantum-everything" in capsys.readouterr().err


def test_apply_refuses_a_proposal_outside_the_taxonomy(repo, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump({"venues": {"espd": {"page": "p", "cfp_url": "https://x.org", "status": "ok", "proposals": [{"node": "nope", "hits": 3, "keywords": []}]}}}))
    before = (repo / "venues" / "espd.yaml").read_text()
    assert main(["apply-categories", str(repo / "venues"), str(bad)]) == 1
    assert (repo / "venues" / "espd.yaml").read_text() == before
