"""Unit tests for checking candidate links and writing them into venues (card #5).

No network: a fake fetcher serves canned pages.
"""

import pytest

from conftrack.linkcheck import (
    Page,
    apply_links,
    check_candidates,
    check_url,
)


class FakeWeb:
    """Serves canned pages; records every URL requested."""

    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def __call__(self, url):
        self.requested.append(url)
        if url not in self.pages:
            raise OSError("unreachable")
        return self.pages[url]


def page(text, status=200, final=None, url="https://espd.example.org/"):
    return Page(status=status, final_url=final or url, text=text)


ROBOTS_OPEN = Page(404, "https://espd.example.org/robots.txt", "")


# --- one URL ---


def test_ok_when_page_loads_and_mentions_the_venue():
    web = FakeWeb({"https://espd.example.org/robots.txt": ROBOTS_OPEN, "https://espd.example.org/": page("Welcome to ESPD 2026")})
    r = check_url("https://espd.example.org/", ["ESPD"], web)
    assert (r.status, r.http) == ("ok", 200)


def test_page_not_mentioning_the_venue_is_rejected():
    """Guard: a parked or reused domain loads fine but is not the venue's site."""
    web = FakeWeb({"https://espd.example.org/robots.txt": ROBOTS_OPEN, "https://espd.example.org/": page("This domain is for sale")})
    assert check_url("https://espd.example.org/", ["ESPD"], web).status == "no-mention"


def test_mention_check_ignores_case_and_punctuation():
    web = FakeWeb({"https://sp.example.org/robots.txt": Page(404, "", ""), "https://sp.example.org/": page("IEEE S&P 2026", url="https://sp.example.org/")})
    assert check_url("https://sp.example.org/", ["SP"], web).status == "ok"


def test_http_error_is_reported_with_its_code():
    web = FakeWeb({"https://espd.example.org/robots.txt": ROBOTS_OPEN, "https://espd.example.org/": page("gone", status=404)})
    r = check_url("https://espd.example.org/", ["ESPD"], web)
    assert (r.status, r.http) == ("http-error", 404)


def test_unreachable_host_is_reported():
    assert check_url("https://nowhere.example.org/", ["X"], FakeWeb({})).status == "unreachable"


def test_robots_disallow_is_respected_and_the_page_is_not_fetched():
    """Guard: a site that forbids crawlers is never fetched."""
    web = FakeWeb(
        {
            "https://espd.example.org/robots.txt": Page(200, "https://espd.example.org/robots.txt", "User-agent: *\nDisallow: /\n"),
            "https://espd.example.org/": page("ESPD"),
        }
    )
    assert check_url("https://espd.example.org/", ["ESPD"], web).status == "disallowed"
    assert "https://espd.example.org/" not in web.requested


def test_robots_forbidden_status_counts_as_disallow_all():
    web = FakeWeb({"https://espd.example.org/robots.txt": Page(403, "", ""), "https://espd.example.org/": page("ESPD")})
    assert check_url("https://espd.example.org/", ["ESPD"], web).status == "disallowed"


def test_full_name_counts_as_a_mention():
    web = FakeWeb({"https://espd.example.org/robots.txt": ROBOTS_OPEN, "https://espd.example.org/": page("The 3rd Example Symposium on Processor Design")})
    assert check_url("https://espd.example.org/", ["XYZ", "Example Symposium on Processor Design"], web).status == "ok"


def test_redirect_to_a_parking_host_is_rejected():
    """Guard: lapsed domains bounce to ww1./ww16. parking hosts that echo the old name."""
    web = FakeWeb(
        {"https://espd.example.org/robots.txt": ROBOTS_OPEN, "https://espd.example.org/": page("ESPD", final="https://ww16.espd.example.org/?sub1=x")}
    )
    assert check_url("https://espd.example.org/", ["ESPD"], web).status == "parked"


def test_redirect_records_the_final_url():
    web = FakeWeb(
        {"https://espd.example.org/robots.txt": ROBOTS_OPEN, "https://espd.example.org/": page("ESPD", final="https://espd.example.org/2026/")}
    )
    assert check_url("https://espd.example.org/", ["ESPD"], web).final_url == "https://espd.example.org/2026/"


# --- many candidates ---

CANDS = {
    "espd": [
        {"source": "ccf-deadlines", "url": "https://espd2026.example.org/", "year": 2026, "strength": "strong", "similarity": 1.0, "ref": "conference/AI/espd.yml"},
        {"source": "wikidata", "url": "https://espd.example.org/", "year": None, "strength": "strong", "similarity": 1.0, "ref": "http://www.wikidata.org/entity/Q900002"},
        {"source": "wikidata", "url": "https://weak.example.org/", "year": None, "strength": "weak", "similarity": 0.2, "ref": "http://www.wikidata.org/entity/Q9"},
    ]
}
VENUES = [{"id": "espd", "name": "Example Symposium on Processor Design", "acronym": "ESPD", "type": "conference"}]


def web_all_ok():
    return FakeWeb(
        {
            "https://espd2026.example.org/robots.txt": Page(404, "", ""),
            "https://espd2026.example.org/": page("ESPD 2026 call for papers", url="https://espd2026.example.org/"),
            "https://espd.example.org/robots.txt": ROBOTS_OPEN,
            "https://espd.example.org/": page("ESPD series"),
        }
    )


