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
    "homepage": {"url": "https://neurips.cc", "source_url": "https://www.wikidata.org/entity/Q1127130", "verified": "2026-12-10"},
    "categories": [{"node": "machine-learning", "source_url": "https://neurips.cc/Conferences/2026/CallForPapers", "verified": "2026-12-10", "basis": "cfp-keywords"}],
    "for_codes": ["4611"],
    "core": {"id": 98},
    "ranks": [
        {"system": "core", "value": "A*", "kind": "tier", "edition": "ICORE2026", "current": True,
         "raw": "A*", "source": "CORE portal export"},
        {"system": "h5-index", "value": 371, "year": 2025, "source": "https://scholar.google.com"},
    ],
    "tracks": [{"kind": "datasets-benchmarks", "name": "Datasets and Benchmarks", "accepts_software": True,
                "source_url": "https://neurips.cc/Conferences/2026/CallForDatasetsBenchmarks", "verified": "2026-12-11"}],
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


def test_core_yes_no_flag_is_rejected():
    """Guard: the export's unexplained Yes/No column is not stored in venue files."""
    v = copy.deepcopy(FULL)
    v["core"]["flag_yes_no"] = "Yes"
    with pytest.raises(VenueInvalid, match="flag_yes_no"):
        validate_venue(v)


# --- website links (card #5): every link carries where it came from and when it was checked ---


def test_bare_url_string_is_rejected():
    v = copy.deepcopy(MINIMAL)
    v["url"] = "https://example.org"
    with pytest.raises(VenueInvalid, match="url"):
        validate_venue(v)


@pytest.mark.parametrize("missing", ["url", "source_url", "verified"])
def test_homepage_requires_url_source_and_check_date(missing):
    v = copy.deepcopy(MINIMAL)
    v["homepage"] = {"url": "https://example.org", "source_url": "https://www.wikidata.org/entity/Q1", "verified": "2026-12-10"}
    del v["homepage"][missing]
    with pytest.raises(VenueInvalid, match=missing):
        validate_venue(v)


def test_homepage_url_must_be_http():
    v = copy.deepcopy(MINIMAL)
    v["homepage"] = {"url": "ftp://example.org", "source_url": "https://x.org", "verified": "2026-12-10"}
    with pytest.raises(VenueInvalid, match="homepage"):
        validate_venue(v)


def test_two_editions_for_the_same_year_are_rejected():
    v = copy.deepcopy(MINIMAL)
    ed = {"year": 2026, "url": "https://a.org", "source_url": "https://s.org", "verified": "2026-12-10"}
    v["editions"] = [ed, dict(ed, url="https://b.org")]
    with pytest.raises(VenueInvalid, match="2026"):
        validate_venue(v)


# --- categories name taxonomy nodes, with evidence (card #5) ---

CAT = {"node": "graph-learning", "source_url": "https://x.org/cfp", "verified": "2026-12-10", "basis": "cfp-keywords"}


def test_old_area_subfield_category_is_rejected():
    v = copy.deepcopy(MINIMAL)
    v["categories"] = [{"area": "ai", "subfield": "machine-learning"}]
    with pytest.raises(VenueInvalid):
        validate_venue(v)


@pytest.mark.parametrize("missing", ["node", "source_url", "verified", "basis"])
def test_category_requires_node_and_evidence(missing):
    v = copy.deepcopy(MINIMAL)
    v["categories"] = [{k: x for k, x in CAT.items() if k != missing}]
    with pytest.raises(VenueInvalid, match=missing):
        validate_venue(v)


@pytest.mark.parametrize("basis", ["cfp-topics", "cfp-keywords", "hand"])
def test_category_basis_kinds_are_accepted(basis):
    validate_venue(dict(MINIMAL, categories=[dict(CAT, basis=basis)]))


def test_category_basis_is_a_known_kind():
    v = copy.deepcopy(MINIMAL)
    v["categories"] = [dict(CAT, basis="guess")]
    with pytest.raises(VenueInvalid):
        validate_venue(v)


def test_same_node_twice_is_rejected():
    v = copy.deepcopy(MINIMAL)
    v["categories"] = [CAT, dict(CAT, basis="hand")]
    with pytest.raises(VenueInvalid, match="graph-learning"):
        validate_venue(v)


def test_category_node_must_exist_in_the_taxonomy():
    """Guard: a typo in a node id would silently drop the venue from every filter."""
    from conftrack.taxonomy import parse_taxonomy

    tax = parse_taxonomy([{"id": "ai", "name": "AI"}, {"id": "graph-learning", "name": "G", "parent": "ai"}])
    ok = dict(MINIMAL, categories=[CAT])
    validate_collection([ok], taxonomy=tax)
    bad = dict(MINIMAL, categories=[dict(CAT, node="graph-lerning")])
    with pytest.raises(VenueInvalid, match="graph-lerning"):
        validate_collection([bad], taxonomy=tax)


