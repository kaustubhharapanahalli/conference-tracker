"""Functional test: the page script and the page agree (the redesign, cards #12–#17).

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


def test_every_view_tab_has_a_panel_and_parses_from_the_address():
    html = (ROOT / "site/index.html").read_text()
    js = (ROOT / "site/app.js").read_text()
    tabs = re.findall(r'name="view" value="([a-z]+)"', html)
    panels = dict(re.findall(r'(\w+): "([a-z-]+)"', re.search(r"const PANELS = \{([^}]+)\}", js).group(1)))
    assert set(tabs) | {"venue"} == set(panels)
    assert all(f'id="{p}"' in html for p in panels.values())
    views = re.search(r"const VIEWS = \[([^\]]+)\]", (ROOT / "site/watchlist.js").read_text()).group(1)
    assert set(tabs) == set(re.findall(r'"([a-z]+)"', views))


def test_the_check_finds_a_missing_id():
    assert ids_used('$("a"); $("b")') - ids_defined('<p id="a">') == {"b"}