def test_only_strong_candidates_are_checked():
    web = web_all_ok()
    checks = check_candidates(CANDS, VENUES, web)
    assert sorted(c["url"] for c in checks["espd"]) == ["https://espd.example.org/", "https://espd2026.example.org/"]
    assert "https://weak.example.org/" not in web.requested


def test_check_candidates_is_deterministic():
    assert check_candidates(CANDS, VENUES, web_all_ok()) == check_candidates(CANDS, VENUES, web_all_ok())


# --- writing links into venues ---


def checks_ok():
    return check_candidates(CANDS, VENUES, web_all_ok())


def test_apply_adds_homepage_and_latest_edition_with_provenance():
    [v], report = apply_links(VENUES, CANDS, checks_ok(), "2026-12-10")
    assert v["homepage"] == {
        "url": "https://espd.example.org/",
        "source_url": "https://www.wikidata.org/entity/Q900002",
        "verified": "2026-12-10",
    }
    assert v["editions"] == [
        {
            "year": 2026,
            "url": "https://espd2026.example.org/",
            "source_url": "https://github.com/ccfddl/ccf-deadlines/blob/main/conference/AI/espd.yml",
            "verified": "2026-12-10",
        }
    ]
    assert report["homepage_added"] == ["espd"] and report["edition_added"] == ["espd"]


def test_apply_leaves_input_untouched_and_is_idempotent():
    import copy

    before = copy.deepcopy(VENUES)
    once, _ = apply_links(VENUES, CANDS, checks_ok(), "2026-12-10")
    twice, report = apply_links(once, CANDS, checks_ok(), "2026-12-10")
    assert VENUES == before
    assert once == twice
    assert report["homepage_added"] == [] and report["edition_added"] == []


def test_failed_check_writes_nothing():
    web = web_all_ok()
    web.pages["https://espd.example.org/"] = page("domain for sale")
    [v], report = apply_links(VENUES, CANDS, check_candidates(CANDS, VENUES, web), "2026-12-10")
    assert "homepage" not in v
    assert report["failed"] == [("espd", "https://espd.example.org/", "no-mention")]


def test_hand_entered_links_are_never_overwritten():
    """Guard: curated data wins; a disagreement is reported, not resolved silently."""
    hand = dict(
        VENUES[0],
        homepage={"url": "https://hand.example.org/", "source_url": "https://hand.example.org/", "verified": "2026-12-01"},
        editions=[{"year": 2026, "url": "https://hand2026.example.org/", "location": "Here", "source_url": "https://hand.example.org/", "verified": "2026-12-01"}],
    )
    [v], report = apply_links([hand], CANDS, checks_ok(), "2026-12-10")
    assert v["homepage"]["url"] == "https://hand.example.org/"
    assert v["editions"][0]["url"] == "https://hand2026.example.org/"
    assert v["editions"][0]["location"] == "Here"
    assert ("espd", "homepage") in [c[:2] for c in report["conflicts"]]
    assert ("espd", "edition 2026") in [c[:2] for c in report["conflicts"]]


def test_same_link_rechecked_refreshes_the_check_date():
    once, _ = apply_links(VENUES, CANDS, checks_ok(), "2026-12-10")
    again, report = apply_links(once, CANDS, checks_ok(), "2026-12-20")
    assert again[0]["homepage"]["verified"] == "2026-12-20"
    assert again[0]["editions"][0]["verified"] == "2026-12-20"
    assert report["reverified"] == ["espd"]


def test_two_different_working_homepages_are_ambiguous_and_skipped():
    cands = {"espd": CANDS["espd"] + [dict(CANDS["espd"][1], url="https://espd-alt.example.org/")]}
    web = web_all_ok()
    web.pages["https://espd-alt.example.org/robots.txt"] = Page(404, "", "")
    web.pages["https://espd-alt.example.org/"] = page("ESPD mirror", url="https://espd-alt.example.org/")
    [v], report = apply_links(VENUES, cands, check_candidates(cands, VENUES, web), "2026-12-10")
    assert "homepage" not in v
    assert report["ambiguous"] == ["espd"]


@pytest.mark.parametrize("bad_date", ["10-12-2026", "2026-12-10T00:00", ""])
def test_apply_rejects_malformed_check_date(bad_date):
    with pytest.raises(ValueError, match="date"):
        apply_links(VENUES, CANDS, checks_ok(), bad_date)


def test_rejected_urls_are_never_written():
    """Guard: a link reviewed as wrong stays out even though its check passed."""
    [v], report = apply_links(VENUES, CANDS, checks_ok(), "2026-12-10", rejected={"https://espd.example.org/"})
    assert "homepage" not in v
    assert report["rejected"] == [("espd", "https://espd.example.org/")]


# --- a page cut off mid-download is a fetch error, not a crash ---------------------


def test_guard_a_truncated_response_is_reported_as_a_fetch_error(monkeypatch):
    """Guard: one server closing a chunked reply early stopped a whole extract-facts run.

    ``http.client.IncompleteRead`` is not an ``OSError``, so callers that treat
    ``OSError`` as "this page failed" let it escape. The fetcher must convert it.
    """
    import http.client
    import urllib.request

    from conftrack.linkcheck import http_fetcher

    class Cut:
        status = 200
        headers = http.client.HTTPMessage()

        def read(self, n=-1):
            raise http.client.IncompleteRead(b"")

        def geturl(self):
            return "https://x.org/cfp"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: Cut())
    with pytest.raises(OSError, match="IncompleteRead"):
        http_fetcher()("https://x.org/cfp")
