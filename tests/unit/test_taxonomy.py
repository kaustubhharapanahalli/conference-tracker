"""Unit tests for the category taxonomy (card #5).

The taxonomy is a tree of any depth. A venue may carry several nodes, and each
node implies its ancestors, so a venue tagged "graph-learning" also appears
under "machine-learning" and "ai".
"""

import pytest

from conftrack.taxonomy import Taxonomy, TaxonomyError, load_taxonomy, parse_taxonomy

NODES = [
    {"id": "ai", "name": "Artificial Intelligence"},
    {"id": "machine-learning", "name": "Machine Learning", "parent": "ai"},
    {"id": "graph-learning", "name": "Graph Learning", "parent": "machine-learning"},
    {"id": "computer-vision", "name": "Computer Vision", "parent": "ai"},
    {"id": "systems", "name": "Systems"},
]


def tax() -> Taxonomy:
    return parse_taxonomy(NODES)


def test_ancestors_run_from_parent_to_root():
    assert tax().ancestors("graph-learning") == ["machine-learning", "ai"]
    assert tax().ancestors("ai") == []


def test_expand_adds_ancestors_once_in_taxonomy_order():
    assert tax().expand(["graph-learning", "computer-vision"]) == [
        "ai",
        "machine-learning",
        "graph-learning",
        "computer-vision",
    ]


def test_expand_is_deterministic_regardless_of_input_order():
    a = tax().expand(["computer-vision", "graph-learning", "systems"])
    b = tax().expand(["systems", "graph-learning", "computer-vision", "graph-learning"])
    assert a == b


def test_roots_and_children():
    t = tax()
    assert t.roots() == ["ai", "systems"]
    assert t.children("ai") == ["machine-learning", "computer-vision"]


def test_path_names_a_node_by_its_chain():
    assert tax().path("graph-learning") == "Artificial Intelligence › Machine Learning › Graph Learning"


# --- guards: each refuses rather than building a quietly wrong tree ---


def test_duplicate_id_is_rejected():
    with pytest.raises(TaxonomyError, match="duplicate"):
        parse_taxonomy(NODES + [{"id": "ai", "name": "Again"}])


def test_unknown_parent_is_rejected():
    with pytest.raises(TaxonomyError, match="unknown parent"):
        parse_taxonomy([{"id": "x", "name": "X", "parent": "nope"}])


def test_cycle_is_rejected():
    with pytest.raises(TaxonomyError, match="cycle"):
        parse_taxonomy(
            [
                {"id": "a", "name": "A", "parent": "b"},
                {"id": "b", "name": "B", "parent": "a"},
            ]
        )


@pytest.mark.parametrize("bad", ["Has Space", "UPPER", "trailing-", "", "a--b"])
def test_bad_slug_is_rejected(bad):
    with pytest.raises(TaxonomyError, match="id"):
        parse_taxonomy([{"id": bad, "name": "X"}])


def test_missing_name_is_rejected():
    with pytest.raises(TaxonomyError, match="name"):
        parse_taxonomy([{"id": "x", "name": " "}])


def test_unknown_key_is_rejected():
    with pytest.raises(TaxonomyError, match="unknown key"):
        parse_taxonomy([{"id": "x", "name": "X", "parnet": "ai"}])


def test_unknown_node_lookup_raises():
    with pytest.raises(TaxonomyError, match="unknown node"):
        tax().expand(["nope"])


def test_load_reads_yaml_file(tmp_path):
    p = tmp_path / "t.yaml"
    p.write_text("nodes:\n  - id: ai\n    name: AI\n  - id: ml\n    name: ML\n    parent: ai\n", encoding="utf-8")
    assert load_taxonomy(p).ancestors("ml") == ["ai"]


def test_load_rejects_file_without_nodes_list(tmp_path):
    p = tmp_path / "t.yaml"
    p.write_text("- id: ai\n", encoding="utf-8")
    with pytest.raises(TaxonomyError, match="nodes"):
        load_taxonomy(p)


# --- keywords used to match call-for-papers text ---


def test_keywords_are_loaded_lower_cased():
    t = parse_taxonomy([{"id": "ai", "name": "AI", "keywords": ["Artificial Intelligence"]}])
    assert t.get("ai").keywords == ("artificial intelligence",)


def test_a_keyword_on_two_nodes_is_rejected():
    """Guard: one phrase must point to one node, or matching is ambiguous."""
    with pytest.raises(TaxonomyError, match="graph neural network"):
        parse_taxonomy(
            [
                {"id": "ai", "name": "AI", "keywords": ["graph neural network"]},
                {"id": "data", "name": "Data", "keywords": ["graph neural network"]},
            ]
        )


@pytest.mark.parametrize("bad", ["", "  ", 3])
def test_blank_or_non_text_keyword_is_rejected(bad):
    with pytest.raises(TaxonomyError, match="keyword"):
        parse_taxonomy([{"id": "ai", "name": "AI", "keywords": [bad]}])


# --- topic words: short words trusted only inside a topics bullet ---


def test_topic_words_are_loaded_lower_cased():
    t = parse_taxonomy([{"id": "privacy", "name": "P", "topic_words": ["Privacy"]}])
    assert t.get("privacy").topic_words == ("privacy",)


def test_a_word_used_as_keyword_and_topic_word_on_two_nodes_is_rejected():
    """Guard: a phrase must mean one node, whichever list it is in."""
    with pytest.raises(TaxonomyError, match="privacy"):
        parse_taxonomy(
            [
                {"id": "privacy", "name": "P", "topic_words": ["privacy"]},
                {"id": "security", "name": "S", "keywords": ["privacy"]},
            ]
        )
