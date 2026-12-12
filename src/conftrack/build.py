"""Turn the validated venue collection into the JSON the static site loads.

The site publishes ranks derived from CORE's exports, never the exports
themselves (see ``docs/adr/0001-data-sources-and-licensing.md``). So the build
is also a filter: it drops fields whose meaning is unverified or that point at
our private copy of the source files, and it attaches the CORE pages that CORE
asks reported ranks to link to.
"""

from __future__ import annotations

import copy
from typing import Any

from conftrack.catalog import has_link
from conftrack.taxonomy import Taxonomy

# Links as CORE itself gives them on its portal and website (read 2026-11-19).
# CORE's reporting guidelines ask that a reported rank be preceded by a link to
# the rank descriptions; its DORA discussion document adds a link to the portal.
ATTRIBUTION: dict[str, Any] = {
    "core": {
        "name": "ICORE (formerly CORE) Conference Rankings",
        "portal": "http://portal.core.edu.au/conf-ranks",
        "about": "https://www.core.edu.au/conference-portal",
        "rank_descriptions": "https://drive.google.com/file/d/1DQixeK53tlq_jh6IspIHroiwu1pmM6-y",
        "reporting_guidelines": "https://drive.google.com/file/d/1P0dvw7DIo14z9om2OvSI1U_uFScx8eiQ",
        "usage": "https://drive.google.com/file/d/1Wsn_rKeQeAxBJj-Y9IWPNwDNv1J0cuK1",
        "for_codes": "https://drive.google.com/file/d/1bxFw3pTd-G5bMqcHr9XPoVtuZJa68zua",
    },
    # Every source the published data draws on, with the license each one's own
    # pages state (read 2026-11-19; see 'Context' in
    # docs/adr/0001-data-sources-and-licensing.md). The site's About page lists them.
    "sources": [
        {
            "id": "core",
            "name": "ICORE (formerly CORE) Conference Rankings",
            "url": "http://portal.core.edu.au/conf-ranks",
            "license": "No license stated; offered as unrestricted downloads",
            "used_for": "Conference ranks and Fields of Research codes",
        },
        {
            "id": "ccf-deadlines",
            "name": "ccf-deadlines",
            "url": "https://github.com/ccfddl/ccf-deadlines",
            "license": "MIT",
            "used_for": "Deadlines, past editions, places, edition links and acceptance counts",
        },
        {
            "id": "wikicfp",
            "name": "WikiCFP",
            "url": "http://www.wikicfp.com/cfp/",
            "license": "CC BY-SA 3.0",
            "used_for": "Deadlines not yet in ccf-deadlines or on a venue's own page",
        },
        {
            "id": "wikidata",
            "name": "Wikidata",
            "url": "https://www.wikidata.org/",
            "license": "CC0",
            "used_for": "Venue websites",
        },
    ],
    # WikiCFP's ShareAlike terms carry over to deadline data derived from it,
    # so the deadline data is offered under the same license (ADR 0001,
    # decision 6). CORE's ranks carry no license and are not ours to
    # relicense; they stay CORE's, credited as CORE asks.
    "data_license": {
        "name": "CC BY-SA 3.0",
        "url": "https://creativecommons.org/licenses/by-sa/3.0/",
        "applies_to": "Deadline data; not CORE's ranks",
    },
    # Deadlines with basis: wikicfp were read from WikiCFP, whose content is
    # CC BY-SA 3.0 (card #18; see docs/data-sources/wikicfp.md).
    "wikicfp": {
        "name": "WikiCFP",
        "url": "http://www.wikicfp.com",
        "license": "CC BY-SA 3.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/3.0/",
        "terms": "http://www.wikicfp.com/cfp/terms.jsp",
    },
}

# From https://www.core.edu.au/conference-portal/About-the-db, which says the
# ERA 2010 list "should NOT be used in any form".
ERA2010_ADVISORY = "CORE advises that the ERA 2010 list should not be used."

# Not published (the schema also rejects the flag; this is a second guard):
# the Yes/No column's meaning is unverified, and ``source``
# names a local file path rather than a page a reader can open.
_UNPUBLISHED_CORE_KEYS = ("flag_yes_no",)
_UNPUBLISHED_RANK_KEYS = ("source",)


def publish_venue(venue: dict[str, Any]) -> dict[str, Any]:
    """Return the public form of one venue record, leaving the input untouched.

    Args:
        venue: A validated venue record.

    Returns:
        A copy without unverified or local-only fields, with CORE's advisory
        attached to any ERA 2010 rank.

    Examples:
        >>> publish_venue({"id": "x", "core": {"id": 1, "flag_yes_no": "No"}})["core"]
        {'id': 1}
    """
    out = copy.deepcopy(venue)
    if "core" in out:
        for key in _UNPUBLISHED_CORE_KEYS:
            out["core"].pop(key, None)
    for rank in out.get("ranks", []):
        for key in _UNPUBLISHED_RANK_KEYS:
            rank.pop(key, None)
        if rank.get("system") == "core" and rank.get("edition") == "ERA2010":
            rank["advisory"] = ERA2010_ADVISORY
    return out


def build_site_data(
    venues: list[dict[str, Any]],
    generated: str,
    linked_only: bool = False,
    taxonomy: Taxonomy | None = None,
) -> dict[str, Any]:
    """Assemble the site's data file.

    Venues are sorted by id so the output does not depend on file-system order.

    Args:
        venues: Validated venue records.
        generated: Build date (ISO 8601), shown on the site.
        linked_only: Keep only venues with a website link. The rest are
            listed in the catalog instead (see :mod:`conftrack.catalog`).
        taxonomy: Category tree. Its ids, names and parents are published, in
            file order, so the page can name areas and expand an area to its
            sub-areas. Keywords are not published: they only drive extraction.

    Returns:
        ``{"generated", "count", "attribution", "taxonomy", "venues"}``.

    Examples:
        >>> build_site_data([{"id": "b"}, {"id": "a"}], "2026-11-19")["count"]
        2
    """
    if linked_only:
        venues = [v for v in venues if has_link(v)]
    ordered = sorted((publish_venue(v) for v in venues), key=lambda v: v["id"])
    return {
        "generated": generated,
        "count": len(ordered),
        "attribution": copy.deepcopy(ATTRIBUTION),
        "taxonomy": [{"id": n.id, "name": n.name, "parent": n.parent} for n in taxonomy.nodes()] if taxonomy else [],
        "venues": ordered,
    }
