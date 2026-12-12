"""Unit tests for the weekly refresh and its pull-request report (card #18)."""

from datetime import date
from pathlib import Path

from conftrack.deadlines import CCF_BLOB
from conftrack.scrape import keep_verified, render_report, scrape, standing, venue_changes
from conftrack.wikicfp import Lookup

FIX = Path(__file__).resolve().parents[1] / "fixtures"
TODAY = date(2026, 12, 10)
CCF = f"{CCF_BLOB}/conference/AI/espd.yml"
EVENT = "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=900027"
CFP = "https://espd2027.example.org/cfp"


def ed(year, deadlines, verified="2026-12-01"):
    return {"year": year, "source_url": CCF, "verified": verified, "deadlines": deadlines}


def test_standings_are_named_as_the_deadline_doc_names_them():
    assert standing({"estimated": True}) == "estimated"
    assert standing({"source_url": EVENT, "basis": "wikicfp"}) == "from WikiCFP"
    assert standing({"source_url": CFP}) == "found on the venue's page"
    assert standing({}) == "from ccf-deadlines"


def test_an_edition_changed_only_in_verified_dates_is_put_back():
    d = {"kind": "paper", "due": "2027-01-22T23:59:59-12:00", "source_url": EVENT, "verified": "2026-12-03", "basis": "wikicfp"}
    before = {"id": "x", "editions": [ed(2027, [d])]}
    after = {"id": "x", "editions": [ed(2027, [{**d, "verified": "2026-12-10"}], verified="2026-12-10")]}
    assert keep_verified(before, after) == before


def test_a_real_change_keeps_its_new_verified_date():
    d = {"kind": "paper", "due": "2027-01-22T23:59:59-12:00"}
    before = {"id": "x", "editions": [ed(2027, [d])]}
    after = {"id": "x", "editions": [ed(2027, [{**d, "due": "2027-01-29T23:59:59-12:00"}], verified="2026-12-10")]}
    assert keep_verified(before, after) == after


def test_changes_list_each_date_in_time_order_with_its_source():
    before = {"id": "espd", "editions": [ed(2027, [{"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "estimated": True}])]}
    after = {"id": "espd", "editions": [ed(2027, [
        {"kind": "abstract", "due": "2027-01-15T23:59:59-12:00", "source_url": EVENT, "verified": "2026-12-10", "basis": "wikicfp"},
        {"kind": "paper", "due": "2027-01-22T23:59:59-12:00", "source_url": EVENT, "verified": "2026-12-10", "basis": "wikicfp"},
    ])]}
    assert venue_changes(before, after) == [
        f"- 2027 abstract: `2027-01-15T23:59:59-12:00` added, from WikiCFP. Source: <{EVENT}>",
        f"- 2027 paper: `2026-11-14T23:59:59-12:00` (estimated) to `2027-01-22T23:59:59-12:00` (from WikiCFP). Source: <{EVENT}>",
    ]


def test_a_dropped_edition_and_a_removed_date_are_listed():
    before = {"id": "espd", "editions": [ed(2026, [{"kind": "paper", "due": "2025-11-14T23:59:59-12:00"}]), ed(2027, [])]}
    after = {"id": "espd", "editions": [ed(2026, [])]}
    assert venue_changes(before, after) == [
        "- 2026 paper: removed `2025-11-14T23:59:59-12:00` (from ccf-deadlines)",
        "- 2027: edition removed (no longer on the venue's cadence)",
    ]


def test_the_report_is_the_same_for_the_same_inputs_and_credits_wikicfp():
    summary = {"seed": {"seeded": ["espd"]}, "checks": {}, "wikicfp": {"espd": {
        "year": 2027, "status": "found", "url": EVENT, "filled": ["paper"], "skipped": ["Notification Due"], "several_rounds": [],
        "kept": [{"kind": "abstract", "kept": "2027-01-14T23:59:59-12:00", "wikicfp": "2027-01-15T23:59:59-12:00", "source_url": CFP}],
    }}}
    v = {"id": "espd", "name": "Example Symposium on Processor Design", "acronym": "ESPD", "editions": [ed(2027, [])]}
    a = render_report({}, [v], summary, TODAY, "abc123 2026-12-10T00:00:00+08:00")
    assert a == render_report({}, [v], summary, TODAY, "abc123 2026-12-10T00:00:00+08:00")
    assert "CC BY-SA 3.0" in a and "http://www.wikicfp.com/cfp/terms.jsp" in a
    assert "abc123" in a and "not a date: Notification Due" in a
    assert f"kept `2027-01-14T23:59:59-12:00` (<{CFP}>); WikiCFP says `2027-01-15T23:59:59-12:00`" in a


def test_venues_outside_the_chosen_ranks_are_seeded_but_never_fetched(tmp_path):
    v = {"id": "espd", "name": "Example Symposium on Processor Design", "acronym": "ESPD", "type": "conference",
         "ranks": [{"system": "core", "value": "B", "kind": "tier", "edition": "ICORE2026", "current": True, "source": "x"}],
         "editions": [{"year": 2026, "url": "https://espd2026.example.org/", "source_url": CCF, "verified": "2026-12-01"}]}

    def no_network(*a):
        raise AssertionError("no request expected")

    updated, summary = scrape([v], FIX / "ccfddl", TODAY, no_network, no_network, ranks={"A*", "A"})
    assert summary["wikicfp"] == {} and summary["checks"] == {}
    assert [e["year"] for e in updated[0]["editions"]] == [2026, 2027]  # seeded and projected all the same


def test_scrape_does_not_modify_its_input(tmp_path):
    import copy

    v = {"id": "espd", "name": "Example Symposium on Processor Design", "acronym": "ESPD", "type": "conference",
         "editions": [{"year": 2026, "url": "https://espd2026.example.org/", "source_url": CCF, "verified": "2026-12-01"}]}
    before = copy.deepcopy(v)
    scrape([v], FIX / "ccfddl", TODAY, lambda u: (_ for _ in ()).throw(OSError()), lambda *a: Lookup("not-found"), ranks=set())
    assert v == before