def test_more_accepted_than_submitted_raises():
    v = copy.deepcopy(FULL)
    v["editions"][0]["acceptance"] = {
        "submitted": 100, "accepted": 101,
        "source_url": "https://example.org/stats", "via_url": "https://example.org/rates.yml",
    }
    with pytest.raises(VenueInvalid, match="accepted"):
        validate_venue(v)


def test_possible_acceptance_counts_are_valid():
    v = copy.deepcopy(FULL)
    v["editions"][0]["acceptance"] = {
        "submitted": 100, "accepted": 100,
        "source_url": "https://example.org/stats", "via_url": "https://example.org/rates.yml",
    }
    validate_venue(v)


# Card #14, #15, #16: tracks, journals and workshops carry their own evidence.

@pytest.mark.parametrize("missing", ["source_url", "verified"])
def test_track_requires_its_source(missing):
    v = copy.deepcopy(FULL)
    del v["tracks"][0][missing]
    with pytest.raises(VenueInvalid, match="tracks"):
        validate_venue(v)


JOURNAL = {
    "id": "tpami", "name": "IEEE Transactions on Pattern Analysis and Machine Intelligence", "acronym": "TPAMI",
    "type": "journal", "publisher": "IEEE",
    "journal": {"rolling": True, "first_decision_weeks": 10.5,
                "source_url": "https://www.computer.org/csdl/journal/tp", "verified": "2026-12-11"},
    "special_issues": [{"title": "Special issue on graph learning", "url": "https://example.org/si",
                        "due": "2027-03-31T23:59:00-12:00", "timezone_label": "AoE",
                        "source_url": "https://example.org/si", "verified": "2026-12-11"}],
}


def test_journal_with_review_time_and_special_issue_is_valid():
    validate_venue(JOURNAL)


@pytest.mark.parametrize("bad", [0, -2, "ten"])
def test_first_decision_time_must_be_positive(bad):
    v = copy.deepcopy(JOURNAL)
    v["journal"]["first_decision_weeks"] = bad
    with pytest.raises(VenueInvalid, match="journal"):
        validate_venue(v)


@pytest.mark.parametrize("missing", ["source_url", "verified"])
def test_journal_facts_require_a_source(missing):
    v = copy.deepcopy(JOURNAL)
    del v["journal"][missing]
    with pytest.raises(VenueInvalid, match="journal"):
        validate_venue(v)


def test_special_issue_due_needs_an_offset():
    v = copy.deepcopy(JOURNAL)
    v["special_issues"][0]["due"] = "2027-03-31T23:59:00"
    with pytest.raises(VenueInvalid, match="special_issues"):
        validate_venue(v)


WORKSHOP = {"id": "neurips-gld", "name": "Workshop on Graph Learning", "type": "workshop", "parent": "neurips"}


def test_workshop_names_an_existing_host():
    validate_collection([FULL, WORKSHOP])
    with pytest.raises(VenueInvalid, match="parent"):
        validate_collection([WORKSHOP])


def test_only_a_workshop_has_a_host():
    with pytest.raises(VenueInvalid, match="parent"):
        validate_venue({**MINIMAL, "parent": "neurips"})


def test_a_host_is_not_itself_a_workshop():
    other = {**WORKSHOP, "id": "neurips-gld-2", "parent": "neurips-gld"}
    with pytest.raises(VenueInvalid, match="parent"):
        validate_collection([FULL, WORKSHOP, other])


# --- WikiCFP as a deadline's source (card #18) ---------------------------------

WIKICFP_EVENT = "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=900027"


def _with_deadline(d: dict) -> dict:
    return {**MINIMAL, "editions": [{"year": 2027, "source_url": "https://x.org/", "verified": "2026-12-10", "deadlines": [d]}]}


def test_a_wikicfp_deadline_is_valid():
    validate_venue(_with_deadline({"kind": "paper", "due": "2026-11-20T23:59:59-12:00", "source_url": WIKICFP_EVENT,
                                   "verified": "2026-12-10", "basis": "wikicfp"}))


def test_guard_basis_wikicfp_needs_a_wikicfp_page():
    with pytest.raises(VenueInvalid, match="wikicfp"):
        validate_venue(_with_deadline({"kind": "paper", "due": "2026-11-20T23:59:59-12:00",
                                       "source_url": "https://espd.example.org/cfp", "verified": "2026-12-10", "basis": "wikicfp"}))


def test_guard_a_wikicfp_page_must_be_marked_so_it_is_not_read_as_the_venue_page():
    with pytest.raises(VenueInvalid, match="basis"):
        validate_venue(_with_deadline({"kind": "paper", "due": "2026-11-20T23:59:59-12:00", "source_url": WIKICFP_EVENT,
                                       "verified": "2026-12-10"}))


# --- themes: cross-cutting tags with evidence (card #23) ---

THEME = {"theme": "av", "level": "named", "via": ["autonomous driving"], "source_url": "https://x.org/cfp", "verified": "2026-12-12", "basis": "cfp-keywords"}


