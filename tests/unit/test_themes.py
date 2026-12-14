"""Unit tests for cross-cutting research themes (card #23).

Pages are canned; nothing touches the network. Only theme ids, our own
vocabulary terms and taxonomy node ids are ever stored, never page text.
"""

import copy

import pytest

from conftrack.linkcheck import Page
from conftrack.taxonomy import parse_taxonomy
from conftrack.themes import (
    MAX_VIA,
    ThemeError,
    apply_themes,
    extract_themes,
    parse_themes,
    propose_themes,
    review_rows,
    score_themes,
    topic_themes,
)

TAX = parse_taxonomy(
    [
        {"id": "ai", "name": "AI"},
        {"id": "robotics", "name": "Robotics", "parent": "ai"},
        {"id": "computer-vision", "name": "CV", "parent": "ai"},
        {"id": "systems", "name": "Systems"},
        {"id": "networking", "name": "Networking", "parent": "systems"},
        {"id": "wireless-mobile", "name": "Wireless", "parent": "networking"},
        {"id": "intelligent-transportation", "name": "ITS"},
    ]
)

RAW = [
    {
        "id": "av",
        "name": "Autonomous vehicles",
        "keywords": ["autonomous driving", "self-driving", "intelligent transportation", "v2x"],
        "core_nodes": ["intelligent-transportation"],
        "related_nodes": ["robotics", "computer-vision", "wireless-mobile"],
    },
    {
        "id": "wireless",
        "name": "Wireless",
        "keywords": ["wireless", "v2x", "5g"],
        "core_nodes": ["wireless-mobile"],
        "related_nodes": ["networking"],
    },
    {"id": "robots", "name": "Robots", "keywords": ["robot", "robotics"], "core_nodes": ["robotics"], "related_nodes": []},
]
THEMES = parse_themes(RAW, TAX)
CFP = "https://x.example.org/cfp"


def cat(node, url="https://x.example.org/cfp-old"):
    return {"node": node, "source_url": url, "verified": "2026-12-11", "basis": "cfp-topics"}


# --- the vocabulary and its guards ---


def test_vocabulary_parses_in_file_order_with_normalised_keywords():
    assert [t.id for t in THEMES] == ["av", "wireless", "robots"]
    assert THEMES[0].keywords[1] == "self-driving"
    assert THEMES[0].core_nodes == ("intelligent-transportation",)


def test_parsing_is_deterministic():
    assert parse_themes(copy.deepcopy(RAW), TAX) == parse_themes(copy.deepcopy(RAW), TAX)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda r: r[0].update(id="Bad Id"), "slug"),
        (lambda r: r[1].update(id="av"), "duplicate"),
        (lambda r: r[0].update(name=" "), "name"),
        (lambda r: r[0].update(keywords=["ok", " "]), "blank"),
        (lambda r: r[0].update(keywords=["v2x", "V2X"]), "twice"),
        (lambda r: r[0].update(core_nodes=["no-such-node"]), "no-such-node"),
        (lambda r: r[0].update(related_nodes=["intelligent-transportation"]), "both"),
        (lambda r: r[0].update(colour="red"), "unknown key"),
        (lambda r: r[0].pop("keywords"), "keywords"),
        (lambda r: r[0].update(keywords=[]), "keywords"),
    ],
)
def test_vocabulary_guards(change, message):
    raw = copy.deepcopy(RAW)
    change(raw)
    with pytest.raises(ThemeError, match=message):
        parse_themes(raw, TAX)


def test_node_ids_are_only_checked_when_a_taxonomy_is_given():
    raw = copy.deepcopy(RAW)
    raw[0]["core_nodes"] = ["no-such-node"]
    assert parse_themes(raw)[0].core_nodes == ("no-such-node",)


def test_a_keyword_may_serve_two_themes():
    """Themes cut across each other: V2X is both a vehicle and a wireless topic."""
    hits = score_themes("<p>V2X links</p>", THEMES)
    assert hits == {"av": {"v2x": 1}, "wireless": {"v2x": 1}}


# --- scoring a page ---


def test_scoring_ignores_case_hyphens_plurals_and_markup():
    html = '<div class="autonomous driving"><p>Self Driving cars, ROBOTS and robotics; robotic</p></div>'
    assert score_themes(html, THEMES) == {"av": {"self-driving": 1}, "robots": {"robot": 1, "robotics": 1}}


def test_scripts_and_styles_are_not_read():
    assert score_themes("<script>var wireless = 1</script><style>.v2x{}</style>", THEMES) == {}


def test_topic_list_bullets_name_themes():
    html = "<p>Topics of interest include:</p><ul><li>Autonomous driving</li><li>Wireless sensing (5G)</li></ul>"
    assert topic_themes(html, THEMES) == {"av", "wireless"}


