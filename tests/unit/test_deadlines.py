"""Unit tests for seeding deadlines from ccf-deadlines and checking them (card #7)."""

from datetime import date, datetime
from pathlib import Path

import pytest

from conftrack.deadlines import (
    CCF_BLOB,
    UnknownTimezone,
    apply_checks,
    check_deadlines,
    date_on_page,
    edition_gap,
    seed_deadlines,
    timeline_deadlines,
    utc_offset,
)
from conftrack.schema import validate_venue

TODAY = date(2026, 12, 10)


# --- time zones -------------------------------------------------------------


@pytest.mark.parametrize(
    ("tz", "offset"),
    [("AoE", "-12:00"), ("UTC-12", "-12:00"), ("UTC", "+00:00"), ("UTC+0", "+00:00"), ("UTC+8", "+08:00"), ("UTC-7", "-07:00")],
)
def test_fixed_time_zones_become_offsets(tz, offset):
    assert utc_offset(tz, datetime(2026, 1, 15, 23, 59)) == offset


def test_pacific_time_follows_daylight_saving():
    assert utc_offset("PT", datetime(2026, 1, 15, 23, 59)) == "-08:00"
    assert utc_offset("PT", datetime(2026, 7, 15, 23, 59)) == "-07:00"


def test_guard_unknown_time_zone_is_refused_not_guessed():
    with pytest.raises(UnknownTimezone, match="CET"):
        utc_offset("CET", datetime(2026, 1, 15))


# --- one timeline -------------------------------------------------------------


def test_timeline_maps_kinds_labels_and_offsets_in_time_order():
    conf = {
        "timezone": "AoE",
        "timeline": [
            {"deadline": "2026-02-07 23:59:59", "abstract_deadline": "2026-01-31 23:59:59", "comment": "Round 2"},
            {
                "deadline": "2025-10-10 23:59:59",
                "abstract_deadline": "2025-10-03 23:59:59",
                "rebuttal_deadline": "2025-12-01 23:59:59",
                "decision_deadline": "2025-12-20 23:59:59",
                "comment": "Round 1",
            },
        ],
    }
    out, tbd = timeline_deadlines(conf)
    assert tbd == 0
    assert [(d["kind"], d["due"], d.get("label")) for d in out] == [
        ("abstract", "2025-10-03T23:59:59-12:00", "Round 1"),
        ("paper", "2025-10-10T23:59:59-12:00", "Round 1"),
        ("rebuttal-end", "2025-12-01T23:59:59-12:00", "Round 1"),
        ("notification", "2025-12-20T23:59:59-12:00", "Round 1"),
        ("abstract", "2026-01-31T23:59:59-12:00", "Round 2"),
        ("paper", "2026-02-07T23:59:59-12:00", "Round 2"),
    ]
    assert all(d["timezone_label"] == "AoE" for d in out)


def test_tbd_dates_are_skipped_and_counted():
    out, tbd = timeline_deadlines({"timezone": "AoE", "timeline": [{"deadline": "TBD", "abstract_deadline": "TBD"}]})
    assert out == [] and tbd == 2


def test_guard_malformed_date_is_refused():
    with pytest.raises(ValueError, match="2026-13-40"):
        timeline_deadlines({"timezone": "AoE", "timeline": [{"deadline": "2026-13-40 23:59:59"}]})


# --- seeding venues -----------------------------------------------------------

CCF = """
- title: ESPD
  description: Example Symposium on Processor Design
  confs:
    - year: 2026
      id: espd26
      link: https://espd2026.example.org/
      timeline:
        - abstract_deadline: '2025-11-07 23:59:59'
          deadline: '2025-11-14 23:59:59'
      timezone: AoE
    - year: 2027
      id: espd27
      link: https://espd2027.example.org/
      timeline:
        - deadline: '{d27}'
      timezone: AoE
"""


