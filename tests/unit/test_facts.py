"""Unit tests for reading submission facts from a call for papers (card #24).

Pages are canned; nothing touches the network. Only normalised values (a
number, a boolean or a template name) and character offsets are ever kept,
never page text.
"""

import pytest

from conftrack.facts import (
    EXTRACTORS,
    apply_facts,
    article_charge,
    double_blind,
    dual_submission_allowed,
    extract_facts,
    extract_from_text,
    find_guideline_links,
    open_access,
    page_limit,
    preprints_allowed,
    rebuttal,
    references_excluded,
    review_rows,
    template,
    visible_text,
)
from conftrack.linkcheck import Page
from conftrack.schema import SUBMISSION_FACTS


def value(extractor, text):
    found = extractor(text)
    return None if found is None else found.value


# --- visible text ---


def test_visible_text_keeps_inline_tags_together_and_splits_blocks():
    html = "<p>Up to <b>8</b> pages.</p><script>var x = '9 pages';</script><ul><li>A</li><li>B</li></ul>"
    assert visible_text(html) == "Up to 8 pages.\nA\nB"


def test_visible_text_is_deterministic():
    html = "<div>Double-blind <i>review</i></div><p>arXiv  ok</p>"
    assert visible_text(html) == visible_text(html)


# --- one extractor per fact ---


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Papers must not exceed 8 pages, excluding references.", 8),
        ("Submissions are limited to eight pages of content.", 8),
        ("Papers can be up to 9 (nine) pages long.", 9),
        ("There is an 8-page limit for the main text.", 8),
        ("The page limit is 12 including figures.", 12),
        ("Papers should be 10 pages excluding references.", 10),
        ("Long papers: up to 8 pages.\nShort papers: up to 4 pages.", 8),
        ("Full papers may be at most 10 pages. Posters: at most 2 pages.", 10),
        ("Camera-ready papers can be up to 9 pages.", None),
        ("Extended abstracts of at most 2 pages.", None),
        ("Visit our web pages for details.", None),
        ("Research papers up to 10 pages, industry papers up to 6 pages, regular papers up to 12 pages.", None),
        ("Submissions are limited to 500 pages.", None),
        ("Final versions of accepted papers will be given one additional page (up to 9 pages for long papers).", None),
        ("Long papers may have up to 8 pages. Accepted papers get one extra page (up to 9 pages).", 8),
        ("All papers must follow the ICAPS-27 page limits stated here.", None),
    ],
)
def test_page_limit(text, expected):
    assert value(page_limit, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Papers must not exceed 8 pages, excluding references.", True),
        ("Up to 8 pages plus unlimited pages for references.", True),
        ("Up to 8 pages, not including references and appendices.", True),
        ("References do not count towards the page limit.", True),
        ("The 10-page limit includes references.", False),
        ("Papers are limited to 10 pages including references.", False),
        ("Papers including references to prior work are welcome.", None),
        ("Please cite references properly.", None),
        ("8 pages excluding references; the limit includes references.", None),
    ],
)
def test_references_excluded(text, expected):
    assert value(references_excluded, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Papers must be formatted using the ACM template (acmart, sigconf).", "acm"),
        ("Use the IEEE conference format.", "ieee"),
        ("Submissions must follow Springer LNCS format.", "lncs"),
        ("Please use the NeurIPS 2027 style files.", "neurips"),
        ("Use the AAAI 2027 author kit.", "aaai"),
        ("Papers must use the ACL style files.", "acl"),
        ("Sponsored by IEEE and ACM.", None),
        ("Use the ACM template. IEEE format is also accepted.", None),
    ],
)
def test_template(text, expected):
    assert value(template, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Reviewing is double-blind.", True),
        ("The conference follows a double-anonymous review process.", True),
        ("Submissions must be anonymized.", True),
        ("Reviewing is single-blind; author names should appear.", False),
        ("Papers do not need to be anonymized.", False),
        ("Reviewing is not double-blind.", False),
        ("Research papers are double-blind. Main track reviewing is single-blind.", None),
        ("Demo papers are single-blind. Research papers are double-blind.", True),
        ("Nothing about reviewing here.", None),
    ],
)
def test_double_blind(text, expected):
    assert value(double_blind, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Author response period: May 3 to May 7.", True),
        ("There will be a rebuttal phase.", True),
        ("There is no rebuttal phase.", False),
        ("Papers are reviewed without a rebuttal.", False),
        ("Nothing here.", None),
    ],
)
def test_rebuttal(text, expected):
    assert value(rebuttal, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Authors may post their submissions on arXiv.", True),
        ("Posting a preprint on arXiv does not violate the anonymity policy.", True),
        ("Papers on arXiv are not considered prior publication.", True),
        ("Authors must not post their submissions to arXiv during review.", False),
        ("Preprints are not allowed.", False),
        ("Papers can be on arXiv but must not be advertised.", None),
        ("Cite related work fully.", None),
    ],
)
def test_preprints_allowed(text, expected):
    assert value(preprints_allowed, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Papers must not be concurrently submitted to another venue.", False),
        ("Papers that are simultaneously submitted elsewhere will be rejected.", False),
        ("Submissions under review elsewhere cannot be submitted.", False),
        ("Dual submissions are allowed.", True),
        ("Dual submissions are not allowed.", False),
        ("Having papers on arxiv is allowed per the dual submission policy.", None),
        ("Nothing here.", None),
    ],
)
def test_dual_submission_allowed(text, expected):
    assert value(dual_submission_allowed, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("The proceedings will be published open access.", True),
        ("All accepted papers are published as open-access articles.", True),
        ("Authors may choose to publish their paper open access for a fee.", None),
        ("The proceedings will not be open access.", False),
        ("Authors are encouraged to share their accepted paper in an open-access repository.", None),
        ("Authors may publish their accepted papers as open access in the proceedings by paying the fee.", None),
        ("Nothing here.", None),
    ],
)
def test_open_access(text, expected):
    assert value(open_access, text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("An APC of 400 EUR applies to each accepted paper.", True),
        ("There are no article processing charges.", False),
        ("Publication is free of charge: no publication fees.", False),
        ("The APC is covered by the conference.", False),
        ("Authors may include up to two additional pages subject to an overlength page charge.", None),
        ("Full papers can add 2 pages with additional page charges ($125 USD/page).", None),
        ("Authors at institutions not yet part of ACM Open will be required to pay an article processing charge (APC).", None),
        ("Authors have two primary options: the ACM Open model or paying Article Processing Charges (APCs).", None),
        ("Conference authors are eligible for a discounted Article Processing Charge (APC).", None),
        ("Nothing about apcs or fees.", None),
    ],
)
def test_article_charge(text, expected):
    assert value(article_charge, text) == expected


