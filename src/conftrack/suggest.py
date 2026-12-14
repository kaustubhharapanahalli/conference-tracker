"""Model suggestions for submission facts the rules missed, approved by a person (card #25).

The rules in :mod:`conftrack.facts` are conservative and leave many facts
unknown. This module asks a language model about those gaps, and keeps a
person between the model and the venue files:

1. :func:`suggest_facts` sends the visible text of each venue's call for
   papers (and guidelines page) to the model, asking only about the facts
   still unknown. Each answer comes back with a short *locator*: a heading,
   or the first words of the supporting line, so a person can find it.
   Suggestions go to a local, gitignored work file with ``status: pending``.
2. :func:`review_interactive` (or :func:`approve_ids`) records a person's
   decision on each suggestion: approved, rejected, or left pending.
3. :func:`apply_suggestions` writes only approved suggestions, with
   ``basis: model-approved``. It never replaces a fact the rules or a person
   wrote, and never writes the locator.

Why a model may only propose is recorded in
``docs/adr/0003-model-suggestions-need-approval.md``.
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from conftrack.catalog import _TIER, _core_rank
from conftrack.categories import polite_getter
from conftrack.facts import _check_date, visible_text, write_fact
from conftrack.linkcheck import Fetcher
from conftrack.schema import SUBMISSION_FACTS, TEMPLATES, check_fact_value

DEFAULT_MODEL = "claude-opus-5-5"
"""The model asked by default; ``suggest-facts --model`` overrides it."""

FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"})
"""Models that accept the server-side refusal fallback (``fallbacks: "default"``)."""

LOCATOR_MAX = 200
"""Longest locator kept, in characters."""

FACT_QUESTIONS: dict[str, str] = {
    "page_limit": "page_limit (integer): the maximum number of pages of a main-track research paper, as the pages state it.",
    "references_excluded": "references_excluded (boolean): true if references do not count towards the page limit, false if they do.",
    "template": (
        f"template (one of {', '.join(TEMPLATES)}): the paper template or format required. Use other only when the "
        "pages name a template that is none of the others."
    ),
    "double_blind": "double_blind (boolean): true if reviewing is double-blind (authors must be anonymous), false if not.",
    "rebuttal": "rebuttal (boolean): true if authors can respond to the reviews before the decision, false if the pages say they cannot.",
    "preprints_allowed": "preprints_allowed (boolean): true if posting the submission as a preprint (for example on arXiv) is allowed, false if forbidden.",
    "dual_submission_allowed": (
        "dual_submission_allowed (boolean): true if the paper may be under review elsewhere at the same time, false if "
        "that is forbidden."
    ),
    "open_access": "open_access (boolean): true if accepted papers are published open access by default, false if the pages say they are not.",
    "article_charge": (
        "article_charge (boolean): true if authors must pay an article processing or publication charge, false if the "
        "pages say there is none. A registration fee is not an article charge."
    ),
}

SYSTEM = """You read a conference's call for papers and its submission guidelines, and report submission facts about its main research track.

Report a fact only when the pages state it. If they do not, set found to false. Do not infer a fact from what is usual for the field, the publisher or earlier years, and ignore rules that apply only to other tracks (short papers, posters, demos, workshops) or to the camera-ready version.

