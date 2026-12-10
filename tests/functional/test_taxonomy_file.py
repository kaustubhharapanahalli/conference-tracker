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
