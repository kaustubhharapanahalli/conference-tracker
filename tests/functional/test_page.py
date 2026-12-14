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


PORTFOLIO = "https://kaustubhharapanahalli.me/"


def test_the_header_and_footer_lead_back_to_the_portfolio():
    """The tracker is part of the owner's portfolio: its mark in the header and a
    line in the footer both go back there, and the mark's image ships with the site."""
    html = (ROOT / "site/index.html").read_text()
    header = re.search(r"<header.*?</header>", html, re.S).group(0)
    footer = re.search(r"<footer.*?</footer>", html, re.S).group(0)
    home = re.search(r'<a class="home" href="([^"]+)" data-same-tab[^>]*aria-label="([^"]+)"', header)
    assert home, "no portfolio link in the header"
    assert home.group(1) == PORTFOLIO and "portfolio" in home.group(2).lower()
    assert header.index('class="home"') < header.index('class="brand"'), "portfolio mark comes first"
    assert f'href="{PORTFOLIO}"' in footer
    assert (ROOT / "site/hk.svg").is_file()
    assert "hk.svg" in (ROOT / "site/style.css").read_text()


def test_links_that_leave_the_site_open_in_a_new_tab_except_the_way_home():
    """Every external link is marked by one rule (site/links.js) once the page
    has loaded; the two links back to the portfolio opt out with data-same-tab."""
    js = (ROOT / "site/app.js").read_text()
    html = (ROOT / "site/index.html").read_text()
    assert 'from "./links.js"' in js and "watchExternalLinks(document);" in js
    assert html.count(f'href="{PORTFOLIO}" data-same-tab') == 2
