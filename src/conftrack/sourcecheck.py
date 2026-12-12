"""Check a pull request's venue changes against the base branch (card #19).

The JSON Schema says what a valid venue looks like. It cannot see a change, so
three rules about changes live here:

``missing-source``
    Every added or changed item has a ``source_url`` and a ``verified`` date,
    its own or inherited from the item that contains it (a deadline from its
    edition).
``stale-verified``
    An item whose content changed has a ``verified`` date later than the one
    it had on the base branch: changing a date means checking it again. A new
    item that inherits its parent's ``verified`` needs the parent re-verified
    too. A ``verified`` date never moves backwards.
``core-owned``
    The fields the CORE importer owns (``name``, ``acronym``, ``for_codes``,
    ``core`` and the ``system: core`` ranks) of a venue that came from CORE are
    never edited by hand, CORE data is never added by hand, and a CORE venue's
    file is never deleted.

An *item* is found generically, without knowing keys by name: every mapping
that is a top-level value of the venue (``homepage``, ``journal``) or an
element of a list of mappings at any depth (``editions``, ``deadlines``,
``tracks``, ``categories``, ``special_issues``). Two exceptions: the
CORE-owned keys, which the third rule covers, and ``ranks``, which carry their
provenance in ``source`` as the schema requires. Items in a list are matched
between base and head by their identifying fields (``year``, ``node``,
``kind``, ``title`` and the like), not by position.

Removing an item is not flagged: a reviewer sees removals in the diff.

Dates are compared as ISO ``YYYY-MM-DD`` strings, so an item edited twice on
the day it was last verified fails the freshness rule; see CONTRIBUTING.md.
"""

from __future__ import annotations

import io
import subprocess
import tarfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from conftrack.core_import import CORE_OWNED

SOURCE_KEYS = ("source_url", "verified")
NOT_ITEMS = ("ranks",)
IDENTITY = ("year", "node", "system", "edition", "kind", "name", "label", "title")


class SourceCheckError(ValueError):
    """Raised when the base or head tree cannot be read."""


@dataclass(frozen=True, order=True)
class Problem:
    """One rule broken by one item of one venue file.

    Attributes:
        file: Venue file name, e.g. ``icml.yaml``.
        path: Where in the file, e.g. ``editions[year=2027]/deadlines[kind=paper]``.
        rule: ``missing-source``, ``stale-verified`` or ``core-owned``.
        message: What is wrong and how to fix it.

    Examples:
        >>> str(Problem("icml.yaml", "homepage", "missing-source", "has no verified date"))
        'icml.yaml: homepage: [missing-source] has no verified date'
    """

    file: str
    path: str
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.file}: {self.path}: [{self.rule}] {self.message}"


@dataclass(frozen=True)
class _Item:
    content: Any  # the item without its provenance and without its child items
    source_url: str | None  # effective: own, or inherited from the parent
    verified: str | None
    inherited: bool
    parent: str | None


def _date(v: Any) -> str | None:
    return None if v is None else str(v)


def _identity(item: Mapping[str, Any]) -> str:
    parts = [f"{k}={item[k]}" for k in IDENTITY if k in item and not isinstance(item[k], (dict, list))]
    return ",".join(parts)


def _is_item_list(v: Any) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, dict) for x in v)


def _items(venue: Mapping[str, Any]) -> dict[str, _Item]:
    out: dict[str, _Item] = {}

    def visit(path: str, item: Mapping[str, Any], parent: str | None, inherit: tuple[str | None, str | None]) -> None:
        own = any(k in item for k in SOURCE_KEYS)
        src, ver = (item.get("source_url"), _date(item.get("verified"))) if own else inherit
        content = {k: v for k, v in item.items() if k not in SOURCE_KEYS and not _is_item_list(v)}
        if own:
            content["source_url"] = src  # a new source must be verified again
        out[path] = _Item(content, src, ver, not own, parent)
        children(path, item, (src, ver))

    def children(path: str, node: Mapping[str, Any], inherit: tuple[str | None, str | None]) -> None:
        for key in sorted(node):
            value = node[key]
            if _is_item_list(value):
                seen: Counter[str] = Counter()
                for child in value:
                    ident = _identity(child)
                    seen[ident] += 1
                    seg = f"{key}[{ident}]" + (f"#{seen[ident]}" if seen[ident] > 1 else "")
                    visit(f"{path}/{seg}" if path else seg, child, path or None, inherit)

    for key in sorted(venue):
        if key in CORE_OWNED or key in NOT_ITEMS:
            continue
        value = venue[key]
        if isinstance(value, dict):
            visit(key, value, None, (None, None))
        elif _is_item_list(value):
            children("", {key: value}, (None, None))
    return out


def _core_ranks(venue: Mapping[str, Any]) -> list[Any]:
    return [r for r in venue.get("ranks") or [] if isinstance(r, dict) and r.get("system") == "core"]


def _check_core(name: str, base: Mapping[str, Any] | None, head: Mapping[str, Any] | None) -> list[Problem]:
    from_core = base is not None and "core" in base
    if head is None:
        if from_core:
            return [Problem(name, "<file>", "core-owned", "a venue from CORE is deleted; import-core reports venues that leave CORE and never deletes them")]
        return []
    problems = []
    if from_core:
        for key in CORE_OWNED:
            if base.get(key) != head.get(key):
                problems.append(Problem(name, key, "core-owned", f"{key} is owned by the CORE importer; edit it in CORE, not by hand"))
        if _core_ranks(base) != _core_ranks(head):
            problems.append(Problem(name, "ranks[system=core]", "core-owned", "CORE ranks are owned by the CORE importer; edit them in CORE, not by hand"))
    else:
        if "core" in head:
            problems.append(Problem(name, "core", "core-owned", "only import-core adds a CORE record; remove it"))
        if _core_ranks(head):
            problems.append(Problem(name, "ranks[system=core]", "core-owned", "only import-core adds CORE ranks; remove them"))
    return problems