For each fact you report, give page_url, the page that states it, and locator: the heading of the section that states it, or the first few words (at most twelve) of the sentence that states it, so a person can find it on the page."""


class MissingApiKey(ValueError):
    """Raised when ``ANTHROPIC_API_KEY`` is not set."""


def make_client(env: Mapping[str, str] | None = None) -> Any:
    """Create an Anthropic client from ``ANTHROPIC_API_KEY``.

    Args:
        env: Environment to read; defaults to ``os.environ``.

    Returns:
        An ``anthropic.Anthropic`` client.

    Raises:
        MissingApiKey: If the key is missing or empty.
    """
    env = os.environ if env is None else env
    key = env.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise MissingApiKey(
            "ANTHROPIC_API_KEY is not set. suggest-facts sends page text to the Anthropic API, which is billed to "
            "the key's owner; export the key and run it again."
        )
    import anthropic

    return anthropic.Anthropic(api_key=key)


def suggestion_id(venue_id: str, year: int, fact: str) -> str:
    """A stable id for one suggestion: ``<venue>-<year>-<fact>``.

    Examples:
        >>> suggestion_id("kdd", 2027, "page_limit")
        'kdd-2027-page_limit'
    """
    return f"{venue_id}-{year}-{fact}"


def unknown_facts(venue: dict[str, Any], proposal: dict[str, Any], taken: set[str]) -> list[str]:
    """The facts still unknown for the edition a proposal was read for.

    A fact is known if the edition already has it (any basis), if the rules
    found it in ``proposal``, or if it already has a suggestion (any status)
    in ``taken``, so a rejected suggestion is not asked again.

    Args:
        venue: The venue record.
        proposal: The venue's entry from :func:`conftrack.facts.extract_facts`.
        taken: Ids of existing suggestions.

    Returns:
        Fact names, in :data:`conftrack.schema.SUBMISSION_FACTS` order.
    """
    year = proposal.get("year")
    ed = next((e for e in venue.get("editions") or [] if e["year"] == year), None)
    if ed is None:
        return []
    have = set(ed.get("submission") or {}) | set(proposal.get("facts") or {})
    return [f for f in SUBMISSION_FACTS if f not in have and suggestion_id(venue["id"], year, f) not in taken]


def _value_schema(fact: str) -> dict[str, Any]:
    if fact == "page_limit":
        return {"type": "integer"}
    if fact == "template":
        return {"type": "string", "enum": list(TEMPLATES)}
    return {"type": "boolean"}


def request_schema(facts: list[str], urls: list[str]) -> dict[str, Any]:
    """The JSON schema the model's answer must follow.

    Args:
        facts: Facts asked about.
        urls: Pages sent; ``page_url`` must be one of them.

    Returns:
        ``{fact: {found, value, page_url, locator}}`` as a JSON schema.
    """
    one = {
        f: {
            "type": "object",
            "properties": {
                "found": {"type": "boolean"},
                "value": _value_schema(f),
                "page_url": {"type": "string", "enum": list(urls)},
                "locator": {"type": "string"},
            },
            "required": ["found", "value", "page_url", "locator"],
            "additionalProperties": False,
        }
        for f in facts
    }
    return {"type": "object", "properties": one, "required": list(facts), "additionalProperties": False}


def build_request(venue: dict[str, Any], facts: list[str], pages: list[tuple[str, str]], model: str) -> dict[str, Any]:
    """The keyword arguments for one ``client.beta.messages.create`` call.

    Args:
        venue: The venue record, for its name.
        facts: Facts to ask about.
        pages: ``(url, visible_text)`` for each page read; sent whole.
        model: Model id.

    Returns:
        Request arguments: structured output following
        :func:`request_schema`, and the server-side refusal fallback where
        the model supports it.
    """
    name = venue["name"] + (f" ({venue['acronym']})" if venue.get("acronym") else "")
    docs = "\n\n".join(f'<page url="{url}">\n{text}\n</page>' for url, text in pages)
    asks = "\n".join(f"- {FACT_QUESTIONS[f]}" for f in facts)
    prompt = f"Venue: {name}\n\n{docs}\n\nReport these facts about the main research track:\n{asks}"
    req: dict[str, Any] = {
        "model": model,
        "max_tokens": 16000,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": prompt}],
        "output_config": {
            "effort": "medium",
            "format": {"type": "json_schema", "schema": request_schema(facts, [u for u, _ in pages])},
        },
    }
    if model in FALLBACK_MODELS:
        req["betas"] = ["server-side-fallback-2026-07-01"]
        req["fallbacks"] = "default"
    return req


def parse_reply(response: Any, facts: list[str], urls: list[str]) -> tuple[str, list[dict[str, Any]]]:
    """Read the model's answer, keeping only well-formed, found facts.

    A fact is dropped if the model did not find it, if its value is of the
    wrong type, or if it names a page that was not sent.

    Args:
        response: The message returned by the client.
        facts: Facts asked about.
        urls: Pages sent.

    Returns:
        ``(status, items)``: status ``ok``, ``refused``, ``truncated`` or
        ``bad-reply``; items ``{fact, value, page_url, locator}`` in fact
        order.
    """
    stop = getattr(response, "stop_reason", None)
    if stop == "refusal":
        return "refused", []
    if stop == "max_tokens":
        return "truncated", []
    text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), "")
    try:
        data = json.loads(text)
    except ValueError:
        return "bad-reply", []
    if not isinstance(data, dict):
        return "bad-reply", []
    items = []
    for fact in facts:
        a = data.get(fact)
        if not isinstance(a, dict) or a.get("found") is not True or a.get("page_url") not in urls:
            continue
        try:
            check_fact_value(fact, a.get("value"))
        except ValueError:
            continue
        locator = " ".join(str(a.get("locator") or "").split())[:LOCATOR_MAX]
        items.append({"fact": fact, "value": a["value"], "page_url": a["page_url"], "locator": locator})
    return "ok", items


def suggest_facts(
    venues: list[dict[str, Any]],
    proposals: dict[str, dict[str, Any]],
    existing: list[dict[str, Any]],
    fetch: Fetcher,
    client: Any,
    model: str,
    limit: int,
    delay: float,
    today: str,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Ask the model about the facts the rules left unknown.

    Venues are taken best-ranked first, then by id, and only those whose rule
    run read the call for papers (status ``ok``). Their pages are fetched
    again, obeying ``robots.txt``, one request every ``delay`` seconds: page
    text is never stored, so it is not cached either.

    Args:
        venues: Venue records.
        proposals: Output of :func:`conftrack.facts.extract_facts`.
        existing: Suggestions from earlier runs; kept as they are.
        fetch: A :data:`conftrack.linkcheck.Fetcher`.
        client: An Anthropic client (or a stand-in with
            ``beta.messages.create``).
        model: Model id.
        limit: At most this many venues are sent to the model.
        delay: Seconds between two page requests.
        today: ``YYYY-MM-DD``, recorded as ``suggested_on``.

    Returns:
        ``(suggestions, runs)``: every suggestion, old and new, sorted by
        id, new ones ``status: pending``; and each queried venue's outcome
        (``ok``, ``unread``, ``refused``, ``truncated``, ``bad-reply`` or
        ``api-error: ...``).

    Raises:
        ValueError: If the API rejects the key; nothing is returned then.
    """
    import anthropic

    by_id = {s["id"]: s for s in existing}
    robots: dict[str, RobotFileParser | None] = {}
    get = polite_getter(fetch, robots, delay)
    runs: dict[str, str] = {}
    order = sorted(venues, key=lambda v: (_TIER.get(_core_rank(v).get("value", ""), 9), v["id"]))
    for v in order:
        if len(runs) >= limit:
            break
        p = proposals.get(v["id"])
        if not p or p.get("status") != "ok":
            continue
        facts = unknown_facts(v, p, set(by_id))
        if not facts:
            continue
        pages = []
        for url in [p.get("cfp_url"), p.get("guide_url")]:
            if not url:
                continue
            page = get(url)
            if not isinstance(page, str):
                pages.append((url, visible_text(page.text)))
        if not pages:
            runs[v["id"]] = "unread"
            continue
        try:
            response = client.beta.messages.create(**build_request(v, facts, pages, model))
        except anthropic.AuthenticationError as e:
            raise ValueError(f"the Anthropic API rejected ANTHROPIC_API_KEY: {e.message}") from None
        except anthropic.APIError as e:
            runs[v["id"]] = f"api-error: {type(e).__name__}"
            continue
        status, items = parse_reply(response, facts, [u for u, _ in pages])
        runs[v["id"]] = status
        for it in items:
            sid = suggestion_id(v["id"], p["year"], it["fact"])
            by_id[sid] = {
                "id": sid,
                "venue": v["id"],
                "year": p["year"],
                **it,
                "status": "pending",
                "model": model,
                "suggested_on": today,
            }
    return [by_id[k] for k in sorted(by_id)], runs


