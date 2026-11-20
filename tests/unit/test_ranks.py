"""Unit tests for CORE rank-label normalization (card #4)."""

import pytest

from conftrack.ranks import UnknownRankLabel, normalize_core_rank


@pytest.mark.parametrize("raw", ["A*", "A", "B", "C"])
def test_tier_labels_pass_through(raw):
    r = normalize_core_rank(raw)
    assert r.value == raw
    assert r.kind == "tier"
    assert r.country is None


@pytest.mark.parametrize(
    "raw,country",
    [
        ("National: USA", "USA"),
        ("National:USA", "USA"),
        ("National: china", "China"),
        ("National(Spain)", "Spain"),
        ("National Russia", "Russia"),
        ("National: S. Korea", "South Korea"),
        ("National: Czecholslovakia", "Czechoslovakia"),
        ("National: UK", "UK"),
    ],
)
def test_national_labels_extract_country(raw, country):
    r = normalize_core_rank(raw)
    assert (r.value, r.kind, r.country) == ("National", "national", country)


def test_national_without_country():
    r = normalize_core_rank("National")
    assert (r.value, r.kind, r.country) == ("National", "national", None)


@pytest.mark.parametrize(
    "raw,region",
    [
        ("Regional", None),
        ("National/Regional", None),
        ("Regional - Baltic", "Baltic"),
        ("Regional:Scandinavia", "Scandinavia"),
        ("Regional: Austria, Germany, Netherlands", "Austria, Germany, Netherlands"),
    ],
)
def test_regional_labels(raw, region):
    r = normalize_core_rank(raw)
    assert (r.value, r.kind, r.country) == ("Regional", "regional", region)


@pytest.mark.parametrize(
    "raw,value",
    [("Australasian", "Australasian"), ("Australasian B", "Australasian B"), ("Australasian C", "Australasian C")],
)
def test_australasian_labels(raw, value):
    r = normalize_core_rank(raw)
    assert (r.value, r.kind) == (value, "australasian")


@pytest.mark.parametrize(
    "raw,value,kind",
    [
        ("Unranked", "Unranked", "unranked"),
        ("unranked", "Unranked", "unranked"),
        ("unranked: merged", "Unranked", "unranked"),
        ("unranked: not primarily CS", "Unranked", "unranked"),
        ("Journal Published", "Journal Published", "journal-published"),
        ("journal published", "Journal Published", "journal-published"),
        ("Journal published", "Journal Published", "journal-published"),
        ("Multiconference", "Multiconference", "multiconference"),
        ("TBR", "TBR", "other"),
        ("L", "L", "other"),
        ("", "Unspecified", "unspecified"),
    ],
)
def test_other_labels(raw, value, kind):
    r = normalize_core_rank(raw)
    assert (r.value, r.kind) == (value, kind)


def test_unranked_note_is_kept():
    assert normalize_core_rank("unranked: merged").note == "merged"


def test_raw_label_is_preserved():
    assert normalize_core_rank("National: Czecholslovakia").raw == "National: Czecholslovakia"


@pytest.mark.parametrize("raw", ["A+", "Top", "Nationall: USA", "B*"])
def test_unknown_label_raises(raw):
    """Guard: an unseen label must fail loudly, never fall back to a default."""
    with pytest.raises(UnknownRankLabel):
        normalize_core_rank(raw)


def test_whitespace_is_stripped():
    assert normalize_core_rank("  A*  ").value == "A*"
