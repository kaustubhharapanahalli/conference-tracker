"""Unit tests for the static-site data build (card #1 skeleton)."""

import json

from conftrack.build import build_site_data, publish_venue


V = [
    {"id": "b", "name": "Beta", "type": "conference"},
    {"id": "a", "name": "Alpha", "type": "journal"},
]


def test_build_sorts_by_id_and_records_count():
    out = build_site_data(V, generated="2026-11-19")
    assert [v["id"] for v in out["venues"]] == ["a", "b"]
    assert out["count"] == 2 and out["generated"] == "2026-11-19"


def test_build_is_deterministic():
    a = json.dumps(build_site_data(V, generated="x"), sort_keys=True)
    b = json.dumps(build_site_data(list(reversed(V)), generated="x"), sort_keys=True)
    assert a == b


# --- What the published file may and may not carry (CORE reuse decision) ---

import copy

from conftrack.build import ATTRIBUTION

CORE_VENUE = {
    "id": "micro",
    "name": "International Symposium on Microarchitecture",
    "type": "conference",
    "core": {"id": 2098, "flag_yes_no": "Yes"},
    "ranks": [
        {"system": "core", "value": "A*", "kind": "tier", "edition": "ICORE2026", "current": True,
         "raw": "A*", "source": "CORE portal export (data/sources/core/exports/core-all.csv)"},
        {"system": "core", "value": "B", "kind": "tier", "edition": "ERA2010", "current": False,
         "raw": "B", "source": "CORE portal export (data/sources/core/exports/core-all.csv)"},
    ],
}


def _published():
    return build_site_data([copy.deepcopy(CORE_VENUE)], generated="2026-11-19")["venues"][0]


def test_unverified_yes_no_flag_is_not_published():
    """Guard: the Yes/No column's meaning is unknown, so it never reaches the site."""
    assert _published()["core"] == {"id": 2098}


def test_local_source_paths_are_not_published():
    """Guard: the site cites CORE's pages, never our private copy of the export."""
    out = json.dumps(build_site_data([copy.deepcopy(CORE_VENUE)], generated="x"))
    assert "data/sources" not in out and "core-all.csv" not in out


def test_era2010_rank_carries_cores_advisory():
    era = [r for r in _published()["ranks"] if r["edition"] == "ERA2010"][0]
    assert "should not be used" in era["advisory"].lower()
    current = [r for r in _published()["ranks"] if r["edition"] == "ICORE2026"][0]
    assert "advisory" not in current


def test_build_does_not_mutate_the_collection():
    v = copy.deepcopy(CORE_VENUE)
    build_site_data([v], generated="x")
    assert v == CORE_VENUE


def test_attribution_names_cores_pages():
    """CORE asks that reported ranks link to its rank descriptions and its portal."""
    out = build_site_data([], generated="x")
    assert out["attribution"] == ATTRIBUTION
    core = ATTRIBUTION["core"]
    for key in ("portal", "rank_descriptions", "reporting_guidelines", "usage", "about"):
        assert core[key].startswith("http"), key


def test_website_links_and_their_provenance_are_published():
    hp = {"url": "https://espd.example.org/", "source_url": "https://www.wikidata.org/entity/Q900002", "verified": "2026-12-10"}
    ed = {"year": 2026, "url": "https://espd2026.example.org/", "source_url": "https://github.com/x", "verified": "2026-12-10"}
    out = publish_venue({"id": "espd", "homepage": hp, "editions": [ed]})
    assert out["homepage"] == hp and out["editions"] == [ed]


# --- The taxonomy travels with the data (card #6) ---

from conftrack.taxonomy import parse_taxonomy

TAX = parse_taxonomy(
    [
        {"id": "ai", "name": "AI", "keywords": ["artificial intelligence"]},
        {"id": "machine-learning", "name": "Machine Learning", "parent": "ai", "topic_words": ["ml"]},
    ]
)


def test_build_carries_the_taxonomy_tree_in_file_order_without_keywords():
    """The page needs names and parents to group and to expand an area; keywords stay private to extraction."""
    out = build_site_data(V, generated="x", taxonomy=TAX)
    assert out["taxonomy"] == [
        {"id": "ai", "name": "AI", "parent": None},
        {"id": "machine-learning", "name": "Machine Learning", "parent": "ai"},
    ]


