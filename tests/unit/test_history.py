"""Unit tests for importing past editions and acceptance rates (card #12)."""

import copy
from datetime import date
from pathlib import Path

import yaml

from conftrack.deadlines import CCF_BLOB, seed_deadlines
from conftrack.history import seed_history
from conftrack.schema import validate_venue

TODAY = date(2026, 12, 11)
CONF = f"{CCF_BLOB}/conference/AR/espd.yml"
RATES = f"{CCF_BLOB}/accept_rates/AR/espd.yml"

SERIES = [
    {
        "title": "ESPD",
        "confs": [
            {
                "year": 2023,
                "link": "https://espd2023.example.org/",
                "timezone": "AoE",
                "timeline": [{"abstract_deadline": "2023-02-20 23:59:59", "deadline": "2023-02-27 23:59:59"}],
                "place": "Lisbon, Portugal",
            },
            {
                "year": 2024,
                "link": "https://espd2024.example.org/",
                "timezone": "CET",  # not a zone the importer can turn into an offset
                "timeline": [{"deadline": "2024-02-27 23:59:59"}],
                "place": "Oslo, Norway",
            },
            {
                "year": 2025,
                "link": "https://espd2025.example.org/",
                "timezone": "UTC-12",
                "timeline": [{"deadline": "TBD"}],
                "place": "Virtual",
            },
            {
                "year": 2026,
                "link": "https://espd2026.example.org/",
                "timezone": "AoE",
                "timeline": [{"deadline": "2026-02-27 23:59:59"}],
                "place": "TBD",
            },
            {
                "year": 2027,
                "link": "https://espd2027.example.org/",
                "timezone": "AoE",
                "timeline": [{"deadline": "2027-02-27 23:59:59"}],
                "place": "Kyoto, Japan",
            },
        ],
    }
]

ACCEPT = [
    {
        "title": "ESPD",
        "accept_rates": [
            {"year": 2023, "submitted": 400, "accepted": 100, "str": "25%", "rate": 0.25, "source": "https://espd.example.org/stats"},
            {"year": 2026, "submitted": 500, "accepted": 110, "str": "22%", "rate": 0.22, "source": "https://stats.example.com/espd"},
            {"year": 2022, "submitted": 300, "accepted": 90, "str": "30%", "rate": 0.3, "source": "https://stats.example.com/espd"},
            {"year": 2025, "submitted": 450, "accepted": 100, "str": "22%", "rate": 0.22},  # no source
        ],
    }
]


def ccf_root(tmp_path: Path, accept=ACCEPT, series=SERIES) -> Path:
    root = tmp_path / "ccf"
    (root / "conference/AR").mkdir(parents=True, exist_ok=True)
    (root / "conference/AR/espd.yml").write_text(yaml.safe_dump(series))
    if accept is not None:
        (root / "accept_rates/AR").mkdir(parents=True, exist_ok=True)
        (root / "accept_rates/AR/espd.yml").write_text(yaml.safe_dump(accept))
    return root


def venue(**edition_extra) -> dict:
    ed = {
        "year": 2027,
        "url": "https://espd2027.example.org/",
        "source_url": CONF,
        "verified": "2026-12-10",
        "deadlines": [{"kind": "paper", "due": "2027-02-27T23:59:59-12:00", "timezone_label": "AoE"}],
    }
    ed.update(edition_extra)
    return {
        "id": "espd",
        "name": "European Symposium on Programming Dragons",
        "acronym": "ESPD",
        "type": "conference",
        "ranks": [{"system": "core", "value": "A", "kind": "tier", "edition": "ICORE2026", "current": True, "source": "fixture"}],
        "editions": [ed],
    }


def by_year(v: dict) -> dict[int, dict]:
    return {e["year"]: e for e in v["editions"]}


def test_past_editions_with_dates_are_added_with_their_place_and_link(tmp_path):
    (v,), report = seed_history([venue()], ccf_root(tmp_path), TODAY)
    eds = by_year(v)
    assert eds[2023] == {
        "year": 2023,
        "url": "https://espd2023.example.org/",
        "location": "Lisbon, Portugal",
        "source_url": CONF,
        "verified": "2026-12-11",
        "deadlines": [
            {"kind": "abstract", "due": "2023-02-20T23:59:59-12:00", "timezone_label": "AoE"},
            {"kind": "paper", "due": "2023-02-27T23:59:59-12:00", "timezone_label": "AoE"},
        ],
        "acceptance": {"submitted": 400, "accepted": 100, "source_url": "https://espd.example.org/stats", "via_url": RATES},
    }
    assert report["added"] == ["espd 2023", "espd 2026"]
    validate_venue(v)  # raises VenueInvalid on any problem


