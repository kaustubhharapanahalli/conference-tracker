"""Unit tests for proposing categories from a venue's call for papers (card #5).

Pages are canned; nothing touches the network. Only taxonomy node ids and the
taxonomy's own keywords are ever stored, never page text.
"""

import pytest

from conftrack.categories import (
    MIN_HITS,
    apply_categories,
    extract_categories,
    find_cfp_links,
    propose,
    propose_from_topics,
    score_text,
    topic_items,
)
from conftrack.linkcheck import Page
from conftrack.taxonomy import parse_taxonomy

TAX = parse_taxonomy(
    [
        {"id": "ai", "name": "AI", "keywords": ["artificial intelligence"]},
        {"id": "machine-learning", "name": "ML", "parent": "ai", "keywords": ["machine learning"]},
        {"id": "deep-learning", "name": "DL", "parent": "machine-learning", "keywords": ["neural network", "deep learning"]},
        {"id": "graph-learning", "name": "GL", "parent": "machine-learning", "keywords": ["graph neural network"]},
        {"id": "computer-vision", "name": "CV", "parent": "ai", "keywords": ["computer vision", "object detection"]},
        {"id": "databases", "name": "DB", "keywords": ["database", "query processing"]},
        {"id": "reinforcement-learning", "name": "RL", "parent": "machine-learning", "keywords": ["reinforcement learning"]},
        {"id": "robotics", "name": "Robotics", "parent": "ai", "keywords": ["robotics"]},
        {"id": "privacy", "name": "Privacy", "keywords": ["differential privacy"], "topic_words": ["privacy"]},
    ]
)


# --- finding the call for papers ---


def test_cfp_link_is_found_by_text_or_address_and_resolved():
    html = """<a href="/2027/">Home</a> <a href="cfp.html">Call for Papers</a>
              <a href="https://espd.example.org/calls/research-track">Research</a>
              <a href="https://elsewhere.example.com/call-for-papers">Other</a>"""
    assert find_cfp_links(html, "https://espd.example.org/2027/") == [
        "https://espd.example.org/2027/cfp.html",
        "https://espd.example.org/calls/research-track",
    ]


def test_cfp_link_may_be_on_a_sibling_subdomain():
    html = '<a href="https://conf.example.org/track/cfp">CFP</a>'
    assert find_cfp_links(html, "https://www.example.org/") == ["https://conf.example.org/track/cfp"]


# --- scoring text ---


def test_longest_keyword_wins_so_substrings_are_not_double_counted():
    hits = score_text("Topics: graph neural networks; graph neural network theory; neural networks", TAX)
    assert hits == {"graph-learning": {"graph neural network": 2}, "deep-learning": {"neural network": 1}}


def test_matching_ignores_case_hyphens_and_plurals_but_needs_word_boundaries():
    hits = score_text("Machine-Learning, DATABASES, databased", TAX)
    assert hits == {"machine-learning": {"machine learning": 1}, "databases": {"database": 1}}


def test_markup_is_not_matched():
    assert score_text('<div class="machine learning">x</div>', TAX) == {}


# --- proposing nodes ---


def test_propose_keeps_strong_nodes_and_drops_implied_ancestors():
    hits = {
        "graph-learning": {"graph neural network": 3},
        "machine-learning": {"machine learning": 4},
        "computer-vision": {"computer vision": 1, "object detection": 1},
        "databases": {"database": 1},  # one passing mention: too weak
    }
    got = propose(hits, TAX, min_hits=2)
    assert [p["node"] for p in got] == ["graph-learning", "computer-vision"]
    assert got[0] == {"node": "graph-learning", "hits": 3, "keywords": ["graph neural network"]}


def test_default_threshold_is_three_hits():
    """Two hits proved too weak on the 2026-12-10 run (ACL tagged robotics)."""
    assert MIN_HITS == 3
    assert [p["node"] for p in propose({"robotics": {"robotics": 2}, "nlp-x": {}}, TAX)] == []
    assert [p["node"] for p in propose({"robotics": {"robotics": 3}}, TAX)] == ["robotics"]


