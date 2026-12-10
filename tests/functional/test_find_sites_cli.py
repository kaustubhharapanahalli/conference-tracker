"""Functional test: `conftrack find-sites` on invented fixtures (card #5)."""

from pathlib import Path

import pytest
import yaml

from conftrack.cli import main

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional


def run(tmp_path, out_name="sites.yaml"):
    venues = tmp_path / "venues"
    venues.mkdir()
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    out = tmp_path / out_name
    rc = main(
        ["find-sites", str(venues), "--ccfddl", str(FIX / "ccfddl"), "--wikidata", str(FIX / "wikidata_sample.json"), "--out", str(out)]
    )
    return rc, out


def test_find_sites_writes_candidates_per_venue(tmp_path):
    rc, out = run(tmp_path)
    assert rc == 0
    data = yaml.safe_load(out.read_text(encoding="utf-8"))
    espd = data["venues"]["espd"]
    assert espd[0] == {
        "source": "ccf-deadlines",
        "url": "https://espd2026.example.org/",
        "year": 2026,
        "strength": "strong",
        "similarity": 1.0,
        "ref": "conference/AI/espd.yml",
    }
    assert {c["strength"] for c in data["venues"]["ecco"] if c["source"] == "ccf-deadlines"} == {"weak"}
    assert data["sources"]["ccf-deadlines"]["license"] == "MIT"
    assert data["sources"]["wikidata"]["license"] == "CC0-1.0"


def test_find_sites_is_byte_identical_across_runs(tmp_path):
    (tmp_path / "1").mkdir()
    (tmp_path / "2").mkdir()
    _, a = run(tmp_path / "1")
    _, b = run(tmp_path / "2")
    assert a.read_bytes() == b.read_bytes()


def test_find_sites_fails_cleanly_on_a_wrong_source_folder(tmp_path, capsys):
    venues = tmp_path / "venues"
    venues.mkdir()
    rc = main(["find-sites", str(venues), "--ccfddl", str(tmp_path), "--wikidata", str(FIX / "wikidata_sample.json"), "--out", str(tmp_path / "o.yaml")])
    assert rc == 1
    assert "ccf-deadlines checkout" in capsys.readouterr().err
