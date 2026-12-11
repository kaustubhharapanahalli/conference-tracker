"""Functional test: the committed taxonomy file loads and is well formed (card #5)."""

from pathlib import Path

import pytest

from conftrack.taxonomy import load_taxonomy

TAXONOMY = Path(__file__).resolve().parents[2] / "data" / "taxonomy.yaml"

pytestmark = pytest.mark.functional


def test_committed_taxonomy_loads():
    t = load_taxonomy(TAXONOMY)
    assert len(t) > 0


def test_card_5_top_level_areas_are_present():
    roots = set(load_taxonomy(TAXONOMY).roots())
    for area in ("systems", "ai", "theory", "software-pl", "security", "data", "hci", "interdisciplinary", "engineering-non-cs"):
        assert area in roots


def test_loading_twice_gives_the_same_tree():
    a, b = load_taxonomy(TAXONOMY), load_taxonomy(TAXONOMY)
    assert a.nodes() == b.nodes()


# Words found on almost every conference page regardless of topic: privacy
# policies, double-blind "anonymity" rules, "engineering" in society names.
# On the 2026-12-10 run they put "privacy" on 80 of 353 venues.
BOILERPLATE = [
    "privacy", "anonymity", "engineering", "optimization", "attack", "collaboration",
    "scheduling", "indexing", "interdisciplinary", "simulation", "ranking", "recommendation",
]


@pytest.mark.parametrize("word", BOILERPLATE)
def test_boilerplate_words_are_not_keywords(word):
    """Guard: a keyword every page contains would tag every venue."""
    keywords = {k for n in load_taxonomy(TAXONOMY).nodes() for k in n.keywords}
    assert word not in keywords


# Card #22: nodes for call-for-papers headings that matched nothing on the
# 2026-12-10 run, approved on 2026-12-11. Each with its parent, and a bullet
# of the kind that went unmatched.
APPROVED_NODES = [
    ("document-analysis", "computer-vision", "Document image analysis and handwriting recognition"),
    ("biometrics", "computer-vision", "Biometrics: face, iris and fingerprint recognition"),
    ("coding-compression", "theory", "Information theory, coding and data compression"),
    ("3d-vision", "computer-vision", "3D reconstruction, point clouds and multi-view geometry"),
    ("benchmarks-evaluation", "machine-learning", "New datasets, benchmarks and evaluation methodology"),
    ("software-variability", "software-engineering", "Software product lines and variability modeling"),
    ("trustworthy-ml", "machine-learning", "Fairness, interpretability and explainability"),
]


@pytest.mark.parametrize(("node", "parent", "bullet"), APPROVED_NODES)
def test_approved_node_is_in_the_tree_and_matches_its_heading(node, parent, bullet):
    from conftrack.categories import score_text

    t = load_taxonomy(TAXONOMY)
    assert t.get(node).parent == parent
    hits = score_text(bullet, t, topics=True)
    assert max(hits, key=lambda n: sum(hits[n].values())) == node, hits
