"""The category taxonomy: a tree of research areas of any depth.

A venue can carry several categories, and each category names one node. A node
implies all of its ancestors, so a venue tagged ``graph-learning`` is also listed
under ``machine-learning`` and ``ai`` without storing them. Storing only the most
specific node keeps the venue files short and means a node can be moved in the
tree without touching every venue below it.

The tree lives in ``data/taxonomy.yaml`` as a flat list of nodes, each naming its
parent. File order is meaningful: it is the order the site shows areas in, and
the order :meth:`Taxonomy.expand` returns, so output does not depend on the
order categories were added to a venue.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import yaml

_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_KEYS = {"id", "name", "parent", "description", "keywords", "topic_words"}


class TaxonomyError(ValueError):
    """Raised when the taxonomy is malformed or a node is unknown."""


@dataclass(frozen=True)
class Node:
    """One taxonomy node."""

    id: str
    name: str
    parent: str | None = None
    description: str | None = None
    keywords: tuple[str, ...] = ()
    """Lower-case phrases that signal this node anywhere in call-for-papers text."""
    topic_words: tuple[str, ...] = ()
    """Short words ("privacy", "nlp") that signal this node only inside a
    topics-list bullet; on a whole page they are too often boilerplate."""


class Taxonomy:
    """A validated taxonomy tree.

    Build one with :func:`parse_taxonomy` or :func:`load_taxonomy`; the
    constructor assumes its input is already checked.
    """

    def __init__(self, nodes: list[Node]):
        self._nodes = {n.id: n for n in nodes}
        self._order = {n.id: i for i, n in enumerate(nodes)}

    def __contains__(self, node_id: str) -> bool:
        return node_id in self._nodes

    def __len__(self) -> int:
        return len(self._nodes)

    def nodes(self) -> list[Node]:
        """Return every node in file order."""
        return sorted(self._nodes.values(), key=lambda n: self._order[n.id])

    def get(self, node_id: str) -> Node:
        """Return one node.

        Raises:
            TaxonomyError: If ``node_id`` is not in the taxonomy.
        """
        try:
            return self._nodes[node_id]
        except KeyError:
            raise TaxonomyError(f"unknown node {node_id!r}") from None

    def ancestors(self, node_id: str) -> list[str]:
        """Return the ancestors of a node, nearest first.

        Examples:
            >>> t = parse_taxonomy([{"id": "ai", "name": "AI"}, {"id": "ml", "name": "ML", "parent": "ai"}])
            >>> t.ancestors("ml")
            ['ai']
        """
        out = []
        parent = self.get(node_id).parent
        while parent is not None:
            out.append(parent)
            parent = self._nodes[parent].parent
        return out

    def expand(self, node_ids: Iterable[str]) -> list[str]:
        """Return the given nodes plus all their ancestors, once each, in file order.

        Raises:
            TaxonomyError: If any id is not in the taxonomy.
        """
        seen: set[str] = set()
        for nid in node_ids:
            seen.add(self.get(nid).id)
            seen.update(self.ancestors(nid))
        return sorted(seen, key=self._order.__getitem__)

    def roots(self) -> list[str]:
        """Return the top-level nodes in file order."""
        return [n.id for n in self.nodes() if n.parent is None]

    def children(self, node_id: str) -> list[str]:
        """Return the direct children of a node in file order."""
        self.get(node_id)
        return [n.id for n in self.nodes() if n.parent == node_id]

    def path(self, node_id: str) -> str:
        """Return the node's chain of names from the root, for display."""
        chain = [node_id, *self.ancestors(node_id)][::-1]
        return " › ".join(self._nodes[n].name for n in chain)


def parse_taxonomy(raw: list[dict[str, Any]]) -> Taxonomy:
    """Check a list of node mappings and build the tree.

    Args:
        raw: Node mappings with ``id``, ``name`` and optional ``parent``,
            ``description``, ``keywords`` and ``topic_words``.

    Returns:
        The validated taxonomy.

    Raises:
        TaxonomyError: On an unknown key, a malformed id, an empty name, a
            duplicate id, a parent that does not exist, a cycle, or a blank
            keyword or one that appears on two nodes.

    Examples:
        >>> parse_taxonomy([{"id": "ai", "name": "AI"}]).roots()
        ['ai']
    """
    nodes: list[Node] = []
    ids: set[str] = set()
    owner: dict[str, str] = {}
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise TaxonomyError(f"node {i}: not a mapping")
        extra = set(item) - _KEYS
        if extra:
            raise TaxonomyError(f"node {i}: unknown key(s) {sorted(extra)}")
        nid = item.get("id")
        if not isinstance(nid, str) or not _SLUG.match(nid):
            raise TaxonomyError(f"node {i}: id {nid!r} is not a lower-case hyphenated slug")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise TaxonomyError(f"node {nid!r}: missing name")
        if nid in ids:
            raise TaxonomyError(f"duplicate node id {nid!r}")
        ids.add(nid)
        lists: dict[str, list[str]] = {"keywords": [], "topic_words": []}
        for field, out in lists.items():
            for kw in item.get(field) or []:
                if not isinstance(kw, str) or not kw.strip():
                    raise TaxonomyError(f"node {nid!r}: keyword {kw!r} is blank or not text")
                kw = " ".join(kw.lower().split())
                if kw in owner:
                    raise TaxonomyError(f"keyword {kw!r} is on both {owner[kw]!r} and {nid!r}")
                owner[kw] = nid
                out.append(kw)
        nodes.append(
            Node(
                nid,
                name.strip(),
                item.get("parent"),
                item.get("description"),
                tuple(lists["keywords"]),
                tuple(lists["topic_words"]),
            )
        )

    by_id = {n.id: n for n in nodes}
    for n in nodes:
        if n.parent is not None and n.parent not in by_id:
            raise TaxonomyError(f"node {n.id!r}: unknown parent {n.parent!r}")
    for n in nodes:
        seen = {n.id}
        p = n.parent
        while p is not None:
            if p in seen:
                raise TaxonomyError(f"node {n.id!r}: parent chain forms a cycle")
            seen.add(p)
            p = by_id[p].parent
    return Taxonomy(nodes)


def load_taxonomy(path: Path) -> Taxonomy:
    """Read and check the taxonomy file.

    Raises:
        TaxonomyError: If the file has no top-level ``nodes`` list, or any check
            in :func:`parse_taxonomy` fails.
    """
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise TaxonomyError(f"{path}: expected a mapping with a 'nodes' list")
    return parse_taxonomy(data["nodes"])