def test_propose_caps_the_number_of_nodes():
    hits = {n: {"k": 5} for n in ["deep-learning", "graph-learning", "computer-vision", "databases"]}
    assert len(propose(hits, TAX, limit=2)) == 2


def test_propose_is_deterministic_on_ties():
    hits = {"databases": {"database": 2}, "computer-vision": {"computer vision": 2}}
    assert [p["node"] for p in propose(hits, TAX)] == [p["node"] for p in propose(dict(reversed(list(hits.items()))), TAX)]


# --- the whole extraction over canned pages ---

VENUE = {
    "id": "espd",
    "name": "Example Symposium",
    "acronym": "ESPD",
    "type": "conference",
    "homepage": {"url": "https://espd.example.org/", "source_url": "https://s", "verified": "2026-12-10"},
    "editions": [{"year": 2026, "url": "https://espd.example.org/2026/", "source_url": "https://s", "verified": "2026-12-10"}],
}


class Web:
    def __init__(self, pages):
        self.pages, self.requested = pages, []

    def __call__(self, url):
        self.requested.append(url)
        if url not in self.pages:
            raise OSError("unreachable")
        return self.pages[url]


def site(cfp_text, robots=""):
    return Web(
        {
            "https://espd.example.org/robots.txt": Page(200, "", robots),
            "https://espd.example.org/2026/": Page(200, "https://espd.example.org/2026/", '<a href="cfp">Call for papers</a>'),
            "https://espd.example.org/2026/cfp": Page(200, "https://espd.example.org/2026/cfp", cfp_text),
        }
    )


def test_extraction_reads_the_newest_editions_cfp_and_records_no_page_text():
    text = "We invite papers on graph neural networks, graph neural network scaling, graph neural network theory, and computer vision, object detection, computer vision."
    web = site(text)
    out = extract_categories([VENUE], TAX, web)
    assert out == {
        "espd": {
            "page": "https://espd.example.org/2026/",
            "cfp_url": "https://espd.example.org/2026/cfp",
            "status": "ok",
            "method": "keywords",
            "proposals": [
                {"node": "graph-learning", "hits": 3, "keywords": ["graph neural network"]},
                {"node": "computer-vision", "hits": 3, "keywords": ["computer vision", "object detection"]},
            ],
            "unmatched_topics": [],
        }
    }
    assert "We invite" not in repr(out)


def test_extraction_respects_robots_txt():
    """Guard: a site that forbids crawlers is not read."""
    web = site("graph neural networks", robots="User-agent: *\nDisallow: /\n")
    assert extract_categories([VENUE], TAX, web)["espd"]["status"] == "disallowed"
    assert web.requested == ["https://espd.example.org/robots.txt"]


def test_venue_without_link_is_skipped():
    assert extract_categories([{"id": "x", "name": "X", "type": "conference"}], TAX, Web({})) == {}


def test_extraction_is_deterministic():
    text = "graph neural networks and computer vision and object detection"
    assert extract_categories([VENUE], TAX, site(text)) == extract_categories([VENUE], TAX, site(text))


# --- writing accepted proposals ---

PROPOSALS = {
    "espd": {
        "page": "https://espd.example.org/2026/",
        "cfp_url": "https://espd.example.org/2026/cfp",
        "status": "ok",
        "proposals": [{"node": "graph-learning", "hits": 2, "keywords": ["graph neural network"]}],
    }
}


def test_apply_writes_nodes_with_the_cfp_as_evidence():
    [v], report = apply_categories([VENUE], PROPOSALS, TAX, "2026-12-11")
    assert v["categories"] == [
        {"node": "graph-learning", "source_url": "https://espd.example.org/2026/cfp", "verified": "2026-12-11", "basis": "cfp-keywords"}
    ]
    assert report["updated"] == ["espd"]


def test_apply_never_touches_hand_entered_categories():
    """Guard: a person's categories win over keyword matching."""
    hand = dict(VENUE, categories=[{"node": "databases", "source_url": "https://h", "verified": "2026-12-01", "basis": "hand"}])
    [v], report = apply_categories([hand], PROPOSALS, TAX, "2026-12-11")
    assert v["categories"] == hand["categories"] and report["kept_hand"] == ["espd"]