def test_build_without_a_taxonomy_has_an_empty_tree():
    assert build_site_data(V, generated="x")["taxonomy"] == []


def test_attribution_names_every_data_source_with_its_license():
    """The site's About page credits each source from the data file (cards #12, #18, #20)."""
    sources = {s["id"]: s for s in ATTRIBUTION["sources"]}
    assert set(sources) == {"core", "ccf-deadlines", "wikicfp", "wikidata"}
    assert sources["ccf-deadlines"]["license"] == "MIT"
    assert sources["wikicfp"]["license"] == "CC BY-SA 3.0"
    assert sources["wikidata"]["license"] == "CC0"
    for s in sources.values():
        assert s["url"].startswith("https://") or s["url"].startswith("http://")
        assert s["used_for"]
    # The data the site publishes carries WikiCFP's ShareAlike license.
    assert ATTRIBUTION["data_license"]["name"] == "CC BY-SA 3.0"
    # CORE's ranks have no license, so they are excluded from ours.
    assert "CORE" in ATTRIBUTION["data_license"]["applies_to"]


def test_attribution_credits_wikicfp_and_its_license():
    # Card #18: deadline data partly read from WikiCFP is published under CC BY-SA 3.0, with credit.
    w = build_site_data([], "2026-12-11")["attribution"]["wikicfp"]
    assert w["license"] == "CC BY-SA 3.0"
    assert w["terms"] == "http://www.wikicfp.com/cfp/terms.jsp"
    assert w["url"] == "http://www.wikicfp.com"


# --- themes: the fixed contract with the site (card #23) ---

from conftrack.themes import parse_themes


def test_themes_are_published_as_t_level_via_only():
    entry = {"theme": "av", "level": "named", "via": ["v2x"], "source_url": "https://x.org", "verified": "2026-12-12", "basis": "nodes"}
    out = build_site_data([{"id": "a", "themes": [entry]}, {"id": "b"}], "x", themes=parse_themes([{"id": "av", "name": "AV", "keywords": ["v2x"]}]))
    assert out["themes"] == [{"id": "av", "name": "AV"}]
    assert out["venues"][0]["themes"] == [{"t": "av", "level": "named", "via": ["v2x"]}]
    assert out["venues"][1]["themes"] == []


def test_without_a_vocabulary_the_theme_list_is_empty():
    assert build_site_data([], "x")["themes"] == []


# --- submission facts (card #24) ---

_META = {"source_url": "https://x.org/cfp", "verified": "2026-12-12", "basis": "rules"}


def _ed(year, due, **facts):
    ed = {"year": year, "source_url": "https://x.org", "verified": "2026-12-12"}
    if due:
        ed["deadlines"] = [{"kind": "paper", "due": due}]
    if facts:
        ed["submission"] = {k: {"value": v, **_META} for k, v in facts.items()}
    return ed


def test_build_publishes_the_facts_of_the_edition_whose_deadline_is_next():
    v = {"id": "x", "editions": [
        _ed(2026, "2026-01-10T23:59:00-12:00", page_limit=8),
        _ed(2027, "2027-01-10T23:59:00-12:00", page_limit=9, double_blind=True),
        _ed(2028, "2028-01-10T23:59:00-12:00", page_limit=10),
    ]}
    [out] = build_site_data([v], "2026-12-12")["venues"]
    assert out["submission"] == {"page_limit": 9, "double_blind": True}


def test_build_falls_back_to_the_latest_edition_with_facts():
    v = {"id": "x", "editions": [
        _ed(2025, "2025-01-10T23:59:00-12:00", rebuttal=False),
        _ed(2026, "2026-01-10T23:59:00-12:00", rebuttal=True),
        _ed(2027, "2027-01-10T23:59:00-12:00"),
    ]}
    [out] = build_site_data([v], "2026-12-12")["venues"]
    assert out["submission"] == {"rebuttal": True}


def test_build_leaves_submission_out_when_nothing_is_known():
    """Guard: unknown is absent, never false."""
    [out] = build_site_data([{"id": "x", "editions": [_ed(2027, "2027-01-10T23:59:00-12:00")]}], "2026-12-12")["venues"]
    assert "submission" not in out


def test_build_publishes_false_as_false():
    v = {"id": "x", "editions": [_ed(2027, None, open_access=False)]}
    [out] = build_site_data([v], "2026-12-12")["venues"]
    assert out["submission"] == {"open_access": False}