def ccf_root(tmp_path: Path, d27: str = "2027-03-01 23:59:59") -> Path:
    f = tmp_path / "ccf/conference/AR/espd.yml"
    f.parent.mkdir(parents=True)
    f.write_text(CCF.format(d27=d27))
    return tmp_path / "ccf"


def venue(year: int = 2027, url: str = "https://espd2027.example.org/", **extra) -> dict:
    ed = {"year": year, "url": url, "source_url": f"{CCF_BLOB}/conference/AR/espd.yml", "verified": "2026-12-01", **extra}
    return {
        "id": "espd",
        "name": "Example Symposium on Processor Design",
        "acronym": "ESPD",
        "type": "conference",
        "ranks": [{"system": "core", "value": "A*", "kind": "tier", "edition": "ICORE2026", "current": True, "source": "fixture"}],
        "editions": [ed],
    }


def test_seed_writes_the_edition_year_deadlines_and_marks_them_read_today(tmp_path):
    updated, report = seed_deadlines([venue()], ccf_root(tmp_path), TODAY)
    ed = updated[0]["editions"][0]
    assert [d["due"] for d in ed["deadlines"]] == ["2027-03-01T23:59:59-12:00"]
    assert ed["verified"] == "2026-12-10"
    assert report["seeded"] == ["espd"]
    validate_venue(updated[0])


def test_seed_leaves_venues_without_a_ccf_edition_alone(tmp_path):
    v = venue()
    v["editions"][0]["source_url"] = "https://www.wikidata.org/wiki/Q1"
    updated, report = seed_deadlines([v], ccf_root(tmp_path), TODAY)
    assert updated == [] and report["seeded"] == []


def test_all_passed_newest_edition_gets_an_estimated_next_edition(tmp_path):
    # ccf-deadlines lists 2027 but without dates, so 2027 is projected from 2026.
    updated, report = seed_deadlines([venue(2026, "https://espd2026.example.org/")], ccf_root(tmp_path, d27="TBD"), TODAY)
    eds = {e["year"]: e for e in updated[0]["editions"]}
    assert [d["due"] for d in eds[2026]["deadlines"]] == ["2025-11-07T23:59:59-12:00", "2025-11-14T23:59:59-12:00"]
    nxt = eds[2027]
    assert nxt["url"] == "https://espd2027.example.org/"
    assert [(d["kind"], d["due"], d["estimated"]) for d in nxt["deadlines"]] == [
        ("abstract", "2026-11-07T23:59:59-12:00", True),
        ("paper", "2026-11-14T23:59:59-12:00", True),
    ]
    assert report["estimated"] == ["espd"]
    validate_venue(updated[0])


def test_next_edition_takes_real_dates_when_ccf_deadlines_has_them(tmp_path):
    updated, report = seed_deadlines([venue(2026, "https://espd2026.example.org/")], ccf_root(tmp_path), TODAY)
    nxt = updated[0]["editions"][-1]
    assert nxt["year"] == 2027 and nxt["url"] == "https://espd2027.example.org/"
    assert [(d["due"], d.get("estimated")) for d in nxt["deadlines"]] == [("2027-03-01T23:59:59-12:00", None)]
    assert report["seeded"] == ["espd"]


def test_undated_edition_is_estimated_from_the_year_before(tmp_path):
    updated, report = seed_deadlines([venue()], ccf_root(tmp_path, d27="TBD"), TODAY)
    ds = updated[0]["editions"][0]["deadlines"]
    assert [(d["due"], d["estimated"]) for d in ds] == [("2026-11-07T23:59:59-12:00", True), ("2026-11-14T23:59:59-12:00", True)]
    assert report["estimated"] == ["espd"]


def test_estimates_never_overwrite_an_edition_that_exists(tmp_path):
    v = venue(2026, "https://espd2026.example.org/")
    v["editions"].append({"year": 2027, "source_url": "https://espd2027.example.org/cfp", "verified": "2026-12-01"})
    updated, _ = seed_deadlines([v], ccf_root(tmp_path), TODAY)
    assert updated[0]["editions"][1] == v["editions"][1]