# --- review ---


def approve_ids(suggestions: list[dict[str, Any]], ids: list[str]) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Approve the listed suggestions that are pending; for non-interactive review.

    Args:
        suggestions: All suggestions (not modified).
        ids: Ids a person approved.

    Returns:
        The updated suggestions, and a report with keys ``approved``,
        ``not_pending`` (already approved or rejected; left as they were) and
        ``unknown``.
    """
    out = copy.deepcopy(suggestions)
    by_id = {s["id"]: s for s in out}
    report: dict[str, list[str]] = {"approved": [], "not_pending": [], "unknown": []}
    for sid in dict.fromkeys(ids):
        s = by_id.get(sid)
        if s is None:
            report["unknown"].append(sid)
        elif s["status"] != "pending":
            report["not_pending"].append(sid)
        else:
            s["status"] = "approved"
            report["approved"].append(sid)
    return out, report


def review_interactive(
    suggestions: list[dict[str, Any]], ask: Callable[[str], str], say: Callable[[str], None]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Show each pending suggestion and record approve, reject or skip.

    Args:
        suggestions: All suggestions (not modified).
        ask: Prompts and returns the answer (``input`` in the terminal).
        say: Shows a line (``print`` in the terminal).

    Returns:
        The updated suggestions, and counts of ``approved``, ``rejected``
        and ``skipped``. Answering ``q`` stops; the rest stay pending.
    """
    out = copy.deepcopy(suggestions)
    pending = [s for s in out if s["status"] == "pending"]
    counts = {"approved": 0, "rejected": 0, "skipped": 0}
    for i, s in enumerate(pending, 1):
        value = ("yes" if s["value"] else "no") if isinstance(s["value"], bool) else s["value"]
        say(f"\n[{i}/{len(pending)}] {s['id']}")
        say(f"  {s['venue']} {s['year']}: {s['fact']} = {value}")
        say(f"  page:        {s['page_url']}")
        say(f"  look for:    {s['locator']}")
        while True:
            answer = ask("  approve, reject, skip or quit? [a/r/s/q] ").strip().lower()[:1]
            if answer in ("a", "r", "s", "q"):
                break
        if answer == "q":
            break
        if answer == "a":
            s["status"] = "approved"
            counts["approved"] += 1
        elif answer == "r":
            s["status"] = "rejected"
            counts["rejected"] += 1
        else:
            counts["skipped"] += 1
    return out, counts