def _check_items(name: str, base: Mapping[str, Any] | None, head: Mapping[str, Any]) -> list[Problem]:
    before = _items(base) if base is not None else {}
    problems = []
    for path, item in _items(head).items():
        old = before.get(path)
        changed = old is None or old.content != item.content
        if changed and (not item.source_url or not item.verified):
            where = " and its parent has none to inherit" if item.inherited else ""
            problems.append(Problem(name, path, "missing-source", f"added or changed without both source_url and verified{where}"))
            continue
        if old is not None:
            if old.verified and item.verified and item.verified < old.verified:
                problems.append(Problem(name, path, "stale-verified", f"verified moved back from {old.verified} to {item.verified}"))
            elif changed and old.verified and item.verified == old.verified:
                whose = "its parent's verified" if item.inherited else "verified"
                problems.append(Problem(name, path, "stale-verified", f"changed, but {whose} is still {old.verified}; set it to the date you checked source_url"))
        elif item.inherited and item.parent in before:
            parent_old = before[item.parent].verified
            if parent_old and item.verified and item.verified <= parent_old:
                problems.append(Problem(name, path, "stale-verified", f"added under {item.parent}, whose verified is still {parent_old}; re-verify it or give this item its own source_url and verified"))
    return problems


def check_sources(base: Mapping[str, Mapping[str, Any]], head: Mapping[str, Mapping[str, Any]]) -> list[Problem]:
    """Compare two venue trees and list every rule a change breaks.

    Args:
        base: Venue records on the base branch, keyed by file name.
        head: Venue records in the pull request, keyed by file name.

    Returns:
        The problems, sorted by file, path, rule and message. Empty when every
        change is sourced, re-verified and leaves CORE data alone.

    Examples:
        >>> old = {"x.yaml": {"id": "x", "homepage": {"url": "https://x.org",
        ...        "source_url": "https://x.org", "verified": "2026-12-01"}}}
        >>> new = {"x.yaml": {"id": "x", "homepage": {"url": "https://x.org/new",
        ...        "source_url": "https://x.org", "verified": "2026-12-01"}}}
        >>> [p.rule for p in check_sources(old, new)]
        ['stale-verified']
        >>> check_sources(old, old)
        []
    """
    problems: list[Problem] = []
    for name in sorted(set(base) | set(head)):
        b, h = base.get(name), head.get(name)
        if b == h:
            continue
        problems += _check_core(name, b, h)
        if h is not None:
            problems += _check_items(name, b, h)
    return sorted(problems)


def _parse(name: str, text: str) -> dict[str, Any]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise SourceCheckError(f"{name}: not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise SourceCheckError(f"{name}: not a YAML mapping")
    return data


def load_tree(venues_dir: Path) -> dict[str, dict[str, Any]]:
    """Read every ``*.yaml`` file in a directory, keyed by file name.

    Args:
        venues_dir: A directory of venue files.

    Returns:
        Each file's record. Unlike ``store.load_venues``, an ``id`` that does
        not match its file name is left for ``validate`` to report.

    Raises:
        SourceCheckError: If the directory is missing or a file is not a YAML mapping.

    Examples:
        >>> import tempfile
        >>> d = Path(tempfile.mkdtemp())
        >>> _ = (d / "x.yaml").write_text("id: x\\n")
        >>> load_tree(d)
        {'x.yaml': {'id': 'x'}}
    """
    if not venues_dir.is_dir():
        raise SourceCheckError(f"{venues_dir}: not a directory")
    return {p.name: _parse(p.name, p.read_text(encoding="utf-8")) for p in sorted(venues_dir.glob("*.yaml"))}


def load_ref(ref: str, venues_dir: Path) -> dict[str, dict[str, Any]]:
    """Read the venue files that ``venues_dir`` held at a git revision.

    Args:
        ref: Any git revision, e.g. ``HEAD^1`` or ``origin/main``.
        venues_dir: The venue directory inside a git work tree.

    Returns:
        Each file's record at ``ref``, keyed by file name; empty if the
        directory did not exist at ``ref``.

    Raises:
        SourceCheckError: If ``venues_dir`` is not in a git work tree or
            ``ref`` is not a revision.

    Examples:
        >>> load_ref("no-such-revision", Path("."))  # doctest: +IGNORE_EXCEPTION_DETAIL
        Traceback (most recent call last):
        conftrack.sourcecheck.SourceCheckError: unknown revision
    """

    def git(*args: str) -> bytes:
        r = subprocess.run(["git", "-C", str(venues_dir), *args], capture_output=True)
        if r.returncode:
            raise SourceCheckError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
        return r.stdout

    try:
        git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    except SourceCheckError:
        raise SourceCheckError(f"{ref}: unknown revision; fetch it first (git fetch origin)") from None
    prefix = git("rev-parse", "--show-prefix").decode().strip().rstrip("/")
    if prefix:
        try:
            git("cat-file", "-e", f"{ref}:{prefix}")
        except SourceCheckError:
            return {}  # the directory did not exist yet
    # Run inside venues_dir, git archive packs only that directory, with paths relative to it.
    archive = git("archive", "--format=tar", ref)
    tree: dict[str, dict[str, Any]] = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in sorted(tar.getmembers(), key=lambda m: m.name):
            path = Path(member.name)
            if member.isfile() and len(path.parts) == 1 and path.suffix == ".yaml":
                tree[path.name] = _parse(path.name, tar.extractfile(member).read().decode("utf-8"))
    return tree