def test_leap_day_estimate_moves_to_february_28(tmp_path):
    root = tmp_path / "leap"
    f = root / "conference/AR/espd.yml"
    f.parent.mkdir(parents=True)
    f.write_text(CCF.replace("2025-11-14 23:59:59", "2024-02-29 23:59:59").replace("2025-11-07", "2024-02-20").format(d27="TBD"))
    updated, _ = seed_deadlines([venue()], root, TODAY)
    assert updated[0]["editions"][0]["deadlines"][-1]["due"] == "2025-02-28T23:59:59-12:00"


def test_guard_checked_deadlines_are_never_overwritten(tmp_path):
    checked = [{"kind": "paper", "due": "2027-03-02T23:59:59-12:00", "source_url": "https://espd2027.example.org/cfp", "verified": "2026-12-09"}]
    v = venue(deadlines=checked)
    updated, report = seed_deadlines([v], ccf_root(tmp_path), TODAY)
    assert updated == [] and report["kept_checked"] == ["espd"]


def test_guard_missing_ccf_file_is_reported_not_skipped_silently(tmp_path):
    v = venue()
    v["editions"][0]["source_url"] = f"{CCF_BLOB}/conference/AR/gone.yml"
    updated, report = seed_deadlines([v], ccf_root(tmp_path), TODAY)
    assert updated == [] and report["missing"] == ["espd"]


@pytest.mark.parametrize("d27", ["2027-03-01 23:59:59", "TBD"])
def test_seeding_is_deterministic_and_idempotent(tmp_path, d27):
    root = ccf_root(tmp_path, d27=d27)
    a, _ = seed_deadlines([venue(2026, "https://espd2026.example.org/")], root, TODAY)
    b, _ = seed_deadlines([venue(2026, "https://espd2026.example.org/")], root, TODAY)
    assert a == b
    again, report = seed_deadlines(a, root, TODAY)
    assert again == [] and report["unchanged"] == ["espd"]


# --- checking against the venue's own page -----------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Paper submission: November 14, 2025 (AoE)",
        "Submission deadline: Nov. 14th, 2025",
        "Full papers due 14 November 2025",
        "Deadline: Friday, 14 Nov 2025",
        "Submission 2025-11-14",
        "Papers due Sept 14 and Nov 14",
    ],
)
def test_a_date_is_found_in_common_written_forms(text):
    assert date_on_page(date(2025, 11, 14), text)


@pytest.mark.parametrize(
    "text",
    ["November 4, 2025", "November 141", "Nov 14, 2024", "14 October 2025", "2025-11-15", "Room 1114"],
)
def test_a_date_is_not_found_in_near_misses(text):
    assert not date_on_page(date(2025, 11, 14), text)


def test_apply_checks_marks_found_dates_with_the_page_and_leaves_the_rest():
    v = venue(deadlines=[
        {"kind": "abstract", "due": "2027-02-22T23:59:59-12:00", "timezone_label": "AoE"},
        {"kind": "paper", "due": "2027-03-01T23:59:59-12:00", "timezone_label": "AoE"},
    ])
    checks = {"espd": {"year": 2027, "page": "https://espd2027.example.org/cfp", "found": ["2027-03-01T23:59:59-12:00"]}}
    updated, report = apply_checks([v], checks, "2026-12-10")
    ds = updated[0]["editions"][0]["deadlines"]
    assert "source_url" not in ds[0]
    assert ds[1]["source_url"] == "https://espd2027.example.org/cfp" and ds[1]["verified"] == "2026-12-10"
    assert report == {"checked": ["espd"], "skipped": []}
    validate_venue(updated[0])


def test_guard_apply_checks_ignores_a_date_the_venue_does_not_have():
    v = venue(deadlines=[{"kind": "paper", "due": "2027-03-01T23:59:59-12:00"}])
    checks = {"espd": {"year": 2027, "page": "https://x.org/cfp", "found": ["2027-03-09T23:59:59-12:00"]}}
    updated, report = apply_checks([v], checks, "2026-12-10")
    assert updated == [] and report["skipped"] == ["espd"]


