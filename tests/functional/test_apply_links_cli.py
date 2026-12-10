"""Functional test: import -> find-sites -> (offline) check -> apply-links (card #5).

The network step is replaced by check_candidates with canned pages; everything
else runs through the CLI on invented fixtures.
"""

from pathlib import Path

import pytest
import yaml

from conftrack.cli import main
from conftrack.linkcheck import Page, check_candidates
from conftrack.store import load_venues

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional

PAGES = {
    "https://espd2026.example.org/robots.txt": Page(404, "", ""),
    "https://espd2026.example.org/": Page(200, "https://espd2026.example.org/", "<h1>ESPD 2026</h1>"),
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    "https://espd.example.org/": Page(200, "https://espd.example.org/", "<title>ESPD series</title>"),
    "https://ecco.example.org/robots.txt": Page(200, "", "User-agent: *\nDisallow: /\n"),
}


def fetch(url):
    if url not in PAGES:
        raise OSError("unreachable")
    return PAGES[url]


def pipeline(tmp_path):
    venues = tmp_path / "venues"
    venues.mkdir()
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    cands = tmp_path / "cands.yaml"
    assert main(["find-sites", str(venues), "--ccfddl", str(FIX / "ccfddl"), "--wikidata", str(FIX / "wikidata_sample.json"), "--out", str(cands)]) == 0
    checks = check_candidates(yaml.safe_load(cands.read_text())["venues"], load_venues(venues), fetch)
    checks_file = tmp_path / "checks.yaml"
    checks_file.write_text(yaml.safe_dump({"checked_on": "2026-12-10", "venues": checks}))
    assert main(["apply-links", str(venues), str(cands), str(checks_file)]) == 0
    return venues, cands, checks_file


def test_checked_links_land_in_venue_files_and_validate(tmp_path):
    venues, _, _ = pipeline(tmp_path)
    espd = yaml.safe_load((venues / "espd.yaml").read_text())
    assert espd["homepage"] == {
        "url": "https://espd.example.org/",
        "source_url": "https://www.wikidata.org/entity/Q900002",
        "verified": "2026-12-10",
    }
    assert espd["editions"][-1]["url"] == "https://espd2026.example.org/"
    ecco = yaml.safe_load((venues / "ecco.yaml").read_text())
    assert "homepage" not in ecco  # robots.txt forbids it, so it was never fetched or written
    assert main(["validate", str(venues)]) == 0


def test_rerunning_apply_changes_no_file(tmp_path):
    venues, cands, checks = pipeline(tmp_path)
    before = {p.name: p.read_bytes() for p in venues.glob("*.yaml")}
    assert main(["apply-links", str(venues), str(cands), str(checks)]) == 0
    assert {p.name: p.read_bytes() for p in venues.glob("*.yaml")} == before


def test_reimporting_core_keeps_the_links(tmp_path):
    venues, _, _ = pipeline(tmp_path)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    assert yaml.safe_load((venues / "espd.yaml").read_text())["homepage"]["url"] == "https://espd.example.org/"
