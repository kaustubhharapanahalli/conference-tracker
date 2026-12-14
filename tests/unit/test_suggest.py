"""Unit tests for model suggestions that a person approves (card #25).

The model is a fake client; nothing calls the live API or the network.
"""

import json
from types import SimpleNamespace

import pytest

from conftrack.linkcheck import Page
from conftrack.suggest import (
    DEFAULT_MODEL,
    MissingApiKey,
    apply_suggestions,
    approve_ids,
    build_request,
    make_client,
    parse_reply,
    review_interactive,
    suggest_facts,
    unknown_facts,
)

CFP = "https://espd.example.org/cfp"
GUIDE = "https://espd.example.org/authors"
LOCATOR = "Formatting requirements"


def _venue(**sub):
    meta = {"source_url": CFP, "verified": "2026-12-01"}
    ed = {"year": 2027, "url": "https://espd.example.org/", "source_url": "https://espd.example.org/", "verified": "2026-12-10"}
    if sub:
        ed["submission"] = {k: {"value": v, **meta, "basis": b} for k, (v, b) in sub.items()}
    return {"id": "espd", "name": "Example Symposium", "acronym": "ESPD", "type": "conference", "editions": [ed]}


PROPOSALS = {
    "espd": {
        "status": "ok",
        "year": 2027,
        "cfp_url": CFP,
        "guide_url": GUIDE,
        "facts": {"double_blind": {"value": True, "source_url": CFP, "offset": 4}},
    }
}

PAGES = {
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    CFP: Page(200, CFP, "<p>Reviewing is double-blind.</p>"),
    GUIDE: Page(200, GUIDE, "<h2>Formatting requirements</h2><p>Eight pages in the IEEE style.</p>"),
}


def fetch(url):
    if url not in PAGES:
        raise OSError("unreachable")
    return PAGES[url]


def _reply(payload, stop="end_turn"):
    blocks = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=json.dumps(payload))]
    return SimpleNamespace(stop_reason=stop, content=blocks)


class FakeClient:
    """Stands in for ``anthropic.Anthropic``: records each request, returns a canned reply."""

    def __init__(self, payload=None, stop="end_turn"):
        self.calls = []
        self.payload = payload
        self.stop = stop
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return _reply(self.payload, self.stop)


def _answer(found=True, value=None, page=GUIDE, locator=LOCATOR):
    return {"found": found, "value": value, "page_url": page, "locator": locator}


GOOD = {
    "page_limit": _answer(value=8),
    "template": _answer(value="ieee"),
    "references_excluded": _answer(found=False, value=False),
}


# --- which facts to ask about ---


def test_unknown_facts_leave_out_what_rules_or_files_or_earlier_suggestions_know():
    v = _venue(page_limit=(9, "hand"))
    taken = {"espd-2027-rebuttal"}
    got = unknown_facts(v, PROPOSALS["espd"], taken)
    assert "page_limit" not in got and "double_blind" not in got and "rebuttal" not in got
    assert got == ["references_excluded", "template", "preprints_allowed", "dual_submission_allowed", "open_access", "article_charge"]


# --- the request ---


def test_request_sends_page_text_and_asks_only_for_unknown_facts():
    req = build_request(_venue(), ["page_limit", "template"], [(CFP, "Reviewing is double-blind."), (GUIDE, "Eight pages.")], DEFAULT_MODEL)
    assert req["model"] == DEFAULT_MODEL == "claude-opus-5-5"
    text = json.dumps(req["messages"])
    assert "Reviewing is double-blind." in text and "Eight pages." in text and CFP in text
    schema = req["output_config"]["format"]["schema"]
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert set(schema["properties"]) == {"page_limit", "template"}
    assert schema["properties"]["template"]["properties"]["value"]["enum"][-1] == "other"
    assert schema["properties"]["page_limit"]["properties"]["page_url"]["enum"] == [CFP, GUIDE]
    assert req["fallbacks"] == "default" and req["betas"] == ["server-side-fallback-2026-07-01"]
    assert "thinking" not in req or req["thinking"] == {"type": "adaptive"}


def test_request_without_fallbacks_for_a_model_that_has_none():
    req = build_request(_venue(), ["page_limit"], [(CFP, "x")], "claude-haiku-5-5")
    assert "fallbacks" not in req and "betas" not in req


# --- the reply ---