def test_every_fact_has_exactly_one_extractor():
    assert tuple(EXTRACTORS) == SUBMISSION_FACTS


def test_extractor_returns_the_offset_of_its_evidence_only():
    text = "Welcome.\nReviewing is double-blind."
    found = double_blind(text)
    assert found.value is True
    assert isinstance(found.offset, int) and text[found.offset :].lower().startswith("double")


def test_extract_from_text_is_deterministic_and_conservative():
    text = "Papers must not exceed 8 pages, excluding references. Reviewing is double-blind."
    a, b = extract_from_text(text), extract_from_text(text)
    assert a == b
    assert {k: f.value for k, f in a.items()} == {"page_limit": 8, "references_excluded": True, "double_blind": True}


# --- finding the submission guidelines ---


def test_guideline_link_is_found_on_the_same_site():
    html = (
        '<a href="/2027/submission-guidelines">Submission Guidelines</a>'
        '<a href="https://other.org/author-instructions">Instructions for authors</a>'
        '<a href="/2027/venue">Venue</a>'
    )
    assert find_guideline_links(html, "https://x.org/2027/cfp") == ["https://x.org/2027/submission-guidelines"]


# --- extracting over the network (canned) ---

CFP = "https://espd.example.org/cfp"
GUIDE = "https://espd.example.org/authors"


def _venue(**over):
    v = {
        "id": "espd",
        "name": "Example Symposium on Processor Design",
        "type": "conference",
        "categories": [{"node": "systems", "source_url": CFP, "verified": "2026-12-11", "basis": "cfp-topics"}],
        "editions": [{"year": 2027, "url": "https://espd.example.org/", "source_url": "https://espd.example.org/", "verified": "2026-12-10"}],
    }
    v.update(over)
    return v


def _fetcher(pages, log=None):
    def fetch(url):
        if log is not None:
            log.append(url)
        if url not in pages:
            raise OSError("unreachable")
        return pages[url]

    return fetch


PAGES = {
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    CFP: Page(200, CFP, '<p>Reviewing is double-blind.</p><a href="/authors">Author guidelines</a>'),
    GUIDE: Page(200, GUIDE, "<p>Papers must not exceed 10 pages, excluding references.</p>"),
}


def test_extract_reads_the_cfp_and_its_guidelines_page():
    found = extract_facts([_venue()], _fetcher(PAGES))
    f = found["espd"]
    assert f["status"] == "ok" and f["year"] == 2027 and f["guide_url"] == GUIDE
    assert {k: (v["value"], v["source_url"]) for k, v in f["facts"].items()} == {
        "page_limit": (10, GUIDE),
        "references_excluded": (True, GUIDE),
        "double_blind": (True, CFP),
    }
    assert all(isinstance(v["offset"], int) for v in f["facts"].values())


