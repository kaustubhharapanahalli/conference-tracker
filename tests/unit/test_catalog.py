"""Unit tests for the catalog of venues still missing a website (card #5)."""

import copy

import pytest

from conftrack.build import build_site_data
from conftrack.catalog import CATALOG_COLUMNS, add_links, catalog_rows, has_link


def venue(vid, acronym, rank="A", edition="ICORE2026", current=True, **extra):
    return {
        "id": vid,
        "name": f"Conference {acronym}",
        "acronym": acronym,
        "type": "conference",
        "ranks": [{"system": "core", "value": rank, "kind": "tier", "edition": edition, "current": current, "source": "x"}],
        **extra,
    }


HOME = {"url": "https://a.example.org/", "source_url": "https://www.wikidata.org/entity/Q1", "verified": "2026-12-10"}
LINKED = venue("aaa", "AAA", homepage=HOME)
ED_ONLY = venue("eee", "EEE", editions=[{"year": 2026, "url": "https://e.example.org/", "source_url": "https://s.org", "verified": "2026-12-10"}])
BARE_B = venue("bbb", "BBB", rank="B")
BARE_ASTAR = venue("zzz", "ZZZ", rank="A*")
LEGACY = venue("lll", "LLL", rank="A", edition="CORE2018")


def test_has_link_counts_homepage_or_edition_url():
    assert has_link(LINKED) and has_link(ED_ONLY)
    assert not has_link(BARE_B)
    assert not has_link(venue("x", "X", editions=[{"year": 2026, "source_url": "https://s.org", "verified": "2026-12-10"}]))


# --- the site shows linked venues only ---


def test_site_can_be_limited_to_linked_venues():
    data = build_site_data([LINKED, ED_ONLY, BARE_B], "2026-12-10", linked_only=True)
    assert [v["id"] for v in data["venues"]] == ["aaa", "eee"] and data["count"] == 2


def test_site_includes_everything_by_default():
    assert build_site_data([LINKED, BARE_B], "2026-12-10")["count"] == 2


# --- the catalog ---


def test_catalog_lists_only_unlinked_venues_current_ranks_first():
    rows = catalog_rows([LINKED, BARE_B, LEGACY, BARE_ASTAR], {}, {})
    assert [r["id"] for r in rows] == ["zzz", "bbb", "lll"]
    assert list(rows[0]) == CATALOG_COLUMNS
    assert rows[0]["rank"] == "A*" and rows[0]["edition"] == "ICORE2026" and rows[0]["url"] == ""


def test_catalog_offers_unused_candidates_as_hints():
    cands = {"bbb": [{"source": "wikidata", "url": "https://b.example.org/", "strength": "weak", "year": None}]}
    checks = {"bbb": [{"url": "https://b2.example.org/", "status": "http-error", "http": 404, "final_url": None}]}
    [row] = catalog_rows([BARE_B], cands, checks)
    assert row["hints"] == "https://b.example.org/ (weak match); https://b2.example.org/ (http-error 404)"


def test_regenerating_the_catalog_keeps_links_already_typed_in():
    typed = [{"id": "bbb", "url": "https://bbb.example.org/", "note": "found on dblp"}]
    [row] = catalog_rows([BARE_B], {}, {}, previous=typed)
    assert (row["url"], row["note"]) == ("https://bbb.example.org/", "found on dblp")


def test_catalog_is_deterministic():
    a = catalog_rows([BARE_B, LEGACY, BARE_ASTAR], {}, {})
    b = catalog_rows([BARE_ASTAR, LEGACY, BARE_B], {}, {})
    assert a == b


# --- importing typed-in links ---


def test_add_links_writes_a_homepage_with_the_link_as_its_own_source():
    [v], report = add_links([BARE_B], [{"id": "bbb", "url": "https://bbb.example.org/"}], "2026-12-11")
    assert v["homepage"] == {"url": "https://bbb.example.org/", "source_url": "https://bbb.example.org/", "verified": "2026-12-11"}
    assert report == {"added": ["bbb"], "skipped_has_link": [], "unknown_id": []}


def test_add_links_ignores_blank_rows_and_leaves_input_untouched():
    before = copy.deepcopy(BARE_B)
    [v], report = add_links([BARE_B], [{"id": "bbb", "url": "  "}], "2026-12-11")
    assert v == before and BARE_B == before and report["added"] == []


def test_add_links_never_replaces_an_existing_link():
    """Guard: a checked link is not silently swapped for a typed one."""
    [v], report = add_links([LINKED], [{"id": "aaa", "url": "https://other.example.org/"}], "2026-12-11")
    assert v["homepage"] == HOME and report["skipped_has_link"] == ["aaa"]


def test_add_links_reports_unknown_ids():
    _, report = add_links([BARE_B], [{"id": "nope", "url": "https://x.org/"}], "2026-12-11")
    assert report["unknown_id"] == ["nope"]


@pytest.mark.parametrize("bad", ["ftp://x.org/", "www.x.org", "javascript:alert(1)"])
def test_add_links_rejects_non_http_urls(bad):
    """Guard: the site turns these into clickable links, so only http(s) is allowed."""
    with pytest.raises(ValueError, match="bbb"):
        add_links([BARE_B], [{"id": "bbb", "url": bad}], "2026-12-11")
