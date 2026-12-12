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