def test_parse_keeps_found_facts_with_valid_values_only():
    payload = {
        "page_limit": _answer(value=8),
        "template": _answer(value="latex"),  # not a template: dropped
        "rebuttal": _answer(value=True, page="https://elsewhere.org/"),  # page not sent: dropped
        "open_access": _answer(found=False, value=True),  # not found: dropped
        "article_charge": _answer(value=False, locator="  Fees \n and   charges  "),
    }
    status, items = parse_reply(_reply(payload), ["page_limit", "template", "rebuttal", "open_access", "article_charge"], [CFP, GUIDE])
    assert status == "ok"
    assert items == [
        {"fact": "page_limit", "value": 8, "page_url": GUIDE, "locator": LOCATOR},
        {"fact": "article_charge", "value": False, "page_url": GUIDE, "locator": "Fees and charges"},
    ]


@pytest.mark.parametrize("stop, status", [("refusal", "refused"), ("max_tokens", "truncated")])
def test_parse_a_refusal_or_truncation_yields_nothing(stop, status):
    assert parse_reply(_reply(GOOD, stop), ["page_limit"], [GUIDE]) == (status, [])


def test_parse_bad_json_yields_nothing():
    reply = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="not json")])
    assert parse_reply(reply, ["page_limit"], [GUIDE]) == ("bad-reply", [])


# --- the whole step ---


def test_suggest_writes_pending_suggestions_with_locators():
    client = FakeClient(GOOD)
    items, runs = suggest_facts([_venue()], PROPOSALS, [], fetch, client, DEFAULT_MODEL, limit=5, delay=0, today="2026-12-12")
    assert runs == {"espd": "ok"}
    assert [(i["id"], i["value"], i["status"], i["locator"]) for i in items] == [
        ("espd-2027-page_limit", 8, "pending", LOCATOR),
        ("espd-2027-template", "ieee", "pending", LOCATOR),
    ]
    assert all(i["page_url"] == GUIDE and i["model"] == DEFAULT_MODEL for i in items)
    [call] = client.calls
    assert "double_blind" not in call["output_config"]["format"]["schema"]["properties"]  # rules already found it


def test_suggest_is_deterministic():
    a = suggest_facts([_venue()], PROPOSALS, [], fetch, FakeClient(GOOD), DEFAULT_MODEL, 5, 0, "2026-12-12")
    b = suggest_facts([_venue()], PROPOSALS, [], fetch, FakeClient(GOOD), DEFAULT_MODEL, 5, 0, "2026-12-12")
    assert a == b


def test_suggest_respects_the_limit():
    venues = [_venue(), {**_venue(), "id": "ecco"}]
    proposals = {**PROPOSALS, "ecco": PROPOSALS["espd"]}
    client = FakeClient(GOOD)
    _, runs = suggest_facts(venues, proposals, [], fetch, client, DEFAULT_MODEL, 1, 0, "2026-12-12")
    assert len(client.calls) == 1 and len(runs) == 1


def test_suggest_keeps_earlier_decisions_and_does_not_ask_again():
    earlier = [{"id": "espd-2027-page_limit", "venue": "espd", "year": 2027, "fact": "page_limit", "value": 7,
                "page_url": GUIDE, "locator": "x", "status": "rejected", "model": DEFAULT_MODEL, "suggested_on": "2026-12-01"}]
    client = FakeClient(GOOD)
    items, _ = suggest_facts([_venue()], PROPOSALS, earlier, fetch, client, DEFAULT_MODEL, 5, 0, "2026-12-12")
    assert items[0] == earlier[0]
    assert "page_limit" not in client.calls[0]["output_config"]["format"]["schema"]["properties"]


def test_suggest_respects_robots_txt():
    pages = dict(PAGES)
    pages["https://espd.example.org/robots.txt"] = Page(200, "", "User-agent: *\nDisallow: /")
    client = FakeClient(GOOD)
    items, runs = suggest_facts([_venue()], PROPOSALS, [], lambda u: pages[u], client, DEFAULT_MODEL, 5, 0, "2026-12-12")
    assert runs == {"espd": "unread"} and items == [] and client.calls == []


def test_suggest_skips_venues_whose_rules_run_failed():
    proposals = {"espd": {**PROPOSALS["espd"], "status": "cfp-unreachable"}}
    client = FakeClient(GOOD)
    items, runs = suggest_facts([_venue()], proposals, [], fetch, client, DEFAULT_MODEL, 5, 0, "2026-12-12")
    assert items == [] and runs == {} and client.calls == []


# --- the key ---


