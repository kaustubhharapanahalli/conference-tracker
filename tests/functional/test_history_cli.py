"""Functional test: import -> seed-deadlines -> seed-history -> validate -> build-site (card #12).

Runs on the invented CORE fixture and a copy of the invented ccf-deadlines
fixture, to which a 2024 edition with a place and an acceptance file are added.
"""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from conftrack.cli import main
from conftrack.deadlines import CCF_BLOB

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional
STATS = "https://espd.example.org/statistics"


@pytest.fixture
def ccf(tmp_path):
    root = tmp_path / "ccfddl"
    shutil.copytree(FIX / "ccfddl", root)
    p = root / "conference/AI/espd.yml"
    series = yaml.safe_load(p.read_text())
    series[0]["confs"].insert(0, {
        "year": 2024, "link": "https://espd2024.example.org/", "timezone": "AoE",
        "timeline": [{"deadline": "2023-11-17 23:59:59"}], "place": "Lisbon, Portugal",
    })
    series[0]["confs"][-1]["place"] = "Oslo, Norway"
    p.write_text(yaml.safe_dump(series, sort_keys=False))
    (root / "accept_rates/AI").mkdir(parents=True)
    (root / "accept_rates/AI/espd.yml").write_text(yaml.safe_dump([{"title": "ESPD", "accept_rates": [
        {"year": 2024, "submitted": 200, "accepted": 50, "str": "25%", "rate": 0.25, "source": STATS},
        {"year": 2020, "submitted": 100, "accepted": 30, "str": "30%", "rate": 0.3, "source": STATS},
    ]}]))
    return root


@pytest.fixture
def venues(tmp_path):
    d = tmp_path / "data/venues"
    d.mkdir(parents=True)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(d)]) == 0
    p = d / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2026, "url": "https://espd2026.example.org/",
                      "source_url": f"{CCF_BLOB}/conference/AI/espd.yml", "verified": "2026-12-01"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    return d


def test_seed_history_then_build(venues, ccf, tmp_path, capsys):
    assert main(["seed-deadlines", str(venues), str(ccf), "--today", "2026-12-10"]) == 0
    assert main(["seed-history", str(venues), str(ccf), "--today", "2026-12-11"]) == 0
    out = capsys.readouterr().out
    assert "wrote 1 venues" in out and "acceptance unplaced: espd 2020" in out

    eds = {e["year"]: e for e in yaml.safe_load((venues / "espd.yaml").read_text())["editions"]}
    assert sorted(eds) == [2024, 2025, 2026, 2027]
    assert eds[2024]["location"] == "Lisbon, Portugal" and eds[2026]["location"] == "Oslo, Norway"
    assert eds[2024]["acceptance"]["source_url"] == STATS
    assert eds[2027]["deadlines"][0].get("estimated")  # untouched: seed-deadlines' estimate

    # Both importers run again change nothing.
    before = (venues / "espd.yaml").read_text()
    assert main(["seed-deadlines", str(venues), str(ccf), "--today", "2026-12-12"]) == 0
    assert main(["seed-history", str(venues), str(ccf), "--today", "2026-12-12"]) == 0
    assert (venues / "espd.yaml").read_text() == before

    site = tmp_path / "venues.json"
    assert main(["validate", str(venues)]) == 0
    assert main(["build-site", str(venues), str(site), "--generated", "2026-12-11"]) == 0
    built = {v["id"]: v for v in json.loads(site.read_text())["venues"]}["espd"]
    assert built["editions"][0]["acceptance"] == {
        "submitted": 200, "accepted": 50, "source_url": STATS, "via_url": f"{CCF_BLOB}/accept_rates/AI/espd.yml"}