def test_editions_are_kept_in_year_order(tmp_path):
    (v,), _ = seed_history([venue()], ccf_root(tmp_path), TODAY)
    assert [e["year"] for e in v["editions"]] == [2023, 2026, 2027]


def test_a_placeholder_place_is_not_recorded_as_a_location(tmp_path):
    (v,), _ = seed_history([venue()], ccf_root(tmp_path), TODAY)
    assert "location" not in by_year(v)[2026]


def test_existing_edition_gets_a_missing_location_but_keeps_its_own(tmp_path):
    (v,), _ = seed_history([venue()], ccf_root(tmp_path), TODAY)
    assert by_year(v)[2027]["location"] == "Kyoto, Japan"
    (v,), _ = seed_history([venue(location="Osaka, Japan")], ccf_root(tmp_path), TODAY)
    assert by_year(v)[2027]["location"] == "Osaka, Japan"


def test_guard_an_edition_with_no_dates_is_not_added(tmp_path):
    """Seeding would otherwise "estimate" deadlines for a past edition with only TBD."""
    (v,), report = seed_history([venue()], ccf_root(tmp_path), TODAY)
    assert 2025 not in by_year(v)
    assert "espd 2025" in report["no_dates"]


def test_guard_an_unknown_time_zone_skips_the_edition_and_reports_it(tmp_path):
    (v,), report = seed_history([venue()], ccf_root(tmp_path), TODAY)
    assert 2024 not in by_year(v)
    assert report["bad_timezone"] == ["espd 2024"]


def test_guard_future_editions_are_left_to_seed_deadlines(tmp_path):
    series = copy.deepcopy(SERIES)
    series[0]["confs"].append({"year": 2028, "timezone": "AoE", "timeline": [{"deadline": "2028-02-27 23:59:59"}], "place": "Rome"})
    (v,), _ = seed_history([venue()], ccf_root(tmp_path, series=series), TODAY)
    assert 2028 not in by_year(v)


def test_acceptance_without_an_edition_or_a_source_is_reported_not_placed(tmp_path):
    (v,), report = seed_history([venue()], ccf_root(tmp_path), TODAY)
    assert all("acceptance" not in e for y, e in by_year(v).items() if y != 2023 and y != 2026)
    assert report["acceptance_unplaced"] == ["espd 2022"]
    assert report["acceptance_unsourced"] == ["espd 2025"]


def test_guard_impossible_acceptance_counts_are_refused(tmp_path):
    accept = copy.deepcopy(ACCEPT)
    accept[0]["accept_rates"][0]["accepted"] = 401
    (v,), report = seed_history([venue()], ccf_root(tmp_path, accept=accept), TODAY)
    assert "acceptance" not in by_year(v)[2023]
    assert report["acceptance_invalid"] == ["espd 2023"]


def test_a_venue_without_an_acceptance_file_still_gets_history(tmp_path):
    (v,), _ = seed_history([venue()], ccf_root(tmp_path, accept=None), TODAY)
    assert 2023 in by_year(v) and "acceptance" not in by_year(v)[2023]


def test_venues_without_a_ccf_edition_are_left_alone(tmp_path):
    v = venue()
    v["editions"][0]["source_url"] = "https://espd2027.example.org/cfp"
    updated, _ = seed_history([v], ccf_root(tmp_path), TODAY)
    assert updated == []


def test_rerun_changes_nothing_and_keeps_verified_dates(tmp_path):
    root = ccf_root(tmp_path)
    (v,), _ = seed_history([venue()], root, TODAY)
    updated, _ = seed_history([v], root, date(2027, 1, 5))
    assert updated == []


def test_input_is_not_modified_and_output_is_deterministic(tmp_path):
    root = ccf_root(tmp_path)
    v = venue()
    before = copy.deepcopy(v)
    a = seed_history([v], root, TODAY)
    b = seed_history([copy.deepcopy(before)], root, TODAY)
    assert v == before and a == b


def test_seed_deadlines_leaves_imported_history_unchanged(tmp_path):
    """The two importers must agree, or each run would undo the other."""
    root = ccf_root(tmp_path)
    (v,), _ = seed_history([venue()], root, TODAY)
    updated, report = seed_deadlines([v], root, TODAY)
    assert updated == [] and report["unchanged"] == ["espd"]


def test_an_estimated_newest_edition_not_in_the_series_still_finds_it(tmp_path):
    """seed_deadlines adds next year's estimate under the same source; ccf-deadlines has no such year yet."""
    v = venue()
    v["editions"].append({"year": 2028, "source_url": CONF, "verified": "2026-12-10",
                          "deadlines": [{"kind": "paper", "due": "2028-02-27T23:59:59-12:00", "estimated": True}]})
    (v,), report = seed_history([v], ccf_root(tmp_path), TODAY)
    assert report["added"] == ["espd 2023", "espd 2026"]