LLM = parse_themes(
    [{"id": "llm", "name": "LLMs", "keywords": ["large language model", "llm"], "ignore_near": ["policy", "author", "tool"]}]
)


def test_a_sentence_with_an_ignore_word_does_not_count():
    """Calls now carry a policy on authors using LLM tools; that names no topic."""
    html = "<p>Authors may use large language models (LLMs) as writing tools. See the policy.</p>"
    assert score_themes(html, LLM) == {}


def test_ignore_words_apply_per_sentence_and_per_theme():
    html = "<p>LLM agents and LLM evaluation. Authors may use LLMs.</p>"
    assert score_themes(html, LLM) == {"llm": {"llm": 2}}
    both = parse_themes(RAW + [{"id": "llm", "name": "LLMs", "keywords": ["v2x"], "ignore_near": ["policy"]}])
    assert score_themes("<p>V2X policy.</p>", both) == {"av": {"v2x": 1}, "wireless": {"v2x": 1}}


def test_a_topics_bullet_is_read_whole_even_with_an_ignore_word():
    html = "<p>Topics of interest:</p><ul><li>LLM tools for program synthesis</li></ul>"
    assert topic_themes(html, LLM) == {"llm"}


def test_ignore_words_must_be_text():
    raw = copy.deepcopy(RAW)
    raw[0]["ignore_near"] = ["policy", ""]
    with pytest.raises(ThemeError, match="ignore_near"):
        parse_themes(raw, TAX)


# --- proposing themes ---


def test_one_hit_in_a_topics_bullet_names_the_theme():
    got = propose_themes(THEMES, [], TAX, {"av": {"autonomous driving": 1}}, {"av"}, CFP)
    assert got == [{"theme": "av", "level": "named", "via": ["autonomous driving"], "basis": "cfp-keywords", "source_url": CFP}]


def test_one_passing_mention_outside_a_topics_list_is_not_enough():
    assert propose_themes(THEMES, [], TAX, {"av": {"autonomous driving": 1}}, set(), CFP) == []


def test_two_mentions_on_the_page_name_the_theme():
    got = propose_themes(THEMES, [], TAX, {"av": {"autonomous driving": 1, "v2x": 1}}, set(), CFP)
    assert got[0]["level"] == "named" and got[0]["via"] == ["autonomous driving", "v2x"]


def test_a_core_node_names_the_theme_with_its_categorys_source():
    got = propose_themes(THEMES, [cat("intelligent-transportation")], TAX)
    assert got == [
        {"theme": "av", "level": "named", "via": ["intelligent-transportation"], "basis": "nodes", "source_url": "https://x.example.org/cfp-old"}
    ]


def test_a_related_node_alone_gives_related():
    got = propose_themes(THEMES, [cat("computer-vision")], TAX)
    assert got == [{"theme": "av", "level": "related", "via": ["computer-vision"], "basis": "nodes", "source_url": "https://x.example.org/cfp-old"}]


def test_an_ancestor_of_a_carried_node_counts_as_carried():
    got = {p["theme"]: p for p in propose_themes(THEMES, [cat("wireless-mobile")], TAX)}
    assert got["wireless"]["level"] == "named"  # core node
    assert got["av"]["level"] == "related"


def test_the_call_naming_a_theme_beats_a_related_node():
    got = propose_themes(THEMES, [cat("robotics")], TAX, {"av": {"self-driving": 3}}, set(), CFP)
    av = [p for p in got if p["theme"] == "av"][0]
    assert av["level"] == "named" and av["basis"] == "cfp-keywords" and av["source_url"] == CFP


def test_cfp_hits_are_ignored_without_a_cfp_url():
    """A page that is not the call for papers (status no-cfp) is for review only."""
    assert propose_themes(THEMES, [], TAX, {"av": {"self-driving": 5}}, {"av"}, None) == []


def test_via_is_capped_and_ordered_by_hits_then_term():
    many = parse_themes([{"id": "x", "name": "X", "keywords": ["a1", "a2", "a3", "a4", "a5"]}])
    hits = {"x": {"a5": 1, "a1": 1, "a3": 4, "a2": 1, "a4": 2}}
    [got] = propose_themes(many, [], None, hits, set(), CFP)
    assert len(got["via"]) == MAX_VIA == 4
    assert got["via"] == ["a3", "a4", "a1", "a2"]


def test_proposals_follow_vocabulary_order():
    got = propose_themes(THEMES, [cat("robotics"), cat("wireless-mobile")], TAX)
    assert [p["theme"] for p in got] == ["av", "wireless", "robots"]


# --- extracting from pages ---