def apply_suggestions(
    venues: list[dict[str, Any]], suggestions: list[dict[str, Any]], applied_on: str
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Write approved suggestions into venues, with ``basis: model-approved``.

    Pending and rejected suggestions are never written. A fact the rules or a
    person wrote (``basis: rules`` or ``hand``) is never replaced. Only the
    value, the page, the date and the basis are written; the locator stays in
    the work file.

    Args:
        venues: Venue records (not modified).
        suggestions: All suggestions; only ``status: approved`` ones count.
        applied_on: ``YYYY-MM-DD``, written as ``verified`` on new or changed
            facts.

    Returns:
        The updated venues, and a report with keys ``written``,
        ``unchanged``, ``kept`` (a rules or hand fact was there) and
        ``missing`` (no such venue or edition), each a list of suggestion ids.

    Raises:
        ValueError: On a bad date or an approved value of the wrong type.
            Nothing is written in that case.
    """
    _check_date(applied_on)
    approved = [s for s in suggestions if s.get("status") == "approved"]
    for s in approved:
        try:
            check_fact_value(s["fact"], s["value"])
        except ValueError as e:
            raise ValueError(f"{s['id']}: {e}") from None
        if urlsplit(str(s.get("page_url"))).scheme not in ("http", "https"):
            raise ValueError(f"{s['id']}: page_url {s.get('page_url')!r} is not a web address")
    out = [copy.deepcopy(v) for v in venues]
    by_id = {v["id"]: v for v in out}
    report: dict[str, list[str]] = {"written": [], "unchanged": [], "kept": [], "missing": []}
    for s in sorted(approved, key=lambda s: s["id"]):
        v = by_id.get(s["venue"])
        ed = next((e for e in (v or {}).get("editions") or [] if e["year"] == s["year"]), None)
        if ed is None:
            report["missing"].append(s["id"])
            continue
        old = (ed.get("submission") or {}).get(s["fact"])
        if old and old.get("basis") in ("rules", "hand"):
            report["kept"].append(s["id"])
            continue
        report[write_fact(ed, s["fact"], s["value"], s["page_url"], applied_on, "model-approved")].append(s["id"])
    return out, report

