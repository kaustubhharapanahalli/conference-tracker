"""Unit tests for the CORE CSV importer (card #4)."""

import pytest

from conftrack.core_import import (
    CoreImportError,
    assign_ids,
    parse_core_csv,
    row_to_venue,
    slugify,
)


def rows(text):
    import io

    return parse_core_csv(io.StringIO(text))


@pytest.mark.parametrize(
    "text,expected",
    [("MICRO", "micro"), ("IEEE InfoVis", "ieee-infovis"), ("IDC(W)", "idc-w"), ("  A&B  ", "a-b"), ("Ψ-Conf", "conf")],
)
def test_slugify(text, expected):
    assert slugify(text) == expected


def test_slugify_truncates_on_word_boundary():
    s = slugify("word " * 30, max_len=20)
    assert len(s) <= 20 and not s.endswith("-")


def test_parse_handles_quoted_commas_and_strips():
    (r,) = rows('90005,"Flow Control, Measurement",,ERA2010,B,No,0913,0901,0915\n')
    assert r.core_id == 90005
    assert r.title == "Flow Control, Measurement"
    assert r.acronym is None
    assert r.for_codes == ["0913", "0901", "0915"]


def test_parse_strips_trailing_space_in_title():
    (r,) = rows("90006,Example Conference on Digital Archives ,ECDA,CORE2018,A*,No,0806,,\n")
    assert r.title == "Example Conference on Digital Archives"


def test_parse_rejects_wrong_column_count():
    """Guard: a changed export format must fail, not shift columns silently."""
    with pytest.raises(CoreImportError, match="9 columns"):
        rows("1,Title,T,ICORE2026,A,Yes,4606,\n")


def test_parse_rejects_non_integer_id():
    with pytest.raises(CoreImportError, match="id"):
        rows("x1,Title,T,ICORE2026,A,Yes,4606,,\n")


def test_parse_rejects_empty_title():
    with pytest.raises(CoreImportError, match="title"):
        rows("1, ,T,ICORE2026,A,Yes,4606,,\n")


def test_parse_rejects_bad_yes_no():
    with pytest.raises(CoreImportError, match="Yes/No"):
        rows("1,Title,T,ICORE2026,A,Maybe,4606,,\n")


def test_parse_rejects_duplicate_core_id():
    with pytest.raises(CoreImportError, match="duplicate"):
        rows("1,A,A,ICORE2026,A,Yes,4606,,\n1,B,B,ICORE2026,B,Yes,4606,,\n")


def test_parse_rejects_unknown_rank_label():
    """Guard: propagates the rank normalizer's refusal with the row id."""
    with pytest.raises(CoreImportError, match="7"):
        rows("7,Title,T,ICORE2026,A+,Yes,4606,,\n")


def test_assign_ids_uses_acronym_then_title():
    rs = rows("1,Alpha Conf,AC,ICORE2026,A,Yes,4606,,\n2,Beta Conference,,ICORE2026,B,Yes,4606,,\n")
    assert assign_ids(rs) == {1: "ac", 2: "beta-conference"}


def test_assign_ids_disambiguates_every_collision_with_core_id():
    rs = rows("90003,Example Design Automation,EDAM,ICORE2026,A*,Yes,CSE,,\n90004,Example Digital Arts,EDAM,CORE2018,C,No,0806,,\n")
    assert assign_ids(rs) == {90003: "edam-core90003", 90004: "edam-core90004"}


def test_assign_ids_is_order_independent():
    a = rows("1,X,DAC,ICORE2026,A,Yes,4606,,\n2,Y,DAC,ICORE2026,A,Yes,4606,,\n3,Z,ZZ,ICORE2026,A,Yes,4606,,\n")
    assert assign_ids(a) == assign_ids(list(reversed(a)))


def test_row_to_venue_marks_current_edition():
    (r,) = rows("90001,Example Symposium on Processor Design,ESPD,ICORE2026,A*,Yes,CSE,,\n")
    v = row_to_venue(r, "espd", current_edition="ICORE2026")
    assert v["id"] == "espd"
    assert v["type"] == "conference"
    assert v["core"] == {"id": 90001}
    assert v["for_codes"] == ["CSE"]
    (rank,) = v["ranks"]
    assert rank["system"] == "core" and rank["value"] == "A*" and rank["current"] is True
    assert rank["edition"] == "ICORE2026"


def test_row_to_venue_marks_legacy_edition():
    (r,) = rows("90004,Example Digital Arts Meeting,EDAM,CORE2018,C,No,0806,,\n")
    (rank,) = row_to_venue(r, "edam", current_edition="ICORE2026")["ranks"]
    assert rank["current"] is False and rank["edition"] == "CORE2018"


def test_row_to_venue_carries_country():
    (r,) = rows("5,Some Conf,SC,CORE2018,National: USA,No,0803,,\n")
    (rank,) = row_to_venue(r, "sc", current_edition="ICORE2026")["ranks"]
    assert (rank["value"], rank["kind"], rank["country"], rank["raw"]) == ("National", "national", "USA", "National: USA")


def test_row_to_venue_omits_empty_fields():
    (r,) = rows("90008,Example Local IT Day,,CORE2017,L,No,,,\n")
    v = row_to_venue(r, "example-local-it-day", current_edition="ICORE2026")
    assert "for_codes" not in v and v["acronym"] is None


def test_rank_source_cites_the_portal_not_a_local_file():
    """Guard: venue files are committed, so they must not name our private copy of the export."""
    (r,) = rows("90001,Example Symposium on Processor Design,ESPD,ICORE2026,A*,Yes,CSE,,\n")
    (rank,) = row_to_venue(r, "espd")["ranks"]
    assert "portal.core.edu.au/conf-ranks" in rank["source"]
    assert "data/sources" not in rank["source"] and ".csv" not in rank["source"]