def test_guard_a_deadline_source_needs_its_checked_date():
    from conftrack.schema import VenueInvalid

    v = venue(deadlines=[{"kind": "paper", "due": "2027-03-01T23:59:59-12:00", "source_url": "https://x.org/cfp"}])
    with pytest.raises(VenueInvalid, match="verified"):
        validate_venue(v)


def test_guard_an_estimate_is_never_projected_again(tmp_path):
    v = venue(deadlines=[{"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "estimated": True}])
    updated, _ = seed_deadlines([v], ccf_root(tmp_path, d27="TBD"), TODAY)
    years = [e["year"] for e in (updated[0] if updated else v)["editions"]]
    assert years == [2027]


def test_next_edition_is_projected_once_submission_closes_even_with_later_dates_ahead(tmp_path):
    # Paper deadline passed; notification still ahead. The next call is what matters to an author.
    root = tmp_path / "ccf"
    f = root / "conference/AR/espd.yml"
    f.parent.mkdir(parents=True)
    f.write_text(CCF.format(d27="2026-11-01 23:59:59").replace("- deadline: '2026-11-01 23:59:59'",
                 "- deadline: '2026-11-01 23:59:59'\n          decision_deadline: '2027-02-01 23:59:59'"))
    updated, report = seed_deadlines([venue()], root, TODAY)
    eds = {e["year"]: e for e in updated[0]["editions"]}
    assert [d["kind"] for d in eds[2027]["deadlines"]] == ["paper", "notification"]
    assert [(d["kind"], d["due"], d["estimated"]) for d in eds[2028]["deadlines"]] == [
        ("paper", "2027-11-01T23:59:59-12:00", True),
        ("notification", "2028-02-01T23:59:59-12:00", True),
    ]


def test_a_projected_edition_is_not_reported_missing_on_the_next_run(tmp_path):
    root = ccf_root(tmp_path, d27="2026-11-01 23:59:59")
    first, r1 = seed_deadlines([venue()], root, TODAY)
    assert r1["estimated"] == ["espd"]
    again, r2 = seed_deadlines(first, root, TODAY)
    assert again == [] and r2["unchanged"] == ["espd"] and r2["missing"] == []


def test_ccf_dates_replace_an_earlier_estimate(tmp_path):
    v = venue(deadlines=[{"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "estimated": True}])
    updated, report = seed_deadlines([v], ccf_root(tmp_path, d27="2027-03-01 23:59:59"), TODAY)
    assert updated[0]["editions"][0]["deadlines"] == [
        {"kind": "paper", "due": "2027-03-01T23:59:59-12:00", "timezone_label": "AoE"}
    ]
    assert report["seeded"] == ["espd"]


# --- venues held every other year (card #21) ---------------------------------

BIENNIAL = """
- title: EBCV
  description: Example Biennial Conference on Vision
  confs:
    - year: 2022
      id: ebcv22
      link: https://ebcv2022.example.org/
      timeline:
        - deadline: '2022-03-07 23:59:59'
      timezone: AoE
    - year: 2024
      id: ebcv24
      link: https://ebcv2024.example.org/
      timeline:
        - abstract_deadline: '2024-02-29 23:59:59'
          deadline: '2024-03-07 23:59:59'
      timezone: AoE
    - year: 2026
      id: ebcv26
      link: https://ebcv2026.example.org/
      timeline:
        - abstract_deadline: '{a26}'
          deadline: '{d26}'
      timezone: AoE
"""


def biennial_root(tmp_path: Path, a26: str = "2026-02-26 23:59:59", d26: str = "2026-03-05 23:59:59") -> Path:
    f = tmp_path / "ccf/conference/AI/ebcv.yml"
    f.parent.mkdir(parents=True)
    f.write_text(BIENNIAL.format(a26=a26, d26=d26))
    return tmp_path / "ccf"


def bvenue(*eds: dict) -> dict:
    v = venue()
    v.update(id="ebcv", name="Example Biennial Conference on Vision", acronym="EBCV")
    src = f"{CCF_BLOB}/conference/AI/ebcv.yml"
    v["editions"] = [{"source_url": src, "verified": "2026-12-01", **e} for e in eds]
    return v


@pytest.mark.parametrize(
    ("years", "gap"),
    [
        ([2022, 2024, 2026], 2),
        ([2026, 2022, 2024, 2024], 2),  # order and repeats do not matter
        ([2021, 2022, 2023], 1),
        ([2024, 2026], 1),  # two editions are not a pattern
        ([2019, 2021, 2022, 2024], 1),  # mixed gaps: treated as yearly
        ([2025], 1),
    ],
)
def test_edition_gap_is_two_only_for_a_steady_every_other_year_history(years, gap):
    assert edition_gap({"confs": [{"year": y} for y in years]}) == gap


def test_every_other_year_venue_is_projected_two_years_on_not_one(tmp_path):
    updated, report = seed_deadlines([bvenue({"year": 2026, "url": "https://ebcv2026.example.org/"})], biennial_root(tmp_path), TODAY)
    eds = {e["year"]: e for e in updated[0]["editions"]}
    assert sorted(eds) == [2026, 2028]
    assert [(d["kind"], d["due"], d["estimated"]) for d in eds[2028]["deadlines"]] == [
        ("abstract", "2028-02-26T23:59:59-12:00", True),
        ("paper", "2028-03-05T23:59:59-12:00", True),
    ]
    assert report["estimated"] == ["ebcv"]
    validate_venue(updated[0])


def test_undated_every_other_year_edition_is_estimated_from_two_years_before(tmp_path):
    # Like ICCV 2027: listed without dates; the edition before it is 2025, not 2026.
    root = biennial_root(tmp_path, a26="TBD", d26="TBD")
    updated, report = seed_deadlines([bvenue({"year": 2026, "url": "https://ebcv2026.example.org/"})], root, TODAY)
    ds = updated[0]["editions"][0]["deadlines"]
    # 29 February 2024 has no 2026 counterpart, so it moves to the 28th.
    assert [(d["due"], d["estimated"]) for d in ds] == [("2026-02-28T23:59:59-12:00", True), ("2026-03-07T23:59:59-12:00", True)]
    assert report["estimated"] == ["ebcv"]


def test_an_estimated_edition_off_the_cadence_is_dropped_and_reported(tmp_path):
    # Like ECCV 2027: projected by an earlier run that assumed a yearly venue.
    real = {"year": 2026, "url": "https://ebcv2026.example.org/"}
    stale = {"year": 2027, "deadlines": [{"kind": "paper", "due": "2027-03-05T23:59:59-12:00", "timezone_label": "AoE", "estimated": True}]}
    updated, report = seed_deadlines([bvenue(real, stale)], biennial_root(tmp_path), TODAY)
    assert [e["year"] for e in updated[0]["editions"]] == [2026, 2028]
    assert report["dropped"] == ["ebcv 2027"]


def test_every_other_year_seeding_is_idempotent_and_keeps_the_checked_date(tmp_path):
    root = biennial_root(tmp_path)
    first, _ = seed_deadlines([bvenue({"year": 2026, "url": "https://ebcv2026.example.org/"})], root, TODAY)
    later = date(2026, 12, 20)
    again, report = seed_deadlines(first, root, later)
    assert again == [] and report["unchanged"] == ["ebcv"] and report["dropped"] == []


def test_guard_an_off_cadence_edition_with_any_real_date_is_kept(tmp_path):
    real = {"year": 2026, "url": "https://ebcv2026.example.org/"}
    typed = {"year": 2027, "deadlines": [{"kind": "paper", "due": "2027-03-05T23:59:59-12:00", "timezone_label": "AoE"}]}
    updated, report = seed_deadlines([bvenue(real, typed)], biennial_root(tmp_path), TODAY)
    out = updated[0] if updated else bvenue(real, typed)
    assert typed in [{k: e[k] for k in typed} for e in out["editions"]]
    assert report["dropped"] == []


def test_a_yearly_venue_still_projects_one_year_on(tmp_path):
    # The ESPD fixture lists 2026 and 2027 only: no every-other-year pattern.
    updated, _ = seed_deadlines([venue(2026, "https://espd2026.example.org/")], ccf_root(tmp_path, d27="TBD"), TODAY)
    assert [e["year"] for e in updated[0]["editions"]] == [2026, 2027]


# --- WikiCFP dates are a fourth standing (card #18) ----------------------------

WIKICFP_EVENT = "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=900027"


def wikicfp_date(due: str = "2027-03-03T23:59:59-12:00", kind: str = "paper") -> dict:
    return {"kind": kind, "due": due, "timezone_label": "AoE (assumed)", "source_url": WIKICFP_EVENT,
            "verified": "2026-12-09", "basis": "wikicfp"}


def test_a_wikicfp_date_does_not_stop_ccf_deadlines_from_reseeding(tmp_path):
    # Only a date found on the venue's own page blocks a refresh; one from WikiCFP does not.
    updated, report = seed_deadlines([venue(deadlines=[wikicfp_date()])], ccf_root(tmp_path), TODAY)
    assert report["seeded"] == ["espd"]
    assert [d["due"] for d in updated[0]["editions"][0]["deadlines"]] == ["2027-03-01T23:59:59-12:00"]


def test_a_wikicfp_date_is_looked_for_on_the_venue_page():
    from conftrack.linkcheck import Page

    v = venue(deadlines=[wikicfp_date()])
    cfp = "https://espd2027.example.org/"
    pages = {"https://espd2027.example.org/robots.txt": Page(404, "", ""), cfp: Page(200, cfp, "Papers due March 3, 2027")}
    found = check_deadlines([v], pages.__getitem__)
    assert found["espd"]["found"] == ["2027-03-03T23:59:59-12:00"]


def test_a_wikicfp_date_found_on_the_venue_page_becomes_checked():
    v = venue(deadlines=[wikicfp_date()])
    checks = {"espd": {"year": 2027, "page": "https://espd2027.example.org/cfp", "found": ["2027-03-03T23:59:59-12:00"]}}
    updated, _ = apply_checks([v], checks, "2026-12-10")
    d = updated[0]["editions"][0]["deadlines"][0]
    assert d["source_url"] == "https://espd2027.example.org/cfp" and "basis" not in d
    validate_venue(updated[0])


def test_a_projection_from_wikicfp_dates_is_plainly_estimated(tmp_path):
    v = venue(2026, "https://espd2026.example.org/", deadlines=[wikicfp_date("2025-11-14T23:59:59-12:00")])
    root = tmp_path / "ccf"
    (root / "conference/AR").mkdir(parents=True)
    (root / "conference/AR/espd.yml").write_text(CCF.replace("    - year: 2027", "    - year: 2020").format(d27="TBD")
                                                 .replace("'2025-11-07 23:59:59'", "TBD").replace("'2025-11-14 23:59:59'", "TBD"))
    updated, _ = seed_deadlines([v], root, TODAY)
    nxt = {e["year"]: e for e in updated[0]["editions"]}
    for d in nxt[2027]["deadlines"]:
        assert d["estimated"] and "basis" not in d and "source_url" not in d


def test_a_projection_wikicfp_has_dated_is_left_alone_not_reported_missing(tmp_path):
    # ccf-deadlines has no 2028 entry; WikiCFP has dated the edition this module projected.
    v = venue(2028, "https://espd2028.example.org/", deadlines=[wikicfp_date("2028-03-03T23:59:59-12:00")])
    updated, report = seed_deadlines([v], ccf_root(tmp_path), TODAY)
    assert updated == [] and report["missing"] == []
