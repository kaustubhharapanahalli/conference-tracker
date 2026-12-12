"""Unit tests for the pull-request source check (card #19)."""

import copy
import datetime

import pytest

from conftrack.sourcecheck import Problem, check_sources

BASE = {
    "id": "demo",
    "name": "Demo Conference",
    "acronym": "DEMO",
    "type": "conference",
    "homepage": {"url": "https://demo.example.org", "source_url": "https://demo.example.org", "verified": "2026-12-01"},
    "categories": [
        {"node": "machine-learning", "source_url": "https://demo.example.org/cfp", "verified": "2026-12-01", "basis": "hand"}
    ],
    "for_codes": ["4611"],
    "core": {"id": 7},
    "ranks": [{"system": "core", "value": "A", "edition": "ICORE2026", "current": True, "source": "ICORE"}],
    "editions": [
        {
            "year": 2027,
            "source_url": "https://demo.example.org/2027",
            "verified": "2026-12-01",
            "deadlines": [
                {"kind": "abstract", "due": "2027-01-10T23:59:00-12:00"},
                {"kind": "paper", "due": "2027-01-17T23:59:00-12:00"},
            ],
        }
    ],
}

JOURNAL = {
    "id": "demo-journal",
    "name": "Demo Journal",
    "type": "journal",
    "journal": {"rolling": True, "source_url": "https://journal.example.org", "verified": "2026-12-01"},
}


def run(base_venue, head_venue, name="demo.yaml"):
    base = {} if base_venue is None else {name: base_venue}
    head = {} if head_venue is None else {name: head_venue}
    return check_sources(base, head)


def rules(problems):
    return [(p.path, p.rule) for p in problems]


@pytest.fixture
def head():
    return copy.deepcopy(BASE)


# --- unchanged trees and determinism -------------------------------------------------


def test_unchanged_tree_has_no_problems():
    assert run(BASE, copy.deepcopy(BASE)) == []


def test_determinism_same_input_same_output_regardless_of_file_order(head):
    head["name"] = "Renamed"
    head["editions"][0]["deadlines"][1]["due"] = "2027-01-18T23:59:00-12:00"
    other = copy.deepcopy(JOURNAL)
    other["journal"]["rolling"] = False
    base = {"demo.yaml": BASE, "demo-journal.yaml": JOURNAL}
    pr = {"demo.yaml": head, "demo-journal.yaml": other}
    first = check_sources(base, pr)
    again = check_sources(dict(reversed(list(base.items()))), dict(reversed(list(pr.items()))))
    assert first == again
    assert first == sorted(first)
    assert len(first) == 3


def test_problem_message_names_file_path_and_rule():
    p = Problem("demo.yaml", "editions[year=2027]", "missing-source", "has no source_url")
    assert str(p) == "demo.yaml: editions[year=2027]: [missing-source] has no source_url"


# --- rule: every added or changed item has a source ----------------------------------


def test_added_edition_without_source_fails(head):
    head["editions"].append({"year": 2028, "deadlines": [{"kind": "paper", "due": "2028-01-17T23:59:00-12:00"}]})
    assert rules(run(BASE, head)) == [
        ("editions[year=2028]", "missing-source"),
        ("editions[year=2028]/deadlines[kind=paper]", "missing-source"),
    ]


def test_added_edition_with_source_passes(head):
    head["editions"].append(
        {
            "year": 2028,
            "source_url": "https://demo.example.org/2028",
            "verified": "2026-12-11",
            "deadlines": [{"kind": "paper", "due": "2028-01-17T23:59:00-12:00"}],
        }
    )
    assert run(BASE, head) == []


def test_source_url_without_verified_fails(head):
    head["editions"].append({"year": 2028, "source_url": "https://demo.example.org/2028"})
    assert rules(run(BASE, head)) == [("editions[year=2028]", "missing-source")]


def test_added_track_without_source_fails(head):
    head["tracks"] = [{"kind": "main", "url": "https://demo.example.org/main"}]
    assert rules(run(BASE, head)) == [("tracks[kind=main]", "missing-source")]