def test_extract_stores_no_page_text():
    found = extract_facts([_venue()], _fetcher(PAGES))
    flat = repr(found)
    assert "excluding" not in flat and "double-blind" not in flat and "Reviewing" not in flat


def test_extract_respects_robots_txt():
    pages = dict(PAGES)
    pages["https://espd.example.org/robots.txt"] = Page(200, "", "User-agent: *\nDisallow: /")
    log = []
    found = extract_facts([_venue()], _fetcher(pages, log))
    assert found["espd"]["status"] == "cfp-disallowed"
    assert log == ["https://espd.example.org/robots.txt"]


def test_pages_that_disagree_leave_the_fact_unknown():
    pages = dict(PAGES)
    pages[GUIDE] = Page(200, GUIDE, "<p>Reviewing is single-blind.</p>")
    f = extract_facts([_venue()], _fetcher(pages))["espd"]
    assert "double_blind" not in f["facts"] and f["conflicts"] == ["double_blind"]


def test_a_venue_without_an_edition_is_not_read():
    log = []
    found = extract_facts([_venue(editions=[])], _fetcher(PAGES, log))
    assert found["espd"]["status"] == "no-edition" and log == []


def test_without_a_known_cfp_the_cfp_link_is_followed_from_the_edition_page():
    pages = dict(PAGES)
    pages["https://espd.example.org/"] = Page(200, "https://espd.example.org/", '<a href="/cfp">Call for Papers</a>')
    f = extract_facts([_venue(categories=[])], _fetcher(pages))["espd"]
    assert f["status"] == "ok" and f["cfp_url"] == CFP


@pytest.mark.parametrize(
    "url",
    [
        "https://espd.example.org/Conferences/2027/CallForWorkshops",
        "https://espd.example.org/2027/journal-track-call-for-papers/",
        "https://espd.example.org/2027/call-for-demos",
        "https://conf.researchr.org/track/cain-2027/cain-2027-call-for-papers",
        "https://conf.researchr.org/committee/cain-2027/cain-2027-call-for-papers-program-committee",
        "https://espd.example.org/2027/call-for-svs/",
    ],
)
def test_a_cfp_for_another_track_is_not_read(url):
    """Guard: a call recorded for a workshop, a journal track or a co-located event is not this venue's main call."""
    pages = dict(PAGES)
    pages["https://conf.researchr.org/robots.txt"] = Page(404, "", "")
    log = []
    v = _venue(acronym="ESPD", categories=[{"node": "systems", "source_url": url, "verified": "2026-12-11", "basis": "cfp-topics"}])
    f = extract_facts([v], _fetcher(pages, log))["espd"]
    assert url not in log and f["facts"] == {} and f["status"] == "other-track"


def test_another_track_cfp_falls_back_to_the_main_call_on_the_edition_page():
    pages = dict(PAGES)
    pages["https://espd.example.org/"] = Page(
        200, "https://espd.example.org/", '<a href="/workshops-cfp">Call for Workshops</a><a href="/cfp">Call for Papers</a>'
    )
    v = _venue(categories=[{"node": "systems", "source_url": "https://espd.example.org/workshops-cfp", "verified": "2026-12-11", "basis": "cfp-topics"}])
    f = extract_facts([v], _fetcher(pages))["espd"]
    assert f["status"] == "ok" and f["cfp_url"] == CFP


def test_only_a_link_that_names_papers_is_followed_as_the_main_call():
    """Guard: a bare "Call for ..." link (volunteers, pop-ups) is not taken for the call for papers."""
    pages = dict(PAGES)
    pages["https://espd.example.org/"] = Page(
        200, "https://espd.example.org/", '<a href="/vol">Call for Volunteers</a><a href="/calls">Calls</a>'
    )
    log = []
    f = extract_facts([_venue(categories=[])], _fetcher(pages, log))["espd"]
    assert f["status"] == "no-cfp" and "https://espd.example.org/vol" not in log


def test_researchr_main_track_of_the_venue_is_read():
    url = "https://conf.researchr.org/track/espd-2027/espd-2027-research-track"
    pages = {"https://conf.researchr.org/robots.txt": Page(404, "", ""), url: Page(200, url, "<p>Reviewing is double-blind.</p>")}
    v = _venue(acronym="ESPD", categories=[{"node": "systems", "source_url": url, "verified": "2026-12-11", "basis": "cfp-topics"}])
    assert extract_facts([v], _fetcher(pages))["espd"]["status"] == "ok"


# --- applying ---


