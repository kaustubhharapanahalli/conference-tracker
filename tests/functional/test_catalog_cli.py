"""Functional test: catalog -> type a link -> add-links -> linked-only site (card #5)."""

import csv
import json
from pathlib import Path

import pytest

from conftrack.cli import main

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional


def setup(tmp_path):
    venues = tmp_path / "venues"
    venues.mkdir()
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    cat = tmp_path / "catalog.csv"
    assert main(["catalog", str(venues), "--out", str(cat)]) == 0
    return venues, cat


def rows(cat):
    with cat.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def type_link(cat, vid, url):
    rs = rows(cat)
    for r in rs:
        if r["id"] == vid:
            r["url"] = url
    with cat.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rs[0]))
        w.writeheader()
        w.writerows(rs)


def test_typed_link_moves_a_venue_from_catalog_to_site(tmp_path):
    venues, cat = setup(tmp_path)
    assert len(rows(cat)) == 10  # nothing is linked yet
    type_link(cat, "espd", "https://espd.example.org/")
    assert main(["add-links", str(venues), str(cat), "--date", "2026-12-11"]) == 0
    assert main(["validate", str(venues)]) == 0

    out = tmp_path / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2026-12-11", "--linked-only"]) == 0
    assert [v["id"] for v in json.loads(out.read_text())["venues"]] == ["espd"]

    assert main(["catalog", str(venues), "--out", str(cat)]) == 0
    assert "espd" not in [r["id"] for r in rows(cat)] and len(rows(cat)) == 9


def test_regenerating_keeps_typed_links_byte_for_byte(tmp_path):
    venues, cat = setup(tmp_path)
    type_link(cat, "ecco", "https://ecco.example.org/")
    before = cat.read_bytes()
    assert main(["catalog", str(venues), "--out", str(cat)]) == 0
    assert cat.read_bytes() == before


def test_bad_url_aborts_without_writing_any_venue(tmp_path, capsys):
    venues, cat = setup(tmp_path)
    type_link(cat, "espd", "https://espd.example.org/")
    type_link(cat, "ecco", "ecco.example.org")
    before = {p.name: p.read_bytes() for p in venues.glob("*.yaml")}
    assert main(["add-links", str(venues), str(cat)]) == 1
    assert "ecco" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in venues.glob("*.yaml")} == before