def test_added_track_with_source_passes(head):
    head["tracks"] = [{"kind": "main", "source_url": "https://demo.example.org/main", "verified": "2026-12-11"}]
    assert run(BASE, head) == []


def test_added_category_without_source_fails(head):
    head["categories"].append({"node": "deep-learning", "basis": "hand"})
    assert rules(run(BASE, head)) == [("categories[node=deep-learning]", "missing-source")]


def test_added_homepage_without_verified_fails():
    base = copy.deepcopy(BASE)
    del base["homepage"]
    head = copy.deepcopy(base)
    head["homepage"] = {"url": "https://demo.example.org", "source_url": "https://demo.example.org"}
    assert rules(run(base, head)) == [("homepage", "missing-source")]


def test_unknown_list_of_items_is_checked_generically():
    """Keys the check does not know by name (special issues) are still checked."""
    head = copy.deepcopy(JOURNAL)
    head["special_issues"] = [{"title": "Graphs", "due": "2027-03-01T23:59:00-12:00"}]
    assert rules(run(JOURNAL, head, "demo-journal.yaml")) == [("special_issues[title=Graphs]", "missing-source")]
    head["special_issues"][0] |= {"source_url": "https://journal.example.org/si", "verified": "2026-12-11"}
    assert run(JOURNAL, head, "demo-journal.yaml") == []


def test_unknown_top_level_object_is_checked_generically():
    head = copy.deepcopy(JOURNAL)
    del head["journal"]["verified"]
    head["journal"]["rolling"] = False
    assert rules(run(JOURNAL, head, "demo-journal.yaml")) == [("journal", "missing-source")]


def test_new_venue_file_is_checked_in_full():
    venue = copy.deepcopy(JOURNAL)
    venue["special_issues"] = [{"title": "Graphs", "due": "2027-03-01T23:59:00-12:00"}]
    assert rules(run(None, venue, "demo-journal.yaml")) == [("special_issues[title=Graphs]", "missing-source")]


def test_new_venue_file_fully_sourced_passes():
    assert run(None, copy.deepcopy(JOURNAL), "demo-journal.yaml") == []


def test_removed_items_are_not_flagged(head):
    head["editions"][0]["deadlines"].pop()
    head["categories"] = []
    assert run(BASE, head) == []


def test_duplicate_identities_get_distinct_paths(head):
    ed = {
        "year": 2028,
        "deadlines": [{"kind": "other", "due": "2028-01-01T00:00:00Z"}, {"kind": "other", "due": "2028-02-01T00:00:00Z"}],
    }
    head["editions"].append(ed)
    assert rules(run(BASE, head)) == [
        ("editions[year=2028]", "missing-source"),
        ("editions[year=2028]/deadlines[kind=other]", "missing-source"),
        ("editions[year=2028]/deadlines[kind=other]#2", "missing-source"),
    ]


# --- rule: a changed item is re-verified ---------------------------------------------


def test_changed_deadline_without_reverifying_edition_fails(head):
    head["editions"][0]["deadlines"][1]["due"] = "2027-01-18T23:59:00-12:00"
    problems = run(BASE, head)
    assert rules(problems) == [("editions[year=2027]/deadlines[kind=paper]", "stale-verified")]
    assert "2026-12-01" in problems[0].message


def test_changed_deadline_with_reverified_edition_passes(head):
    head["editions"][0]["deadlines"][1]["due"] = "2027-01-18T23:59:00-12:00"
    head["editions"][0]["verified"] = "2026-12-11"
    assert run(BASE, head) == []


def test_changed_deadline_with_own_stale_source_fails():
    base = copy.deepcopy(BASE)
    base["editions"][0]["deadlines"][1] |= {"source_url": "https://demo.example.org/dates", "verified": "2026-12-05"}
    head = copy.deepcopy(base)
    head["editions"][0]["deadlines"][1]["due"] = "2027-01-18T23:59:00-12:00"
    head["editions"][0]["verified"] = "2026-12-11"  # the edition's date does not cover a deadline with its own
    assert rules(run(base, head)) == [("editions[year=2027]/deadlines[kind=paper]", "stale-verified")]
    head["editions"][0]["deadlines"][1]["verified"] = "2026-12-11"
    assert run(base, head) == []