def _proposals(**facts):
    return {
        "espd": {
            "status": "ok",
            "year": 2027,
            "cfp_url": CFP,
            "facts": {k: {"value": v, "source_url": CFP, "offset": 3} for k, v in facts.items()},
        }
    }


def test_apply_writes_facts_with_source_date_and_basis():
    [v], report = apply_facts([_venue()], _proposals(page_limit=8, double_blind=True), "2026-12-12")
    assert v["editions"][0]["submission"] == {
        "page_limit": {"value": 8, "source_url": CFP, "verified": "2026-12-12", "basis": "rules"},
        "double_blind": {"value": True, "source_url": CFP, "verified": "2026-12-12", "basis": "rules"},
    }
    assert report["written"] == ["espd/page_limit", "espd/double_blind"]


def test_apply_never_writes_the_evidence_offset():
    [v], _ = apply_facts([_venue()], _proposals(page_limit=8), "2026-12-12")
    assert "offset" not in v["editions"][0]["submission"]["page_limit"]


def test_apply_is_idempotent_and_keeps_verified_when_unchanged():
    [v], _ = apply_facts([_venue()], _proposals(page_limit=8), "2026-12-12")
    [w], report = apply_facts([v], _proposals(page_limit=8), "2027-01-05")
    assert w == v and report["unchanged"] == ["espd/page_limit"]


def test_apply_updates_a_rules_fact_whose_value_changed():
    [v], _ = apply_facts([_venue()], _proposals(page_limit=8), "2026-12-12")
    [w], report = apply_facts([v], _proposals(page_limit=9), "2027-01-05")
    assert w["editions"][0]["submission"]["page_limit"] == {
        "value": 9, "source_url": CFP, "verified": "2027-01-05", "basis": "rules"
    }
    assert report["written"] == ["espd/page_limit"]


@pytest.mark.parametrize("basis", ["hand", "model-approved"])
def test_apply_never_overwrites_a_persons_fact(basis):
    """Guard: ``basis: hand`` (and a person's approval) always wins over the rules."""
    kept = {"value": 12, "source_url": "https://x.org/", "verified": "2026-01-01", "basis": basis}
    v = _venue()
    v["editions"][0]["submission"] = {"page_limit": dict(kept)}
    [w], report = apply_facts([v], _proposals(page_limit=8), "2026-12-12")
    assert w["editions"][0]["submission"]["page_limit"] == kept
    assert report["kept_person"] == ["espd/page_limit"]


def test_apply_skips_proposals_that_are_not_ok():
    p = _proposals(page_limit=8)
    p["espd"]["status"] = "no-cfp"
    [v], report = apply_facts([_venue()], p, "2026-12-12")
    assert "submission" not in v["editions"][0] and report["skipped"] == ["espd"]


def test_apply_rejects_a_bad_value_and_writes_nothing():
    """Guard: a value outside the fact's type stops the whole apply."""
    with pytest.raises(ValueError, match="template"):
        apply_facts([_venue()], _proposals(page_limit=8, template="latex-ish"), "2026-12-12")


def test_apply_rejects_a_bad_date():
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        apply_facts([_venue()], _proposals(page_limit=8), "12/12/2026")


def test_apply_does_not_mutate_its_input():
    venues = [_venue()]
    apply_facts(venues, _proposals(page_limit=8), "2026-12-12")
    assert "submission" not in venues[0]["editions"][0]


def test_unknown_stays_absent_never_false():
    """Guard: a fact the rules did not find is not written, not written as false."""
    [v], _ = apply_facts([_venue()], _proposals(double_blind=True), "2026-12-12")
    assert set(v["editions"][0]["submission"]) == {"double_blind"}


def test_review_rows_hold_values_and_offsets_only():
    found = extract_facts([_venue()], _fetcher(PAGES))
    [row] = review_rows([_venue()], found)
    assert row["page_limit"] == "10" and row["double_blind"] == "yes" and row["rebuttal"] == ""
    assert "guide@" in row["evidence"] and "cfp@" in row["evidence"]
    assert "excluding" not in repr(row)


def test_review_rows_leave_out_venues_with_nothing_to_read():
    found = {"espd": {"status": "no-edition", "year": None, "facts": {}, "conflicts": []}}
    assert review_rows([_venue()], found) == []


def test_requests_to_one_host_wait_between_them(monkeypatch):
    """Guard: the rate limit holds between every page request after the first."""
    import conftrack.categories as categories  # the shared polite getter does the waiting

    slept = []
    monkeypatch.setattr(categories.time, "sleep", slept.append)
    extract_facts([_venue()], _fetcher(PAGES), delay=2.0)
    assert slept == [2.0]  # robots.txt, then the call, then (after a wait) the guidelines page
