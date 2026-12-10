"""Unit tests for finding each venue's website from open sources (card #5).

Fixtures are invented: tests/fixtures/ccfddl/ mimics the ccf-deadlines layout,
tests/fixtures/wikidata_sample.json mimics a Wikidata SPARQL result.
"""

from pathlib import Path

import pytest

from conftrack.sites import (
    CcfEntry,
    SourceFormatError,
    acronym_key,
    find_sites,
    load_ccfddl,
    load_wikidata,
    name_similarity,
    normalize_name,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def venue(vid, name, acronym, rank="A"):
    return {
        "id": vid,
        "name": name,
        "acronym": acronym,
        "ranks": [{"system": "core", "value": rank, "edition": "ICORE2026", "current": True, "source": "x"}],
    }


ESPD = venue("espd", "Example Symposium on Processor Design", "ESPD", "A*")
ECCO = venue("ecco", "Example Conference on Code Optimization", "ECCO", "A")


# --- name normalization ---


def test_normalize_drops_boilerplate_years_and_punctuation():
    assert normalize_name("The 12th IEEE/ACM International Conference on Code Optimization (ECCO 2026)") == (
        "code optimization ecco"
    )


def test_similarity_is_high_for_same_name_low_for_different():
    assert name_similarity("Intl. Conf. on Code Optimization", "International Conference on Code Optimization") > 0.9
    assert name_similarity("Code Optimization", "Cheese and Charcuterie Olympiad") < 0.5


# --- loaders ---


def test_load_ccfddl_reads_entries_and_editions():
    entries = load_ccfddl(FIX / "ccfddl")
    espd = next(e for e in entries if e.title == "ESPD")
    assert espd.core_rank == "A*"
    assert espd.editions == [(2025, "https://espd2025.example.org/"), (2026, "https://espd2026.example.org/")]
    assert espd.ref.endswith("conference/AI/espd.yml")


def test_load_ccfddl_rejects_directory_without_conference_folder(tmp_path):
    with pytest.raises(SourceFormatError, match="conference"):
        load_ccfddl(tmp_path)


def test_load_wikidata_merges_rows_per_item():
    items = load_wikidata(FIX / "wikidata_sample.json")
    espd = next(i for i in items if i.short == "ESPD")
    assert espd.item == "http://www.wikidata.org/entity/Q900002"
    assert espd.sites == ["https://espd.example.org/"]
    assert espd.dblp == "conf/espd"


def test_load_wikidata_rejects_non_sparql_json(tmp_path):
    p = tmp_path / "w.json"
    p.write_text('{"oops": 1}', encoding="utf-8")
    with pytest.raises(SourceFormatError, match="SPARQL"):
        load_wikidata(p)


# --- matching ---


def run():
    return find_sites([ESPD, ECCO], load_ccfddl(FIX / "ccfddl"), load_wikidata(FIX / "wikidata_sample.json"))


def test_matching_name_and_rank_gives_strong_candidates_with_latest_edition():
    c = [x for x in run() if x.venue_id == "espd" and x.source == "ccf-deadlines"]
    assert len(c) == 1
    assert c[0].url == "https://espd2026.example.org/"
    assert c[0].year == 2026
    assert c[0].strength == "strong"


def test_wikidata_series_site_is_a_candidate_with_its_item_as_reference():
    c = [x for x in run() if x.venue_id == "ecco" and x.source == "wikidata"]
    assert [(x.url, x.strength, x.year) for x in c] == [("https://ecco.example.org/", "strong", None)]
    assert c[0].ref == "http://www.wikidata.org/entity/Q900001"


def test_same_acronym_different_conference_is_weak_not_strong():
    """The guard against acronym collisions: ECCO the cheese olympiad is not ECCO."""
    c = [x for x in run() if x.venue_id == "ecco" and x.source == "ccf-deadlines"]
    assert [x.strength for x in c] == ["weak"]


def test_venue_without_acronym_matches_nothing():
    assert find_sites([venue("x", "Example Symposium on Processor Design", None)], load_ccfddl(FIX / "ccfddl"), []) == []


def test_output_is_deterministic_regardless_of_input_order():
    ccf = load_ccfddl(FIX / "ccfddl")
    wd = load_wikidata(FIX / "wikidata_sample.json")
    a = find_sites([ESPD, ECCO], ccf, wd)
    b = find_sites([ECCO, ESPD], list(reversed(ccf)), list(reversed(wd)))
    assert a == b


# --- acronym spelling variants ---


@pytest.mark.parametrize(
    "a,b",
    [("USENIX-Security", "USENIX Security"), ("SP", "S&P"), ("CGO", "IEEE/ACM CGO"), ("ACMMM", "ACM MM")],
)
def test_acronym_key_ignores_punctuation_and_publisher_prefix(a, b):
    assert acronym_key(a) == acronym_key(b)


def test_acronym_key_keeps_distinct_acronyms_distinct():
    assert acronym_key("CSF") != acronym_key("CSFW")
    assert acronym_key("ACM") == "ACM"  # a bare publisher name is not emptied


def test_spelling_variant_still_needs_the_name_to_agree():
    sp = venue("sp", "IEEE Symposium on Security and Privacy", "SP")
    right = CcfEntry("S&P", "IEEE Symposium on Security and Privacy", None, None, [(2026, "https://sp.example.org/")], "r")
    wrong = CcfEntry("S&P", "Symposium on Soup and Pasta", None, None, [(2026, "https://soup.example.org/")], "w")
    got = {c.url: c.strength for c in find_sites([sp], [right, wrong], [])}
    assert got == {"https://sp.example.org/": "strong", "https://soup.example.org/": "weak"}
