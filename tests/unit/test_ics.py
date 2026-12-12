"""Unit tests for the calendar feeds (card #9): RFC 5545 text, events and feeds."""

import re

import icalendar
import pytest

from conftrack.ics import build_feeds, calendar, escape, fold, venue_events
from conftrack.taxonomy import parse_taxonomy

GEN = "2026-12-10"
CCF = "https://github.com/ccfddl/ccf-deadlines/blob/main/conference/ML/icml.yml"
TAX = parse_taxonomy(
    [
        {"id": "ai", "name": "Artificial Intelligence"},
        {"id": "ml", "name": "Machine Learning", "parent": "ai"},
        {"id": "systems", "name": "Systems"},
    ]
)


def venue(vid="icml", deadlines=None, nodes=("ml",), current=True, year=2027):
    return {
        "id": vid,
        "acronym": vid.upper(),
        "name": f"International Conference {vid}",
        "ranks": [{"system": "core", "value": "A*", "edition": "ICORE2026", "current": current}],
        "categories": [{"node": n} for n in nodes],
        "editions": [
            {
                "year": year,
                "url": f"https://{vid}.cc/{year}",
                "source_url": CCF,
                "verified": GEN,
                "deadlines": (
                    deadlines
                    if deadlines is not None
                    else [
                        {"kind": "abstract", "due": "2027-01-22T23:59:59-12:00", "timezone_label": "AoE"},
                        {
                            "kind": "paper",
                            "due": "2027-01-29T23:59:59-12:00",
                            "timezone_label": "AoE",
                            "source_url": "https://icml.cc/Conferences/2027/CallForPapers",
                            "verified": GEN,
                        },
                        {"kind": "notification", "due": "2027-05-01T23:59:59-12:00", "estimated": True},
                    ]
                ),
            }
        ],
    }


def props(event_lines):
    """Unfolded event properties as {name: value}; names without parameters."""
    return {line.split(":", 1)[0].split(";")[0]: line.split(":", 1)[1] for line in event_lines}


# --- text rules -----------------------------------------------------------------


def test_escape_backslash_semicolon_comma_newline():
    assert escape("a\\b;c,d\ne") == "a\\\\b\\;c\\,d\\ne"


def test_fold_keeps_lines_within_75_octets_and_never_splits_a_character():
    line = "DESCRIPTION:" + "é" * 100  # two octets each
    parts = fold(line)
    assert all(len(p.encode()) <= 75 for p in parts)
    assert all(p.startswith(" ") for p in parts[1:])
    assert "".join([parts[0]] + [p[1:] for p in parts[1:]]) == line


def test_short_lines_are_not_folded():
    assert fold("SUMMARY:ICML") == ["SUMMARY:ICML"]


# --- events -----------------------------------------------------------------------


def test_each_deadline_is_one_event_at_its_instant_in_utc():
    events = venue_events(venue(), GEN)
    assert len(events) == 3
    p = props(events[0])
    assert p["DTSTART"] == "20270123T115959Z"  # 23:59:59 AoE on 22 January
    assert p["DTSTAMP"] == "20261210T000000Z"
    assert p["SUMMARY"] == "ICML 2027: Abstract deadline"
    assert p["URL"] == "https://icml.cc/2027"
    assert p["TRANSP"] == "TRANSPARENT"
    assert "DTEND" not in p  # a deadline is an instant (RFC 5545, 3.6.1)


def test_event_text_says_how_the_date_is_known_and_where_it_came_from():
    events = venue_events(venue(), GEN)
    abstract, paper, notification = (props(e)["DESCRIPTION"] for e in events)
    assert "As stated: Fri 22 Jan 2027\\, 23:59 AoE" in abstract
    assert "From ccf-deadlines" in abstract and CCF in abstract
    assert "Found on the venue's own page" in paper and "icml.cc/Conferences/2027" in paper
    assert "Estimated from the previous edition" in notification


def test_a_wikicfp_date_says_it_came_from_wikicfp_not_the_venue_page():
    event = "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=900027"
    d = {"kind": "paper", "due": "2027-01-29T23:59:59-12:00", "timezone_label": "AoE (assumed)", "source_url": event,
         "verified": GEN, "basis": "wikicfp"}
    (text,) = (props(e)["DESCRIPTION"] for e in venue_events(venue(deadlines=[d]), GEN))
    assert "From WikiCFP" in text and "venue's own page" in text and "Found on" not in text and event in text


def test_estimated_dates_are_tentative_and_say_so():
    p = props(venue_events(venue(), GEN)[2])
    assert p["STATUS"] == "TENTATIVE" and p["SUMMARY"].endswith("(estimated)")
    assert props(venue_events(venue(), GEN)[1])["STATUS"] == "CONFIRMED"


def test_uids_are_stable_when_a_date_moves():
    # A calendar client matches events by UID; a moved date must update, not duplicate.
    moved = venue(deadlines=[{"kind": "paper", "due": "2027-02-05T23:59:59-12:00"}])
    first = venue(deadlines=[{"kind": "paper", "due": "2027-01-29T23:59:59-12:00"}])
    assert props(venue_events(first, GEN)[0])["UID"] == props(venue_events(moved, GEN)[0])["UID"]