def test_apply_replaces_its_own_earlier_keyword_categories_and_is_idempotent():
    once, _ = apply_categories([VENUE], PROPOSALS, TAX, "2026-12-11")
    twice, report = apply_categories(once, PROPOSALS, TAX, "2026-12-11")
    assert once == twice and report["updated"] == []


def test_apply_rejects_nodes_missing_from_the_taxonomy():
    bad = {"espd": dict(PROPOSALS["espd"], proposals=[{"node": "nope", "hits": 9, "keywords": []}])}
    with pytest.raises(ValueError, match="nope"):
        apply_categories([VENUE], bad, TAX, "2026-12-11")


# --- topic lists: one bullet, one vote (card #5) ---

TOPICS_PAGE = """
<nav><ul><li>Home</li><li>Topics</li><li>Robotics workshop</li></ul></nav>
<h2>Call for Papers</h2>
<p>Topics of interest include, but are not limited to:</p>
<ul>
  <li><b>Reinforcement learning</b> (exploration, robotics, offline methods)</li>
  <li>Graph neural networks: expressivity, scaling</li>
  <li>Visual understanding
    <ul><li>object detection</li><li>tracking</li></ul>
  </li>
  <li>Benchmarks and evaluation practice</li>
</ul>
<h2>Important dates</h2>
<ul><li>Database of accepted papers opens</li></ul>
"""


def test_topic_items_reads_the_list_after_the_topics_phrase_only():
    assert topic_items(TOPICS_PAGE) == [
        ("Reinforcement learning", "exploration, robotics, offline methods"),
        ("Graph neural networks", "expressivity, scaling"),
        ("Visual understanding", "object detection; tracking"),
        ("Benchmarks and evaluation practice", ""),
    ]


def test_page_without_a_topics_list_has_no_items():
    assert topic_items("<p>We welcome papers on databases.</p><ul><li>Home</li></ul>") == []


def test_each_bullet_votes_once_by_its_heading_before_its_details():
    """The "robotics" inside the RL bullet's details must not count as robotics."""
    got, unmatched = propose_from_topics(topic_items(TOPICS_PAGE), TAX)
    assert [p["node"] for p in got] == ["reinforcement-learning", "graph-learning", "computer-vision"]
    assert got[2] == {"node": "computer-vision", "items": 1, "keywords": ["object detection"]}
    assert unmatched == ["Benchmarks and evaluation practice"]


def test_topic_votes_drop_implied_ancestors_and_rank_by_votes():
    items = [("Machine learning", ""), ("Reinforcement learning", ""), ("Deep reinforcement learning", ""), ("Databases", "")]
    got, _ = propose_from_topics(items, TAX)
    assert [(p["node"], p["items"]) for p in got] == [("reinforcement-learning", 2), ("databases", 1)]


def test_extraction_prefers_the_topics_list_over_page_keywords():
    web = site(TOPICS_PAGE)
    out = extract_categories([VENUE], TAX, web)["espd"]
    assert out["method"] == "topics"
    assert [p["node"] for p in out["proposals"]] == ["reinforcement-learning", "graph-learning", "computer-vision"]
    assert out["unmatched_topics"] == ["Benchmarks and evaluation practice"]


def test_apply_records_which_method_found_the_category():
    found = extract_categories([VENUE], TAX, site(TOPICS_PAGE))
    [v], _ = apply_categories([VENUE], found, TAX, "2026-12-11")
    assert {c["basis"] for c in v["categories"]} == {"cfp-topics"}


def test_topic_words_count_inside_bullets_but_not_on_the_whole_page():
    """Guard: "privacy" in a footer link must not tag a venue; in a bullet it is a topic."""
    assert score_text("<a>Privacy policy</a> privacy privacy", TAX) == {}
    got, _ = propose_from_topics([("Privacy", "")], TAX)
    assert [p["node"] for p in got] == ["privacy"]