@pytest.mark.parametrize("basis", ["cfp-keywords", "nodes", "hand"])
@pytest.mark.parametrize("level", ["named", "related"])
def test_theme_levels_and_bases_are_accepted(level, basis):
    validate_venue(dict(MINIMAL, themes=[dict(THEME, level=level, basis=basis)]))


@pytest.mark.parametrize("missing", ["theme", "level", "via", "source_url", "verified", "basis"])
def test_theme_entry_requires_every_field(missing):
    v = dict(MINIMAL, themes=[{k: x for k, x in THEME.items() if k != missing}])
    with pytest.raises(VenueInvalid, match=missing):
        validate_venue(v)


@pytest.mark.parametrize(
    "bad",
    [{"level": "strong"}, {"basis": "guess"}, {"via": ["a", "b", "c", "d", "e"]}, {"theme": "Not A Slug"}, {"extra": 1}],
)
def test_theme_entry_guards(bad):
    with pytest.raises(VenueInvalid):
        validate_venue(dict(MINIMAL, themes=[dict(THEME, **bad)]))


def test_same_theme_twice_is_rejected():
    with pytest.raises(VenueInvalid, match="theme av listed 2 times"):
        validate_venue(dict(MINIMAL, themes=[THEME, dict(THEME, basis="hand")]))


def test_theme_must_exist_in_the_vocabulary():
    """Guard: a theme id the vocabulary lacks would never show on the site."""
    ok = dict(MINIMAL, themes=[THEME])
    validate_collection([ok], themes=["av", "llm"])
    with pytest.raises(VenueInvalid, match="unknown theme"):
        validate_collection([ok], themes=["llm"])


# --- submission facts (card #24) ---

from conftrack.schema import FACT_BASES, SUBMISSION_FACTS, TEMPLATES, check_fact_value  # noqa: E402


def _fact(value, basis="rules"):
    return {"value": value, "source_url": "https://example.org/cfp", "verified": "2026-12-12", "basis": basis}


def test_submission_facts_are_valid():
    v = copy.deepcopy(FULL)
    v["editions"][0]["submission"] = {
        "page_limit": _fact(8),
        "references_excluded": _fact(True),
        "template": _fact("acm", "hand"),
        "double_blind": _fact(True, "model-approved"),
        "rebuttal": _fact(False),
        "preprints_allowed": _fact(True),
        "dual_submission_allowed": _fact(False),
        "open_access": _fact(True),
        "article_charge": _fact(False),
    }
    validate_venue(v)


def test_the_schema_lists_exactly_the_contracted_facts():
    from conftrack.schema import _validator

    props = _validator().schema["properties"]["editions"]["items"]["properties"]["submission"]["properties"]
    assert tuple(props) == SUBMISSION_FACTS == (
        "page_limit", "references_excluded", "template", "double_blind", "rebuttal",
        "preprints_allowed", "dual_submission_allowed", "open_access", "article_charge",
    )
    assert FACT_BASES == ("rules", "model-approved", "hand")
    assert TEMPLATES == ("acm", "ieee", "lncs", "neurips", "aaai", "acl", "other")


@pytest.mark.parametrize(
    "fact, value",
    [("page_limit", "8"), ("page_limit", 0), ("page_limit", True), ("double_blind", "yes"), ("template", "latex"), ("rebuttal", None)],
)
def test_a_fact_of_the_wrong_type_is_rejected(fact, value):
    v = copy.deepcopy(FULL)
    v["editions"][0]["submission"] = {fact: _fact(value)}
    with pytest.raises(VenueInvalid, match="submission"):
        validate_venue(v)
    with pytest.raises(ValueError):
        check_fact_value(fact, value)


@pytest.mark.parametrize("extra", [{"basis": "model"}, {"evidence": "eight pages"}, {"locator": "Submission"}])
def test_a_fact_carries_no_other_field_or_basis(extra):
    """Guard: evidence text or a locator cannot reach a venue file."""
    v = copy.deepcopy(FULL)
    v["editions"][0]["submission"] = {"page_limit": {**_fact(8), **extra}}
    with pytest.raises(VenueInvalid):
        validate_venue(v)


def test_an_unknown_fact_name_is_rejected():
    v = copy.deepcopy(FULL)
    v["editions"][0]["submission"] = {"camera_ready_pages": _fact(9)}
    with pytest.raises(VenueInvalid):
        validate_venue(v)


def test_an_empty_submission_block_is_rejected():
    v = copy.deepcopy(FULL)
    v["editions"][0]["submission"] = {}
    with pytest.raises(VenueInvalid, match="empty submission"):
        validate_venue(v)


def test_check_fact_value_accepts_each_type():
    check_fact_value("page_limit", 8)
    check_fact_value("template", "other")
    check_fact_value("open_access", False)
    with pytest.raises(ValueError, match="unknown fact"):
        check_fact_value("colour", True)
