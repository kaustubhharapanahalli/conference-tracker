"""Unit tests for the WikiCFP reader and the fill rules (card #18).

Every page is an invented fixture under ``tests/fixtures/wikicfp/`` that
mimics WikiCFP's layout; nothing here touches the network.
"""

from datetime import date
from pathlib import Path

import pytest

from conftrack import wikicfp
from conftrack.linkcheck import Page
from conftrack.schema import validate_venue
from conftrack.wikicfp import (
    BASE,
    MIN_INTERVAL,
    TIMEZONE_LABEL,
    Lookup,
    Throttle,
    WikiCFP,
    event_url,
    fill_from_wikicfp,
    parse_event,
    parse_search,
    search_url,
    wikicfp_due,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures/wikicfp"
TODAY = date(2026, 12, 10)
EVENT = event_url(900027)
CCF = "https://github.com/ccfddl/ccf-deadlines/blob/main/conference/AI/espd.yml"
CFP = "https://espd2027.example.org/cfp"


class FakeTime:
    """A clock that only moves when something sleeps on it."""

    def __init__(self):
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s


@pytest.fixture
def clock(monkeypatch):
    t = FakeTime()
    monkeypatch.setattr(wikicfp, "time", t)
    return t


def site(robots="robots.txt", search="search_espd.html", event="event_espd2027.html"):
    """A fetcher over the fixtures that records each request with the fake time it was made."""
    pages = {
        f"{BASE}/robots.txt": (FIX / robots).read_text(),
        search_url("ESPD"): (FIX / search).read_text(),
        search_url("HW"): (FIX / search).read_text(),  # lists "HW@ESPD 2027", the workshop
        EVENT: (FIX / event).read_text(),
    }
    calls: list[tuple[str, float]] = []

    def fetch(url):
        calls.append((url, wikicfp.time.monotonic()))
        if url not in pages:
            return Page(404, url, "")
        return Page(200, url, pages[url])

    return fetch, calls


ESPD = {"id": "espd", "name": "Example Symposium on Processor Design", "acronym": "ESPD"}


# --- parsing ------------------------------------------------------------------


def test_search_page_lists_each_event_with_its_name():
    hits = parse_search((FIX / "search_espd.html").read_text())
    assert [(h.eventid, h.title) for h in hits] == [(900027, "ESPD 2027"), (900028, "HW@ESPD 2027"), (900026, "ESPD 2026")]
    assert hits[0].name == "Ninth Example Symposium on Processor Design"


def test_event_page_gives_abstract_submission_and_notification_dates():
    ev = parse_event((FIX / "event_espd2027.html").read_text(), EVENT)
    assert ev.title == "ESPD 2027"
    assert ev.name == "Ninth Example Symposium on Processor Design"
    assert ev.series == "Example Symposium on Processor Design"
    assert ev.dates == {"abstract": date(2027, 1, 15), "paper": date(2027, 1, 22), "notification": date(2027, 4, 2)}
    assert ev.skipped == ()


def test_guard_a_date_without_a_parseable_value_is_skipped_and_named():
    html = (FIX / "event_espd2027.html").read_text()
    html = html.replace('<span property="v:startDate" content="2027-04-02T00:00:00">Apr 2, 2027</span>', "TBD")
    ev = parse_event(html, EVENT)
    assert "notification" not in ev.dates
    assert ev.skipped == ("Notification Due",)


def test_the_visible_date_is_used_when_the_machine_readable_one_is_missing():
    html = (FIX / "event_espd2027.html").read_text()
    html = html.replace('content="2027-01-22T00:00:00">Jan 22, 2027', ">Jan 23, 2027")
    assert parse_event(html, EVENT).dates["paper"] == date(2027, 1, 23)


def test_a_date_only_value_becomes_end_of_day_anywhere_on_earth():
    assert wikicfp_due(date(2027, 1, 22)) == "2027-01-22T23:59:59-12:00"
    assert TIMEZONE_LABEL == "AoE (assumed)"


# --- rate limit and robots -----------------------------------------------------


def test_guard_rate_limit_spaces_every_request_at_least_five_seconds(clock):
    fetch, calls = site()
    t = Throttle(fetch)
    for _ in range(4):
        t(EVENT)
    times = [at for _, at in calls]
    assert all(b - a >= MIN_INTERVAL for a, b in zip(times, times[1:]))
    assert clock.slept == [MIN_INTERVAL] * 3  # the first request does not wait


def test_guard_rate_limit_below_five_seconds_is_refused():
    with pytest.raises(ValueError, match="5"):
        Throttle(lambda u: Page(200, u, ""), interval=4.9)


def test_a_longer_crawl_delay_in_robots_txt_is_honoured(clock):
    fetch, calls = site()
    pages = {f"{BASE}/robots.txt": "User-agent: *\nDisallow:\nCrawl-delay: 9\n"}

    def slow(url):
        return Page(200, url, pages[url]) if url in pages else fetch(url)

    reader = WikiCFP(slow)
    reader.lookup("ESPD", ESPD["name"], 2027)
    times = [at for _, at in calls]
    assert len(times) == 2 and times[1] - times[0] >= 9


def test_guard_robots_disallow_stops_before_any_wikicfp_page(clock):
    fetch, calls = site(robots="robots_disallow.txt")
    got = WikiCFP(fetch).lookup("ESPD", ESPD["name"], 2027)
    assert got.status == "disallowed"
    assert [u for u, _ in calls] == [f"{BASE}/robots.txt"]


# --- finding the event ----------------------------------------------------------


def test_lookup_finds_the_edition_by_acronym_year_and_name(clock):
    fetch, calls = site()
    got = WikiCFP(fetch).lookup("ESPD", ESPD["name"], 2027)
    assert got == Lookup("found", EVENT, (("abstract", date(2027, 1, 15)), ("paper", date(2027, 1, 22)), ("notification", date(2027, 4, 2))))
    assert [u for u, _ in calls] == [f"{BASE}/robots.txt", search_url("ESPD"), EVENT]


def test_guard_unknown_venue_is_not_found_and_no_event_page_is_read(clock):
    fetch, calls = site()
    got = WikiCFP(fetch).lookup("ESPD", ESPD["name"], 2031)
    assert got.status == "not-found" and got.url is None
    assert EVENT not in [u for u, _ in calls]


def test_guard_a_workshop_at_the_venue_is_not_the_venue(clock):
    fetch, _ = site()
    assert WikiCFP(fetch).lookup("HW", "Example Hardware Workshop", 2027).status == "not-found"


def test_guard_same_acronym_other_name_is_refused(clock):
    fetch, _ = site()
    got = WikiCFP(fetch).lookup("ESPD", "European Society of Pastry Decorators", 2027)
    assert got.status == "name-mismatch"


def test_an_unreachable_site_is_reported_not_raised(clock):
    def down(url):
        raise OSError("unreachable")

    assert WikiCFP(down).lookup("ESPD", ESPD["name"], 2027).status == "unreachable"


# --- filling a venue -------------------------------------------------------------


def venue(deadlines, year=2027):
    return {**ESPD, "type": "conference", "editions": [{"year": year, "source_url": CCF, "verified": "2026-12-01", "deadlines": deadlines}]}


FOUND = Lookup("found", EVENT, (("abstract", date(2027, 1, 15)), ("paper", date(2027, 1, 22)), ("notification", date(2027, 4, 2))))


def from_wikicfp(kind, day):
    return {"kind": kind, "due": wikicfp_due(day), "timezone_label": TIMEZONE_LABEL, "source_url": EVENT, "verified": TODAY.isoformat(), "basis": "wikicfp"}


def test_estimated_and_missing_dates_are_filled_with_the_event_page_as_source():
    est = {"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "timezone_label": "AoE", "estimated": True}
    updated, report = fill_from_wikicfp([venue([est])], lambda *a: FOUND, TODAY)
    (v,) = updated
    assert v["editions"][0]["deadlines"] == [
        from_wikicfp("abstract", date(2027, 1, 15)),
        from_wikicfp("paper", date(2027, 1, 22)),
        from_wikicfp("notification", date(2027, 4, 2)),
    ]
    validate_venue(v)
    assert report["espd"]["status"] == "found" and report["espd"]["filled"] == ["abstract", "paper", "notification"]


def test_guard_a_date_found_on_the_venue_page_is_never_overwritten():
    checked = {"kind": "paper", "due": "2027-01-23T23:59:59-12:00", "timezone_label": "AoE", "source_url": CFP, "verified": "2026-12-01"}
    updated, report = fill_from_wikicfp([venue([checked])], lambda *a: FOUND, TODAY)
    (v,) = updated
    assert checked in v["editions"][0]["deadlines"]
    assert [d["kind"] for d in v["editions"][0]["deadlines"] if d.get("basis") == "wikicfp"] == ["abstract", "notification"]
    assert report["espd"]["kept"] == [{"kind": "paper", "kept": checked["due"], "wikicfp": wikicfp_due(date(2027, 1, 22)), "source_url": CFP}]


def test_a_ccf_deadlines_date_is_kept_too():
    ccf = {"kind": "paper", "due": "2027-01-22T23:59:59-12:00", "timezone_label": "AoE"}
    updated, report = fill_from_wikicfp([venue([ccf])], lambda *a: FOUND, TODAY)
    assert ccf in updated[0]["editions"][0]["deadlines"]
    assert "paper" not in report["espd"]["filled"]


def test_nothing_to_fill_makes_no_request():
    full = [
        {"kind": "abstract", "due": "2027-01-15T23:59:59-12:00"},
        {"kind": "paper", "due": "2027-01-22T23:59:59-12:00"},
        {"kind": "notification", "due": "2027-04-02T23:59:59-12:00"},
    ]

    def boom(*a):
        raise AssertionError("no lookup expected")

    assert fill_from_wikicfp([venue(full)], boom, TODAY) == ([], {})


def test_past_editions_are_not_looked_up():
    def boom(*a):
        raise AssertionError("no lookup expected")

    assert fill_from_wikicfp([venue([], year=2025)], boom, TODAY) == ([], {})


def test_a_kind_with_several_rounds_is_left_alone():
    rounds = [
        {"kind": "paper", "label": "Cycle 1", "due": "2026-06-01T23:59:59-12:00", "estimated": True},
        {"kind": "paper", "label": "Cycle 2", "due": "2026-10-01T23:59:59-12:00", "estimated": True},
    ]
    updated, report = fill_from_wikicfp([venue(rounds)], lambda *a: FOUND, TODAY)
    papers = [d for d in updated[0]["editions"][0]["deadlines"] if d["kind"] == "paper"]
    assert papers == rounds
    assert report["espd"]["several_rounds"] == ["paper"]


def test_a_failed_lookup_changes_nothing_and_is_reported():
    updated, report = fill_from_wikicfp([venue([])], lambda *a: Lookup("not-found"), TODAY)
    assert updated == [] and report["espd"]["status"] == "not-found"


def test_a_venue_without_an_acronym_is_skipped_without_a_request():
    v = venue([])
    v["acronym"] = None

    def boom(*a):
        raise AssertionError("no lookup expected")

    _, report = fill_from_wikicfp([v], boom, TODAY)
    assert report["espd"]["status"] == "no-acronym"


def test_filling_is_deterministic_and_does_not_modify_its_input():
    import copy

    v = venue([{"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "estimated": True}])
    before = copy.deepcopy(v)
    a = fill_from_wikicfp([v], lambda *x: FOUND, TODAY)
    b = fill_from_wikicfp([copy.deepcopy(before)], lambda *x: FOUND, TODAY)
    assert a == b and v == before


def test_refilling_a_filled_venue_changes_nothing():
    v = venue([{"kind": "paper", "due": "2026-11-14T23:59:59-12:00", "estimated": True}])
    (once,), _ = fill_from_wikicfp([v], lambda *x: FOUND, TODAY)
    again, _ = fill_from_wikicfp([once], lambda *x: FOUND, date(2026, 12, 17))
    assert again == []