def test_in_a_long_list_a_node_needs_two_votes_counting_its_descendants():
    """One stray bullet among many is not a research area of the venue."""
    items = [
        ("Deep learning", ""),
        ("Neural networks", ""),
        ("Reinforcement learning", ""),
        ("Graph neural networks", ""),
        ("Machine learning", ""),
        ("Robotics", ""),
    ]
    got, _ = propose_from_topics(items, TAX)
    # Robotics, RL and graph learning have one vote each and are left out.
    # Machine learning is shown: 5 of its 6 bullets are machine learning, and
    # deep learning explains only 2 of them (see the test of that rule below).
    assert [(p["node"], p["items"]) for p in got] == [("machine-learning", 5), ("deep-learning", 2)]


def test_a_topics_list_mostly_unmatched_falls_back_to_page_keywords():
    """A list that is mostly not our topics (journal names, dates) is not trusted.

    Fewer than half its bullets matched, so the whole page's keywords decide,
    and the unmatched headings are still reported for review.
    """
    page = """
    <p>Topics of interest include:</p>
    <ul><li>Databases</li><li>Journal of Examples</li><li>Letters on Things</li></ul>
    <p>Graph neural network, graph neural network, graph neural network.</p>
    """
    out = extract_categories([VENUE], TAX, site(page))["espd"]
    assert out["method"] == "keywords"
    assert [p["node"] for p in out["proposals"]] == ["graph-learning"]
    assert out["unmatched_topics"] == ["Journal of Examples", "Letters on Things"]


def test_a_bullet_naming_two_nodes_splits_its_vote():
    """Guard: no node wins a bullet by taxonomy order alone."""
    got, _ = propose_from_topics([("Robotics and databases", ""), ("Databases", "")], TAX)
    assert [(p["node"], p["items"]) for p in got] == [("databases", 1.5)]


def test_a_top_level_area_is_not_proposed_from_scattered_children():
    """Robotics plus vision is not evidence the venue is about AI in general."""
    items = [("Robotics", ""), ("Computer vision", ""), ("Databases", ""), ("Databases", ""), ("Databases", "")]
    got, _ = propose_from_topics(items, TAX)
    assert [(p["node"], p["items"]) for p in got] == [("databases", 3)]


def test_a_parent_with_its_own_votes_is_kept_beside_its_child():
    """An architecture venue with a memory track is still an architecture venue."""
    items = [("Machine learning", ""), ("Machine learning", ""), ("Deep learning", ""), ("Deep learning", ""), ("Databases", "")]
    got, _ = propose_from_topics(items, TAX)
    assert [(p["node"], p["items"]) for p in got] == [("machine-learning", 4), ("deep-learning", 2)]


def test_a_topic_node_needs_a_fifth_of_the_strongest_nodes_support():
    items = [("Databases", "")] * 11 + [("Deep learning", "")] * 2
    got, _ = propose_from_topics(items, TAX)
    assert [(p["node"], p["items"]) for p in got] == [("databases", 11)]


def test_a_parent_is_kept_when_its_shown_child_explains_little_of_its_support():
    """A parent's support spread over children too weak to show is still evidence.

    ACML's call has 5.68 votes under machine learning, only 2 of them from
    deep learning, the one child strong enough to show. Judging the parent by
    its own votes alone (1.75) hid machine learning from a machine learning
    venue.
    """
    items = [("Deep learning", ""), ("Deep learning", ""), ("Reinforcement learning", ""), ("Graph neural network", ""), ("Machine learning", "")]
    got, _ = propose_from_topics(items, TAX)
    assert [(p["node"], p["items"]) for p in got] == [("machine-learning", 5), ("deep-learning", 2)]


def test_a_parent_whose_shown_children_explain_its_support_is_still_implied():
    """The guard against the rule above going too far: two strong children, nothing else."""
    items = [("Deep learning", "")] * 3 + [("Reinforcement learning", "")] * 3
    got, _ = propose_from_topics(items, TAX)
    assert [(p["node"], p["items"]) for p in got] == [("deep-learning", 3), ("reinforcement-learning", 3)]