PAGES = {
    "https://x.example.org/robots.txt": Page(404, "", ""),
    "https://x.example.org/2027/": Page(200, "https://x.example.org/2027/", '<a href="/cfp">Call for Papers</a>'),
    "https://x.example.org/cfp": Page(
        200, CFP, "<p>Topics of interest:</p><ul><li>Autonomous driving in secret-phrase cities</li><li>Wireless links</li></ul>"
    ),
    "https://blocked.example.org/robots.txt": Page(200, "", "User-agent: *\nDisallow: /"),
}

VENUES = [
    {"id": "x", "name": "X", "type": "conference", "editions": [{"year": 2027, "url": "https://x.example.org/2027/", "source_url": "https://s.org", "verified": "2026-12-01"}],
     "categories": [cat("robotics")]},
    {"id": "b", "name": "B", "type": "conference", "homepage": {"url": "https://blocked.example.org/", "source_url": "https://s.org", "verified": "2026-12-01"},
     "categories": [cat("wireless-mobile")]},
    {"id": "n", "name": "No link", "type": "conference"},
]


def make_fetch(log):
    def fetch(url):
        log.append(url)
        if url not in PAGES:
            raise OSError("unreachable")
        return PAGES[url]

    return fetch


def test_extract_reads_the_call_and_keeps_only_vocabulary_terms():
    log = []
    found = extract_themes(VENUES, THEMES, TAX, make_fetch(log))
    assert list(found) == ["b", "x"]  # unlinked venue skipped, sorted by id
    x = found["x"]
    assert x["status"] == "ok" and x["cfp_url"] == CFP
    assert x["hits"] == {"av": {"autonomous driving": 1}, "wireless": {"wireless": 1}}
    assert x["in_topics"] == ["av", "wireless"]
    assert [(p["theme"], p["level"], p["basis"]) for p in x["proposals"]] == [
        ("av", "named", "cfp-keywords"),
        ("wireless", "named", "cfp-keywords"),
        ("robots", "named", "nodes"),
    ]
    assert "secret-phrase" not in repr(found)


def test_extract_respects_robots_and_still_proposes_from_nodes():
    """Guard: a disallowed page is never fetched."""
    log = []
    found = extract_themes(VENUES, THEMES, TAX, make_fetch(log))
    assert "https://blocked.example.org/" not in log
    b = found["b"]
    assert b["status"] == "disallowed" and b["hits"] == {}
    assert [(p["theme"], p["level"]) for p in b["proposals"]] == [("av", "related"), ("wireless", "named")]


def test_extract_is_deterministic():
    a = extract_themes(VENUES, THEMES, TAX, make_fetch([]), workers=3)
    b = extract_themes(list(reversed(VENUES)), THEMES, TAX, make_fetch([]), workers=1)
    assert a == b


def test_a_call_that_is_not_html_is_not_scored():
    """Guard: a PDF decoded as text is noise ("5g" turns up in compressed bytes)."""
    pdf = "%PDF-1.7\n" + "\ufffd\x00 5g 6g 5g \ufffd\x01" * 200
    pages = dict(PAGES)
    pages["https://x.example.org/2027/"] = Page(200, "https://x.example.org/2027/", '<a href="/cfp.pdf">Call for Papers</a>')
    pages["https://x.example.org/cfp.pdf"] = Page(200, "https://x.example.org/cfp.pdf", pdf)
    found = extract_themes(VENUES[:1], THEMES, TAX, lambda u: pages[u])
    x = found["x"]
    assert x["status"] == "cfp-not-html" and x["hits"] == {} and x["cfp_url"] is None
    assert [(p["theme"], p["basis"]) for p in x["proposals"]] == [("av", "nodes"), ("robots", "nodes")]


def test_binary_detection_spares_ordinary_pages():
    from conftrack.themes import looks_binary

    assert looks_binary("%PDF-1.4 ...")
    assert looks_binary("ab\ufffd\x00" * 100)
    assert not looks_binary("<html><p>Topics: wireless, caf\u00e9 \u2013 5G</p></html>" * 50)
    assert not looks_binary("")


def test_review_rows_summarise_levels():
    found = extract_themes(VENUES, THEMES, TAX, make_fetch([]))
    rows = {r["id"]: r for r in review_rows(VENUES, found)}
    assert rows["x"]["named"] == "av; wireless; robots" and rows["x"]["related"] == ""
    assert rows["b"]["related"] == "av"


# --- applying proposals ---


def prop(theme, level="named", via=("v2x",), basis="cfp-keywords", url=CFP):
    return {"theme": theme, "level": level, "via": list(via), "basis": basis, "source_url": url}


V = {"id": "x", "name": "X", "type": "conference"}


