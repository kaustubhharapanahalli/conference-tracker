"""One unattended deadline refresh, for the weekly pull request (card #18).

:func:`scrape` chains the steps a person otherwise runs by hand, in this order:

1. seed from a ccf-deadlines checkout (:func:`conftrack.deadlines.seed_deadlines`);
2. look for each unchecked date on the venue's own pages and cite the page
   where it is found (:func:`conftrack.deadlines.check_deadlines`, then
   :func:`conftrack.deadlines.apply_checks`);
3. fill what is still missing or estimated from WikiCFP
   (:func:`conftrack.wikicfp.fill_from_wikicfp`); a date found in step 2, or
   on an earlier run, is never replaced;
4. look the venues step 3 changed up on their own pages again, so a WikiCFP
   date the venue's page confirms is cited to that page at once.

Dates that come back unchanged keep the ``verified`` day they already had, so
a week with no news gives no diff and no pull request. :func:`render_report`
writes what changed, each line with the page it was read from, as Markdown
for the pull request's body.
"""

from __future__ import annotations

import copy
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

from conftrack.deadlines import apply_checks, check_deadlines, seed_deadlines
from conftrack.linkcheck import Fetcher
from conftrack.wikicfp import Lookup, fill_from_wikicfp

WIKICFP_TERMS = "http://www.wikicfp.com/cfp/terms.jsp"


def _strip_verified(ed: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in ed.items() if k != "verified"}
    out["deadlines"] = [{k: v for k, v in d.items() if k != "verified"} for d in ed.get("deadlines") or []]
    return out


