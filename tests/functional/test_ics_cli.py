"""Functional test: import -> seed-deadlines -> build-site writes calendar feeds (card #9)."""

import json
from pathlib import Path

import icalendar
import pytest
import yaml

from conftrack.cli import main
from conftrack.deadlines import CCF_BLOB

pytestmark = pytest.mark.functional
ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests/fixtures"


@pytest.fixture
def venues(tmp_path):
    d = tmp_path / "data/venues"
    d.mkdir(parents=True)
    (tmp_path / "data/taxonomy.yaml").write_text((ROOT / "data/taxonomy.yaml").read_text())
    assert main(["import-core", str(FIX / "core_sample.csv"), str(d)]) == 0
    p = d / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2026, "source_url": f"{CCF_BLOB}/conference/AI/espd.yml", "verified": "2025-10-01"}]
    v["categories"] = [{"node": "systems", "source_url": "https://x.org/cfp", "verified": "2025-10-01", "basis": "hand"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    assert main(["seed-deadlines", str(d), str(FIX / "ccfddl"), "--today", "2025-10-01"]) == 0
    return d


def build(venues, out):
    assert main(["build-site", str(venues), str(out), "--generated", "2025-10-01"]) == 0
    return {p.relative_to(out.parent / "ics").as_posix(): p.read_bytes() for p in sorted((out.parent / "ics").rglob("*.ics"))}


def test_build_site_writes_feeds_listed_in_the_data(venues, tmp_path):
    out = tmp_path / "site/venues.json"
    files = build(venues, out)
    assert "venues/espd.ics" in files and "areas/systems.ics" in files
    cal = icalendar.Calendar.from_ical(files["venues/espd.ics"])
    [event] = cal.walk("VEVENT")
    assert event.decoded("DTSTART").isoformat() == "2025-11-15T11:59:59+00:00"
    data = json.loads(out.read_text())
    assert "systems" in data["feeds"]["areas"] and "espd" in data["feeds"]["venues"]

    # Determinism: a rebuild gives the same bytes.
    assert build(venues, out) == files


def test_a_feed_no_longer_built_is_removed(venues, tmp_path):
    out = tmp_path / "site/venues.json"
    build(venues, out)
    stale = out.parent / "ics/venues/gone.ics"
    stale.write_text("BEGIN:VCALENDAR\r\n")
    keep = out.parent / "ics/README.txt"
    keep.write_text("not a feed")
    build(venues, out)
    assert not stale.exists() and keep.exists()