def test_missing_key_fails_clearly():
    with pytest.raises(MissingApiKey, match="ANTHROPIC_API_KEY"):
        make_client({})


# --- review ---


def _pending(fact="page_limit", value=8, status="pending"):
    return {"id": f"espd-2027-{fact}", "venue": "espd", "year": 2027, "fact": fact, "value": value,
            "page_url": GUIDE, "locator": LOCATOR, "status": status, "model": DEFAULT_MODEL, "suggested_on": "2026-12-12"}


def test_approve_ids_approves_only_listed_pending_suggestions():
    items = [_pending("page_limit"), _pending("template", "ieee"), _pending("rebuttal", True, "rejected")]
    out, report = approve_ids(items, ["espd-2027-page_limit", "espd-2027-rebuttal", "nope"])
    assert [i["status"] for i in out] == ["approved", "pending", "rejected"]
    assert report == {"approved": ["espd-2027-page_limit"], "not_pending": ["espd-2027-rebuttal"], "unknown": ["nope"]}
    assert items[0]["status"] == "pending"  # input untouched


def test_interactive_review_shows_page_and_locator_and_records_answers():
    items = [_pending("page_limit"), _pending("template", "ieee"), _pending("rebuttal", True)]
    answers = iter(["x", "a", "r", "s"])
    shown = []
    out, counts = review_interactive(items, lambda prompt: next(answers), shown.append)
    assert [i["status"] for i in out] == ["approved", "rejected", "pending"]
    assert counts == {"approved": 1, "rejected": 1, "skipped": 1}
    screen = "\n".join(shown)
    assert GUIDE in screen and LOCATOR in screen and "page_limit" in screen


def test_interactive_review_can_stop_early():
    items = [_pending("page_limit"), _pending("template", "ieee")]
    out, counts = review_interactive(items, lambda prompt: "q", lambda s: None)
    assert [i["status"] for i in out] == ["pending", "pending"] and counts == {"approved": 0, "rejected": 0, "skipped": 0}


# --- applying: the three guards ---


def test_only_approved_suggestions_are_written():
    """Guard: nothing is written without a person's approval."""
    items = [_pending("page_limit"), _pending("template", "ieee", "rejected"), _pending("rebuttal", True, "approved")]
    [v], report = apply_suggestions([_venue()], items, "2026-12-13")
    assert v["editions"][0]["submission"] == {
        "rebuttal": {"value": True, "source_url": GUIDE, "verified": "2026-12-13", "basis": "model-approved"}
    }
    assert report["written"] == ["espd-2027-rebuttal"]


@pytest.mark.parametrize("basis", ["rules", "hand"])
def test_a_suggestion_never_overwrites_rules_or_hand(basis):
    """Guard: an approved suggestion cannot replace what the rules or a person wrote."""
    v = _venue(page_limit=(9, basis))
    [w], report = apply_suggestions([v], [_pending("page_limit", 8, "approved")], "2026-12-13")
    assert w["editions"][0]["submission"]["page_limit"]["value"] == 9
    assert w["editions"][0]["submission"]["page_limit"]["basis"] == basis
    assert report["kept"] == ["espd-2027-page_limit"]


def test_the_locator_is_never_written_to_a_venue():
    """Guard: the locator stays in the work file."""
    from conftrack.store import dump_venue

    [v], _ = apply_suggestions([_venue()], [_pending("page_limit", 8, "approved")], "2026-12-13")
    assert LOCATOR not in dump_venue(v)
    assert set(v["editions"][0]["submission"]["page_limit"]) == {"value", "source_url", "verified", "basis"}


def test_apply_is_idempotent():
    items = [_pending("page_limit", 8, "approved")]
    [v], _ = apply_suggestions([_venue()], items, "2026-12-13")
    [w], report = apply_suggestions([v], items, "2027-01-01")
    assert w == v and report["unchanged"] == ["espd-2027-page_limit"]


def test_apply_rejects_a_bad_approved_value_and_writes_nothing():
    with pytest.raises(ValueError, match="page_limit"):
        apply_suggestions([_venue()], [_pending("page_limit", "eight", "approved")], "2026-12-13")


def test_apply_reports_a_missing_venue_or_edition():
    item = {**_pending("page_limit", 8, "approved"), "year": 1999}
    [v], report = apply_suggestions([_venue()], [item], "2026-12-13")
    assert report["missing"] == ["espd-2027-page_limit"] and "submission" not in v["editions"][0]
