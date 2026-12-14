"""Functional test: the page script and the page agree (the redesign, cards #12–#17, and the port of the approved prototype).

`site/app.js` is not unit-tested: its logic lives in modules that are. What
can break silently in it is the join to the page: an element id the script
looks up but the HTML lacks makes `$(id)` null, and the page then stops at the
first use with nothing on screen. This test reads both files and checks the join.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.functional


def ids_used(js: str) -> set[str]:
    return set(re.findall(r'\$\("([a-z0-9-]+)"\)', js))


def ids_defined(html: str) -> set[str]:
    return set(re.findall(r'\bid="([a-z0-9-]+)"', html))


def test_every_element_the_script_looks_up_is_on_the_page():
    js = (ROOT / "site/app.js").read_text()
    html = (ROOT / "site/index.html").read_text()
    missing = ids_used(js) - ids_defined(html)
    assert not missing, f"app.js looks up ids index.html lacks: {sorted(missing)}"


def test_every_nav_link_is_a_view_and_every_old_address_still_leads_somewhere():
    html = (ROOT / "site/index.html").read_text()
    js = (ROOT / "site/app.js").read_text()
    links = dict(re.findall(r'id="nav-([a-z]+)" href="#([a-z]+)"', html))
    assert links and all(k == v for k, v in links.items())
    views = set(re.findall(r'"([a-z]+)"', re.search(r"const VIEWS = \[([^\]]+)\]", js).group(1)))
    assert set(links) == views
    # Every view an old address names (watchlist.js parses them) maps to a view
    # that still exists, or to a venue page.
    legacy = dict(re.findall(r'(\w+): "([a-z]+)"', re.search(r"const LEGACY = \{([^}]+)\}", js).group(1)))
    old = re.search(r"const VIEWS = \[([^\]]+)\]", (ROOT / "site/watchlist.js").read_text()).group(1)
    assert set(re.findall(r'"([a-z]+)"', old)) <= set(legacy)
    assert set(legacy.values()) <= views | {"venue"}


def test_the_check_finds_a_missing_id():
    assert ids_used('$("a"); $("b")') - ids_defined('<p id="a">') == {"b"}