def test_changed_edition_field_without_reverifying_fails(head):
    head["editions"][0]["location"] = "Lisbon, Portugal"
    assert rules(run(BASE, head)) == [("editions[year=2027]", "stale-verified")]


def test_changed_source_url_without_reverifying_fails(head):
    head["homepage"]["source_url"] = "https://www.wikidata.org/entity/Q1"
    assert rules(run(BASE, head)) == [("homepage", "stale-verified")]


def test_only_verified_moved_forward_passes(head):
    head["editions"][0]["verified"] = "2026-12-11"
    head["homepage"]["verified"] = "2026-12-11"
    assert run(BASE, head) == []


def test_verified_moved_backwards_fails(head):
    head["homepage"]["verified"] = "2026-11-01"
    assert rules(run(BASE, head)) == [("homepage", "stale-verified")]


def test_added_deadline_under_edition_not_reverified_fails(head):
    head["editions"][0]["deadlines"].append({"kind": "notification", "due": "2027-04-01T23:59:00-12:00"})
    assert rules(run(BASE, head)) == [("editions[year=2027]/deadlines[kind=notification]", "stale-verified")]


def test_added_deadline_with_own_source_passes(head):
    head["editions"][0]["deadlines"].append(
        {
            "kind": "notification",
            "due": "2027-04-01T23:59:00-12:00",
            "source_url": "https://demo.example.org/dates",
            "verified": "2026-12-11",
        }
    )
    assert run(BASE, head) == []


def test_yaml_date_objects_compare_like_strings():
    """Guard: an unquoted date loads as a datetime.date and must still compare."""
    head = copy.deepcopy(BASE)
    head["homepage"]["url"] = "https://demo.example.org/new"
    head["homepage"]["verified"] = datetime.date(2026, 12, 1)
    assert rules(run(BASE, head)) == [("homepage", "stale-verified")]
    head["homepage"]["verified"] = datetime.date(2026, 12, 11)
    assert run(BASE, head) == []


# --- rule: CORE-owned fields are never edited by hand ---------------------------------


@pytest.mark.parametrize(
    "key,value",
    [("name", "Renamed"), ("acronym", "DMO"), ("for_codes", ["4606"]), ("core", {"id": 8})],
)
def test_editing_a_core_owned_field_fails(head, key, value):
    head[key] = value
    assert rules(run(BASE, head)) == [(key, "core-owned")]


def test_editing_a_core_rank_fails(head):
    head["ranks"][0]["value"] = "A*"
    assert rules(run(BASE, head)) == [("ranks[system=core]", "core-owned")]


def test_adding_a_non_core_rank_passes(head):
    head["ranks"].append({"system": "acceptance-rate", "value": 0.2, "source": "https://demo.example.org/stats"})
    assert run(BASE, head) == []


def test_deleting_a_core_venue_file_fails():
    assert rules(run(BASE, None)) == [("<file>", "core-owned")]


def test_deleting_a_hand_added_venue_file_passes():
    assert run(JOURNAL, None, "demo-journal.yaml") == []


def test_new_file_with_core_data_fails():
    venue = copy.deepcopy(JOURNAL)
    venue["core"] = {"id": 9}
    venue["ranks"] = [{"system": "core", "value": "B", "source": "ICORE"}]
    assert rules(run(None, venue, "demo-journal.yaml")) == [("core", "core-owned"), ("ranks[system=core]", "core-owned")]


def test_name_of_a_hand_added_venue_may_change():
    head = copy.deepcopy(JOURNAL)
    head["name"] = "Demo Journal of Things"
    assert run(JOURNAL, head, "demo-journal.yaml") == []
