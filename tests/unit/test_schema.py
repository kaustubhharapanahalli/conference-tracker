"""Unit tests for the venue schema and validator (card #3)."""

import copy

import pytest

from conftrack.schema import VenueInvalid, validate_venue, validate_collection

MINIMAL = {"id": "micro", "name": "International Symposium on Microarchitecture", "type": "conference"}

FULL = {
    "id": "neurips",
    "name": "Advances in Neural Information Processing Systems",
    "acronym": "NeurIPS",
    "type": "conference",
    "url": "https://neurips.cc",
    "categories": [{"area": "ai-ml", "subfield": "machine-learning"}],
    "for_codes": ["4611"],
    "core": {"id": 98, "flag_yes_no": "Yes"},
    "ranks": [
        {"system": "core", "value": "A*", "kind": "tier", "edition": "ICORE2026", "current": True,
         "raw": "A*", "source": "CORE portal export"},
        {"system": "h5-index", "value": 371, "year": 2025, "source": "https://scholar.google.com"},
    ],
    "tracks": [{"kind": "datasets-benchmarks", "name": "Datasets and Benchmarks", "accepts_software": True}],
    "editions": [
        {
            "year": 2026,
            "location": "Somewhere",
            "start": "2026-12-06",
            "end": "2026-12-12",
            "review_model": "double-blind",
            "deadlines": [
                {"kind": "abstract", "due": "2026-05-11T23:59:00-12:00", "timezone_label": "AoE"},
                {"kind": "paper", "due": "2026-05-15T23:59:00-12:00", "timezone_label": "AoE"},
                {"kind": "notification", "due": "2026-09-25T00:00:00+00:00", "estimated": True},
            ],
            "source_url": "https://neurips.cc/Conferences/2026/Dates",
            "verified": "2026-11-19",
        }
    ],
}


def test_minimal_venue_is_valid():
    validate_venue(MINIMAL)


def test_full_venue_is_valid():
    validate_venue(FULL)


@pytest.mark.parametrize("field", ["id", "name", "type"])
def test_missing_required_field_raises(field):
    v = dict(MINIMAL)
    del v[field]
    with pytest.raises(VenueInvalid, match=field):
        validate_venue(v)


@pytest.mark.parametrize("bad_id", ["MICRO", "micro conf", "-micro", "micro-", ""])
def test_bad_id_raises(bad_id):
    with pytest.raises(VenueInvalid):
        validate_venue({**MINIMAL, "id": bad_id})


def test_unknown_type_raises():
    with pytest.raises(VenueInvalid):
        validate_venue({**MINIMAL, "type": "symposium"})


def test_unknown_top_level_field_raises():
    """Guard: a typo'd field name must not be silently ignored."""
    with pytest.raises(VenueInvalid, match="dedline"):
        validate_venue({**MINIMAL, "dedline": "2027-01-01"})


def test_deadline_without_utc_offset_raises():
    """Guard: a deadline with no timezone is ambiguous by up to 26 hours."""
    v = copy.deepcopy(FULL)
    v["editions"][0]["deadlines"][0]["due"] = "2026-05-11T23:59:00"
    with pytest.raises(VenueInvalid):
        validate_venue(v)


def test_edition_requires_source_url():
    """Guard: every deadline must be traceable to where it was read."""
    v = copy.deepcopy(FULL)
    del v["editions"][0]["source_url"]
    with pytest.raises(VenueInvalid, match="source_url"):
        validate_venue(v)


def test_rank_requires_source():
    v = copy.deepcopy(FULL)
    del v["ranks"][1]["source"]
    with pytest.raises(VenueInvalid, match="source"):
        validate_venue(v)


def test_unknown_rank_system_raises():
    v = copy.deepcopy(FULL)
    v["ranks"][0]["system"] = "csrankings"
    with pytest.raises(VenueInvalid):
        validate_venue(v)


def test_deadlines_out_of_order_raise():
    """Guard: a paper deadline before the abstract deadline is a data-entry error."""
    v = copy.deepcopy(FULL)
    v["editions"][0]["deadlines"][1]["due"] = "2026-05-01T23:59:00-12:00"
    with pytest.raises(VenueInvalid, match="order"):
        validate_venue(v)


def test_order_is_compared_in_absolute_time():
    """23:59 AoE on day D is later than 10:00 UTC on day D+1."""
    v = copy.deepcopy(FULL)
    dl = v["editions"][0]["deadlines"]
    dl[0]["due"] = "2026-05-11T23:59:00-12:00"
    dl[1]["due"] = "2026-05-12T10:00:00+00:00"
    with pytest.raises(VenueInvalid, match="order"):
        validate_venue(v)


def test_edition_end_before_start_raises():
    v = copy.deepcopy(FULL)
    v["editions"][0]["end"] = "2026-12-01"
    with pytest.raises(VenueInvalid, match="end"):
        validate_venue(v)


def test_more_than_one_current_core_rank_raises():
    v = copy.deepcopy(FULL)
    v["ranks"].append({**v["ranks"][0], "edition": "CORE2023"})
    with pytest.raises(VenueInvalid, match="current"):
        validate_venue(v)


def test_collection_rejects_duplicate_ids():
    with pytest.raises(VenueInvalid, match="duplicate"):
        validate_collection([MINIMAL, dict(MINIMAL)])


def test_collection_rejects_duplicate_core_ids():
    a = {**MINIMAL, "core": {"id": 1}}
    b = {**MINIMAL, "id": "other", "core": {"id": 1}}
    with pytest.raises(VenueInvalid, match="core"):
        validate_collection([a, b])


def test_collection_accepts_distinct_venues():
    validate_collection([MINIMAL, FULL])