def test_two_rounds_of_the_same_kind_get_distinct_uids():
    two = venue(
        deadlines=[
            {"kind": "paper", "due": "2027-01-29T23:59:59-12:00", "label": "Cycle 1"},
            {"kind": "paper", "due": "2027-05-29T23:59:59-12:00", "label": "Cycle 2"},
        ]
    )
    events = venue_events(two, GEN)
    assert len({props(e)["UID"] for e in events}) == 2
    assert props(events[1])["SUMMARY"] == "ICML 2027: Full paper deadline (Cycle 2)"


def test_a_stated_zone_other_than_aoe_is_named():
    pt = venue(deadlines=[{"kind": "paper", "due": "2026-12-25T17:00:00-08:00", "timezone_label": "PT"}])
    assert "17:00 PT (UTC−8)" in props(venue_events(pt, GEN)[0])["DESCRIPTION"]


def test_guard_a_due_time_without_an_offset_is_refused():
    with pytest.raises(ValueError, match="offset"):
        venue_events(venue(deadlines=[{"kind": "paper", "due": "2027-01-29T23:59:59"}]), GEN)


def test_guard_an_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="kind"):
        venue_events(venue(deadlines=[{"kind": "keynote", "due": "2027-01-29T23:59:59-12:00"}]), GEN)


# --- calendars ------------------------------------------------------------------


def test_calendar_is_valid_icalendar_with_crlf_lines():
    text = calendar("ICML deadlines", venue_events(venue(), GEN))
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    cal = icalendar.Calendar.from_ical(text)
    assert str(cal["VERSION"]) == "2.0" and cal["PRODID"]
    events = cal.walk("VEVENT")
    assert [e["SUMMARY"] for e in events][0] == "ICML 2027: Abstract deadline"
    assert events[0].decoded("DTSTART").isoformat() == "2027-01-23T11:59:59+00:00"
    for e in events:
        for required in ("UID", "DTSTAMP", "DTSTART"):
            assert required in e


def test_guard_an_empty_calendar_is_refused():
    # RFC 5545 requires at least one component in a calendar.
    with pytest.raises(ValueError, match="no events"):
        calendar("Empty", [])


def test_guard_duplicate_uids_are_refused():
    events = venue_events(venue(), GEN)
    with pytest.raises(ValueError, match="UID"):
        calendar("Twice", events + events)


# --- feeds ------------------------------------------------------------------------


def test_feeds_per_venue_and_per_area_with_its_sub_areas():
    feeds = build_feeds([venue(), venue("osdi", nodes=("systems",))], TAX, GEN)
    assert sorted(feeds) == ["areas/ai.ics", "areas/ml.ics", "areas/systems.ics", "venues/icml.ics", "venues/osdi.ics"]
    ai = icalendar.Calendar.from_ical(feeds["areas/ai.ics"])
    assert {str(e["SUMMARY"]).split()[0] for e in ai.walk("VEVENT")} == {"ICML"}


def test_area_feeds_hold_submission_deadlines_only_venue_feeds_hold_all():
    feeds = build_feeds([venue()], TAX, GEN)
    kinds = lambda text: [str(e["SUMMARY"]).split(": ")[1].split(" deadline")[0] for e in icalendar.Calendar.from_ical(text).walk("VEVENT")]  # noqa: E731
    assert kinds(feeds["areas/ml.ics"]) == ["Abstract", "Full paper"]
    assert kinds(feeds["venues/icml.ics"]) == ["Abstract", "Full paper", "Notification"]


def test_area_feeds_leave_out_venues_with_only_a_legacy_rank():
    # As the site does by default.
    feeds = build_feeds([venue(current=False)], TAX, GEN)
    assert sorted(feeds) == ["venues/icml.ics"]


def test_without_a_taxonomy_only_venue_feeds_are_built():
    assert sorted(build_feeds([venue()], None, GEN)) == ["venues/icml.ics"]


def test_venues_without_deadlines_get_no_feed():
    assert build_feeds([venue(deadlines=[])], TAX, GEN) == {}


def test_feeds_are_byte_identical_whatever_order_the_venues_arrive_in():
    vs = [venue(), venue("osdi", nodes=("systems",)), venue("neurips", nodes=("ml",))]
    assert build_feeds(vs, TAX, GEN) == build_feeds(list(reversed(vs)), TAX, GEN)


def test_area_events_are_in_time_order():
    early = venue("aaa", deadlines=[{"kind": "paper", "due": "2027-01-01T23:59:59-12:00"}])
    feeds = build_feeds([venue(), early], TAX, GEN)
    starts = re.findall(r"DTSTART:(\S+)", feeds["areas/ml.ics"])
    assert starts == sorted(starts)


def test_editions_whose_deadlines_all_passed_over_a_year_ago_are_left_out():
    """Past editions are history for the venue page, not calendar events (card #12)."""
    v = venue()
    old = {"year": 2024, "source_url": CCF, "verified": GEN,
           "deadlines": [{"kind": "paper", "due": "2025-12-01T23:59:59-12:00"}]}
    recent = {"year": 2025, "source_url": CCF, "verified": GEN,
              "deadlines": [{"kind": "paper", "due": "2025-12-11T23:59:59-12:00"}]}
    v["editions"] = [old, recent] + v["editions"]
    years = [title for e in venue_events(v, GEN) for title in e if title.startswith("SUMMARY:")]
    assert not any(" 2024:" in t for t in years) and any(" 2025:" in t for t in years)


def test_a_venue_with_only_old_editions_gets_no_feed():
    v = venue(deadlines=[{"kind": "paper", "due": "2024-01-01T23:59:59-12:00"}])
    assert build_feeds([v], TAX, GEN) == {}