def test_apply_writes_entries_with_the_date():
    out, report = apply_themes([dict(V)], {"x": {"status": "ok", "proposals": [prop("av")]}}, THEMES, "2026-12-12")
    assert out[0]["themes"] == [
        {"theme": "av", "level": "named", "via": ["v2x"], "source_url": CFP, "verified": "2026-12-12", "basis": "cfp-keywords"}
    ]
    assert report["updated"] == ["x"]


def test_reapplying_is_idempotent_and_keeps_the_verified_date():
    props = {"x": {"status": "ok", "proposals": [prop("av"), prop("robots", "related", ["robotics"], "nodes")]}}
    once, _ = apply_themes([dict(V)], props, THEMES, "2026-12-12")
    twice, report = apply_themes(once, props, THEMES, "2027-01-05")
    assert twice == once
    assert report["unchanged"] == ["x"] and report["updated"] == []


def test_a_changed_entry_gets_the_new_date_and_others_keep_theirs():
    once, _ = apply_themes([dict(V)], {"x": {"status": "ok", "proposals": [prop("av"), prop("wireless")]}}, THEMES, "2026-12-12")
    props = {"x": {"status": "ok", "proposals": [prop("av", via=["v2x", "self-driving"]), prop("wireless")]}}
    twice, report = apply_themes(once, props, THEMES, "2027-01-05")
    assert [e["verified"] for e in twice[0]["themes"]] == ["2027-01-05", "2026-12-12"]
    assert report["updated"] == ["x"]


def test_hand_entries_are_never_overwritten():
    """Guard: basis hand wins over any proposal for the same theme."""
    hand = {"theme": "av", "level": "related", "via": [], "source_url": "https://h.org", "verified": "2026-01-01", "basis": "hand"}
    v = dict(V, themes=[hand])
    out, report = apply_themes([v], {"x": {"status": "ok", "proposals": [prop("av"), prop("robots")]}}, THEMES, "2026-12-12")
    assert out[0]["themes"][0] == hand
    assert [e["theme"] for e in out[0]["themes"]] == ["av", "robots"]
    assert report["kept_hand"] == ["x"]


def test_unread_call_keeps_earlier_cfp_entries_and_refreshes_node_entries():
    old = [
        {"theme": "av", "level": "named", "via": ["v2x"], "source_url": CFP, "verified": "2026-12-01", "basis": "cfp-keywords"},
        {"theme": "robots", "level": "named", "via": ["robotics"], "source_url": CFP, "verified": "2026-12-01", "basis": "nodes"},
    ]
    props = {"x": {"status": "unreachable", "proposals": [prop("av", "related", ["robotics"], "nodes"), prop("wireless", via=["wireless-mobile"], basis="nodes")]}}
    out, report = apply_themes([dict(V, themes=old)], props, THEMES, "2026-12-12")
    assert [(e["theme"], e["basis"]) for e in out[0]["themes"]] == [("av", "cfp-keywords"), ("wireless", "nodes")]
    assert out[0]["themes"][0] == old[0]
    assert report["not_read"] == ["x"]


def test_an_entry_dropped_from_proposals_is_removed():
    once, _ = apply_themes([dict(V)], {"x": {"status": "ok", "proposals": [prop("av")]}}, THEMES, "2026-12-12")
    twice, _ = apply_themes(once, {"x": {"status": "ok", "proposals": []}}, THEMES, "2026-12-13")
    assert "themes" not in twice[0]


def test_apply_leaves_venues_without_proposals_and_the_input_untouched():
    venues = [dict(V), dict(V, id="y")]
    before = copy.deepcopy(venues)
    out, _ = apply_themes(venues, {"x": {"status": "ok", "proposals": [prop("av")]}}, THEMES, "2026-12-12")
    assert venues == before and out[1] == before[1]


@pytest.mark.parametrize(
    "proposals, date_, message",
    [
        ({"x": {"status": "ok", "proposals": [prop("av")]}}, "12/12/2026", "YYYY-MM-DD"),
        ({"x": {"status": "ok", "proposals": [prop("nope")]}}, "2026-12-12", "nope"),
        ({"x": {"status": "ok", "proposals": [prop("av", level="maybe")]}}, "2026-12-12", "level"),
        ({"x": {"status": "ok", "proposals": [prop("av", basis="hand")]}}, "2026-12-12", "basis"),
        ({"x": {"status": "ok", "proposals": [prop("av", via=["a", "b", "c", "d", "e"])]}}, "2026-12-12", "via"),
        ({"x": {"status": "ok", "proposals": [prop("av"), prop("av")]}}, "2026-12-12", "twice"),
    ],
)
def test_apply_guards(proposals, date_, message):
    with pytest.raises(ValueError, match=message):
        apply_themes([dict(V)], proposals, THEMES, date_)