def keep_verified(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """``after``, with each edition that differs from ``before`` only in ``verified`` dates put back as it was.

    Examples:
        >>> old = {"id": "x", "editions": [{"year": 2027, "verified": "2026-12-01", "deadlines": []}]}
        >>> new = {"id": "x", "editions": [{"year": 2027, "verified": "2026-12-10", "deadlines": []}]}
        >>> keep_verified(old, new) == old
        True
    """
    was = {e["year"]: e for e in before.get("editions") or []}
    out = copy.deepcopy(after)
    out_eds = out.get("editions") or []
    for i, ed in enumerate(out_eds):
        old = was.get(ed["year"])
        if old is not None and _strip_verified(old) == _strip_verified(ed):
            out_eds[i] = copy.deepcopy(old)
    return out


def scrape(
    venues: Iterable[dict[str, Any]],
    ccf_root: Any,
    today: date,
    fetch: Fetcher,
    lookup: Callable[[str, str, int], Lookup],
    *,
    ranks: frozenset[str] | set[str] = frozenset({"A*", "A"}),
    workers: int = 8,
    delay: float = 2.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Refresh deadlines from ccf-deadlines, the venues' own pages and WikiCFP.

    Args:
        venues: Venue records to refresh; not modified.
        ccf_root: A checkout of ccf-deadlines.
        today: Written as ``verified``; decides which editions are upcoming.
        fetch: Fetcher for the venues' own pages.
        lookup: WikiCFP lookup, e.g. :meth:`conftrack.wikicfp.WikiCFP.lookup`.
        ranks: Current CORE ranks whose venues are checked on their pages and
            looked up on WikiCFP; empty for every venue. Seeding covers all.
        workers: Hosts read in parallel for the venue-page check.
        delay: Seconds between two requests to one venue host.

    Returns:
        ``(updated, summary)``: changed venues only, sorted by id; and
        ``{"seed", "checks", "wikicfp"}``, the reports of each step.

    Examples:
        >>> scrape([], ".", date(2026, 12, 10), fetch=None, lookup=None)[0]
        []
    """
    original = {v["id"]: v for v in venues}
    by_id = dict(original)

    def merge(changed: Iterable[dict[str, Any]]) -> None:
        for v in changed:
            by_id[v["id"]] = v

    def targets(ids: Iterable[str]) -> list[dict[str, Any]]:
        out = []
        for vid in sorted(ids):
            v = by_id[vid]
            if not ranks or any(r.get("system") == "core" and r.get("current") and r.get("value") in ranks for r in v.get("ranks") or []):
                out.append(v)
        return out

    seeded, seed_report = seed_deadlines(list(by_id.values()), ccf_root, today)
    merge(seeded)

    checks = check_deadlines(targets(by_id), fetch, workers, delay)
    merge(apply_checks(list(by_id.values()), checks, today.isoformat())[0])

    filled, wiki = fill_from_wikicfp(targets(by_id), lookup, today)
    merge(filled)
    if filled:
        again = check_deadlines([by_id[v["id"]] for v in filled], fetch, workers, delay)
        merge(apply_checks([by_id[v["id"]] for v in filled], again, today.isoformat())[0])
        checks = {**checks, **{k: c for k, c in again.items() if c.get("found") or k not in checks}}

    updated = []
    for vid in sorted(by_id):
        v = keep_verified(original[vid], by_id[vid])
        if v != original[vid]:
            updated.append(v)
    return updated, {"seed": seed_report, "checks": checks, "wikicfp": wiki}


# --- the report ----------------------------------------------------------------


def standing(d: dict[str, Any]) -> str:
    """How a deadline is known, in words, as ``docs/data-sources/deadlines.md`` names it.

    Examples:
        >>> standing({"kind": "paper", "due": "2027-01-22T23:59:59-12:00", "estimated": True})
        'estimated'
        >>> standing({"kind": "paper", "due": "2027-01-22T23:59:59-12:00", "source_url": "http://www.wikicfp.com/x", "basis": "wikicfp"})
        'from WikiCFP'
    """
    if d.get("estimated"):
        return "estimated"
    if d.get("basis") == "wikicfp":
        return "from WikiCFP"
    if d.get("source_url"):
        return "found on the venue's page"
    return "from ccf-deadlines"


def _keyed(deadlines: list[dict[str, Any]]) -> dict[tuple[str, str, int], dict[str, Any]]:
    seen: Counter[tuple[str, str]] = Counter()
    out = {}
    for d in deadlines:
        k = (d["kind"], d.get("label", ""))
        out[(*k, seen[k])] = d
        seen[k] += 1
    return out


def _what(year: int, key: tuple[str, str, int]) -> str:
    kind, label, _ = key
    return f"{year} {kind}" + (f" ({label})" if label else "")


def venue_changes(before: dict[str, Any] | None, after: dict[str, Any]) -> list[str]:
    """One Markdown line per changed edition or deadline, each with the page it came from.

    Examples:
        >>> venue_changes(None, {"editions": [{"year": 2027, "source_url": "https://x.example.org/"}]})
        ['- 2027: edition added. Edition source: <https://x.example.org/>']
    """
    lines: list[str] = []
    was = {e["year"]: e for e in (before or {}).get("editions") or []}
    now = {e["year"]: e for e in after.get("editions") or []}
    for year in sorted(set(was) | set(now)):
        old_ed, ed = was.get(year), now.get(year)
        if ed is None:
            lines.append(f"- {year}: edition removed (no longer on the venue's cadence)")
            continue
        if old_ed is None:
            lines.append(f"- {year}: edition added. Edition source: <{ed['source_url']}>")
        old, new = _keyed((old_ed or {}).get("deadlines") or []), _keyed(ed.get("deadlines") or [])
        # The edition's own (time) order; removed dates after the rest, in their old order.
        order = {k: (0, i) for i, k in enumerate(new)} | {k: (1, i) for i, k in enumerate(old) if k not in new}
        for key in sorted(order, key=order.__getitem__):
            o, n = old.get(key), new.get(key)
            if n is None:
                lines.append(f"- {_what(year, key)}: removed `{o['due']}` ({standing(o)})")
                continue
            src = n.get("source_url") or ed["source_url"]
            if o is None:
                lines.append(f"- {_what(year, key)}: `{n['due']}` added, {standing(n)}. Source: <{src}>")
            elif o != n:
                if o["due"] != n["due"]:
                    change = f"`{o['due']}` ({standing(o)}) to `{n['due']}` ({standing(n)})"
                else:
                    change = f"`{n['due']}` now {standing(n)}"
                lines.append(f"- {_what(year, key)}: {change}. Source: <{src}>")
    return lines


def render_report(
    before: dict[str, dict[str, Any]],
    updated: list[dict[str, Any]],
    summary: dict[str, Any],
    today: date,
    ccf_commit: str | None = None,
) -> str:
    """The pull request body: what changed and where each date was read.

    Args:
        before: Every venue as it was, by id.
        updated: Output of :func:`scrape`.
        summary: Output of :func:`scrape`.
        today: The run's date.
        ccf_commit: The ccf-deadlines commit read, if known.

    Returns:
        Markdown. The same inputs always give the same text.

    Examples:
        >>> print(render_report({}, [], {"seed": {}, "checks": {}, "wikicfp": {}}, date(2026, 12, 10)).splitlines()[0])
        ## Deadline refresh, 2026-12-10
    """
    out = [f"## Deadline refresh, {today.isoformat()}", ""]
    out += [
        "Dates come from ccf-deadlines (MIT), the venues' own pages, and WikiCFP "
        f"(CC BY-SA 3.0, terms at <{WIKICFP_TERMS}>). Each line links the page the date was read from. "
        "WikiCFP gives dates only; they are written as 23:59:59 Anywhere on Earth (AoE), by assumption. "
        "Review before merging: nothing here was read by a person.",
        "",
    ]
    if ccf_commit:
        out += [f"ccf-deadlines commit: `{ccf_commit}`", ""]
    out += [f"### Changed venues ({len(updated)})", ""]
    if not updated:
        out += ["No venue file changed.", ""]
    for v in updated:
        out += [f"#### {v.get('acronym') or v['name']}: {v['name']} (`{v['id']}`)", ""]
        out += venue_changes(before.get(v["id"]), v) + [""]

    wiki = summary.get("wikicfp") or {}
    kept = [(vid, k) for vid in sorted(wiki) for k in wiki[vid]["kept"]]
    if kept:
        out += ["### Not applied: WikiCFP disagrees with a date kept", ""]
        for vid, k in kept:
            out.append(f"- `{vid}` {wiki[vid]['year']} {k['kind']}: kept `{k['kept']}` (<{k['source_url']}>); WikiCFP says `{k['wikicfp']}`")
        out.append("")
    if wiki:
        out += ["### WikiCFP lookups", "", "| Venue | Year | Result | Filled | Event page |", "| --- | --- | --- | --- | --- |"]
        for vid in sorted(wiki):
            w = wiki[vid]
            notes = w["status"]
            if w["several_rounds"]:
                notes += f"; several rounds, left alone: {', '.join(w['several_rounds'])}"
            if w["skipped"]:
                notes += f"; not a date: {', '.join(w['skipped'])}"
            page = f"<{w['url']}>" if w["url"] else ""
            out.append(f"| `{vid}` | {w['year']} | {notes} | {', '.join(w['filled'])} | {page} |")
        out.append("")

    seed = summary.get("seed") or {}
    checks = Counter(c["status"] for c in (summary.get("checks") or {}).values())
    out += ["### Step counts", ""]
    out.append("- ccf-deadlines: " + (", ".join(f"{k.replace('_', ' ')} {len(seed[k])}" for k in seed) or "nothing to seed"))
    out.append("- Venue pages: " + (", ".join(f"{k} {checks[k]}" for k in sorted(checks)) or "nothing to check"))
    w_counts = Counter(w["status"] for w in wiki.values())
    out.append("- WikiCFP: " + (", ".join(f"{k} {w_counts[k]}" for k in sorted(w_counts)) or "nothing to look up"))
    return "\n".join(out) + "\n"
