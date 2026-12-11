"""Functional test: import -> seed-deadlines -> (offline) check-deadlines -> apply -> build-site (card #7).

The network is replaced by canned pages; everything else runs through the CLI
on the invented CORE fixture and the invented ccf-deadlines fixture, whose ESPD
entry has a 2026 edition with one paper deadline (2025-11-14, AoE) and no 2027.
"""

import json
from pathlib import Path

import pytest
import yaml

from conftrack import cli
from conftrack.cli import main
from conftrack.deadlines import CCF_BLOB
from conftrack.linkcheck import Page

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional
CFP = "https://espd2026.example.org/cfp"

PAGES = {
    "https://espd2026.example.org/robots.txt": Page(404, "", ""),
    CFP: Page(200, CFP, "<h2>Important dates</h2><p>Paper submission: November 14th, 2025 (AoE)</p>"),
}


def fetch(url):
    if url not in PAGES:
        raise OSError("unreachable")
    return PAGES[url]


@pytest.fixture
def venues(tmp_path, monkeypatch):
    d = tmp_path / "data/venues"
    d.mkdir(parents=True)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(d)]) == 0
    p = d / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [
        {
            "year": 2026,
            "url": "https://espd2026.example.org/",
            "source_url": f"{CCF_BLOB}/conference/AI/espd.yml",
            "verified": "2026-12-01",
        }
    ]
    v["categories"] = [{"node": "systems", "source_url": CFP, "verified": "2026-12-01", "basis": "cfp-topics"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    monkeypatch.setattr(cli, "http_fetcher", lambda: fetch)
    return d


def editions(venues: Path) -> dict:
    return {e["year"]: e for e in yaml.safe_load((venues / "espd.yaml").read_text())["editions"]}


def test_seed_check_apply_build(venues, tmp_path, capsys):
    assert main(["seed-deadlines", str(venues), str(FIX / "ccfddl"), "--today", "2026-12-10"]) == 0
    eds = editions(venues)
    assert eds[2026]["deadlines"] == [{"kind": "paper", "due": "2025-11-14T23:59:59-12:00", "timezone_label": "AoE"}]
    assert eds[2027]["deadlines"][0]["due"] == "2026-11-14T23:59:59-12:00" and eds[2027]["deadlines"][0]["estimated"]

    # Seeding again changes nothing.
    before = (venues / "espd.yaml").read_text()
    assert main(["seed-deadlines", str(venues), str(FIX / "ccfddl"), "--today", "2026-12-10"]) == 0
    assert (venues / "espd.yaml").read_text() == before

    checks = tmp_path / "checks.yaml"
    assert main(["check-deadlines", str(venues), "--out", str(checks), "--delay", "0"]) == 0
    doc = yaml.safe_load(checks.read_text())["venues"]
    assert doc["espd"]["status"] == "all-found" and doc["espd"]["page"] == CFP

    assert main(["apply-deadline-checks", str(venues), str(checks), "--date", "2026-12-10"]) == 0
    d26 = editions(venues)[2026]["deadlines"][0]
    assert (d26["source_url"], d26["verified"]) == (CFP, "2026-12-10")

    out = tmp_path / "venues.json"
    assert main(["validate", str(venues)]) == 0
    assert main(["build-site", str(venues), str(out), "--generated", "2026-12-10"]) == 0
    built = {v["id"]: v for v in json.loads(out.read_text())["venues"]}
    assert [e["year"] for e in built["espd"]["editions"]] == [2026, 2027]


def test_guard_seeding_refuses_an_unknown_time_zone(venues, tmp_path, capsys):
    root = tmp_path / "ccf"
    f = root / "conference/AI/espd.yml"
    f.parent.mkdir(parents=True)
    f.write_text((FIX / "ccfddl/conference/AI/espd.yml").read_text().replace("timezone: AoE", "timezone: CET"))
    before = (venues / "espd.yaml").read_text()
    assert main(["seed-deadlines", str(venues), str(root), "--today", "2026-12-10"]) == 1
    assert "CET" in capsys.readouterr().err
    assert (venues / "espd.yaml").read_text() == before


def test_every_other_year_venue_drops_a_stale_estimate_through_the_cli(venues, tmp_path, capsys):
    # Card #21. ESPD becomes a venue held every other year (2022, 2024, 2026),
    # and an earlier run left an estimated 2027 edition behind, as ECCV had.
    root = tmp_path / "ccf"
    f = root / "conference/AI/espd.yml"
    f.parent.mkdir(parents=True)
    series = yaml.safe_load((FIX / "ccfddl/conference/AI/espd.yml").read_text())
    confs = {c["year"]: c for c in series[0]["confs"]}
    for y in (2022, 2024):
        c = yaml.safe_load(yaml.safe_dump(confs[2026]))
        c.update(year=y, id=f"espd{y % 100}", link=f"https://espd{y}.example.org/")
        c["timeline"] = [{"deadline": f"{y - 1}-11-14 23:59:59"}]
        confs[y] = c
    series[0]["confs"] = [confs[y] for y in sorted(confs) if y in (2022, 2024, 2026)]
    f.write_text(yaml.safe_dump(series, sort_keys=False))
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    stale = {"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "timezone_label": "AoE", "estimated": True}
    v["editions"].append({"year": 2027, "source_url": v["editions"][0]["source_url"], "verified": "2026-12-01", "deadlines": [stale]})
    p.write_text(yaml.safe_dump(v, sort_keys=False))

    assert main(["seed-deadlines", str(venues), str(root), "--today", "2026-12-10"]) == 0
    assert "dropped: espd 2027" in capsys.readouterr().out
    eds = editions(venues)
    assert sorted(eds) == [2026, 2028]
    assert eds[2028]["deadlines"][0]["due"] == "2027-11-14T23:59:59-12:00" and eds[2028]["deadlines"][0]["estimated"]

    before = p.read_text()
    assert main(["seed-deadlines", str(venues), str(root), "--today", "2026-12-11"]) == 0
    assert p.read_text() == before
    assert main(["validate", str(venues)]) == 0
