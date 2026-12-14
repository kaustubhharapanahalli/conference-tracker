"""Read submission facts from a venue's call for papers, by rules (card #24).

For each venue with an edition, the extractor

1. reads the call for papers recorded with the venue's categories (else it
   follows the call-for-papers link from the newest edition's page), if
   ``robots.txt`` allows it, and unless its address names another track
   (a workshop, a journal track, a co-located event),
2. follows the call's link to its submission or author-guidelines page on the
   same site, if it has one, and
3. runs one conservative rule per fact over each page's visible text.

A rule returns a value only when the page says so plainly: a page limit, a
boolean, or a template name. It returns ``None`` (unknown) when it finds
nothing, or when the page contradicts itself. Two pages that disagree also
leave the fact unknown. "Unknown" is never written as ``false``: ``false``
means the page says no.

Each finding carries the character offset of its evidence in the page's
visible text, so a reviewer can find it. The offset stays in the local,
gitignored proposals file. Venue files get only the value, the page it was
read on, the date and ``basis: rules``; no call-for-papers wording is kept
(see decision 7 in ``docs/adr/0001-data-sources-and-licensing.md``).

:func:`apply_facts` writes proposals into the edition they were read for. It
never replaces a fact a person entered (``basis: hand``) or approved
(``basis: model-approved``), and leaves ``verified`` alone when a fact is
unchanged, so re-running it changes nothing.
"""

from __future__ import annotations

import copy
import csv
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, NamedTuple
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from conftrack.catalog import _TIER, _core_rank
from conftrack.categories import _BLOCK_TAGS, _CFP_HREF, _CFP_TEXT, _HEADINGS, _Anchors, _page_url, _site, find_cfp_links, polite_getter
from conftrack.linkcheck import Fetcher, Page
from conftrack.schema import SUBMISSION_FACTS, check_fact_value


class Finding(NamedTuple):
    """A fact's value, and where its evidence starts in the page's visible text."""

    value: Any
    offset: int


# --- polite fetching ---


# --- visible text ---

_BREAKS = _BLOCK_TAGS | _HEADINGS | {"li", "ul", "ol", "br", "hr", "nav", "main", "aside", "blockquote", "pre"}


class _Lines(HTMLParser):
    """Visible text with a line break at every block element; inline tags keep words together."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript", "template"):
            self._skip += 1
        elif tag in _BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "template") and self._skip:
            self._skip -= 1
        elif tag in _BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        # A newline in the HTML source wraps a paragraph; it is not a break. Only block tags break lines.
        if not self._skip:
            self.parts.append(re.sub(r"\s+", " ", data))


def visible_text(html: str) -> str:
    """A page's visible text, one line per block, whitespace collapsed.

    Newlines in the HTML source are spaces, so a paragraph wrapped in the
    source stays one line and its sentences stay whole.

    Offsets returned by the extractors index into this string.

    Args:
        html: The page's HTML (plain text passes through unchanged).

    Returns:
        The text, lines joined by ``"\\n"``, without empty lines.

    Examples:
        >>> visible_text("<p>Up to <b>8</b> pages.</p><p>Double-blind.</p>")
        'Up to 8 pages.\\nDouble-blind.'
    """
    parser = _Lines()
    parser.feed(html)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


# --- helpers shared by the rules ---

_NUMBER_WORDS = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty".split()
    )
}
# Not part of a name or a year such as "ICAPS-27" or "v2.1".
_NUM = r"(?<![\w.-])(\d{1,3}|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r")"
_CLAUSE_END = re.compile(r"[.;,!?](?=\s)|\n|\(|\)")
_SENTENCE_END = re.compile(r"[.;!?](?=\s)|\n")
_LINE_END = re.compile(r"\n")
# Clauses about another track or a later stage do not describe the main paper.
_OTHER_TRACK = re.compile(
    r"\b(?:short|poster|demo|demonstrations?|doctoral|tutorials?|workshops?|camera[- ]?ready|final (?:version|paper)|"
    r"students?|position papers?|industry|industrial|late[- ]breaking|work[- ]in[- ]progress|extended abstracts?|"
    r"abstracts?|journal[- ](?:track|first)|lightning|vision papers?|artifacts?|competitions?|proposals?|special\s+sessions?)\b",
    re.I,
)
# Sentences about the accepted, final version describe a later page budget.
_LATER_STAGE = re.compile(
    r"\b(?:camera[- ]?ready|final\s+(?:versions?|papers?|manuscripts?)|accepted\s+papers?|additional\s+pages?|"
    r"extra\s+pages?|proceedings\s+version)\b",
    re.I,
)
_MAIN_TRACK = re.compile(r"\b(?:full|(?<!pages\s)(?<!page\s)long|regular|research|main|technical)\b", re.I)
# A length the call only recommends, or says it does not enforce, is not a limit.
_NOT_A_LIMIT = re.compile(r"\brecommend\w*|\bsuggest\w*|\bno\s+strict\b", re.I)
_CLAUSE_HEAD_END = re.compile(r"[.;,!?](?=\s)|\n|\)")


def _around(text: str, start: int, end: int, stops: re.Pattern[str]) -> str:
    """The span of ``text`` around ``[start, end)`` bounded by ``stops``."""
    left = max((m.end() for m in stops.finditer(text, 0, start)), default=0)
    right = stops.search(text, end)
    return text[left : right.start() if right else len(text)]


def _clause(text: str, m: re.Match[str]) -> str:
    return _around(text, m.start(), m.end(), _CLAUSE_END)


def _heading(text: str, pos: int) -> str:
    """The nearest heading-like line above ``pos``: at most 8 words, no digit, no closing punctuation; else ``""``."""
    for line in reversed(text[: text.rfind("\n", 0, pos) + 1].splitlines()):
        if len(line.split()) <= 8 and not re.search(r"\d|[.;:,!?]$", line):
            return line
    return ""


def _head(text: str, m: re.Match[str]) -> str:
    """For a match inside parentheses, the words before the "(" in its clause; else ``""``.

    In "short papers (up to 6 pages)", the parenthesis belongs to "short papers".
    """
    left = max((x.end() for x in _CLAUSE_END.finditer(text, 0, m.start())), default=0)
    if left == 0 or text[left - 1] != "(":
        return ""
    start = max((x.end() for x in _CLAUSE_HEAD_END.finditer(text, 0, left - 1)), default=0)
    return text[start : left - 1]


def _sentence(text: str, m: re.Match[str]) -> str:
    return _around(text, m.start(), m.end(), _SENTENCE_END)


def _vote(votes: list[Finding]) -> Finding | None:
    """One value if every vote agrees (the first vote's offset), else ``None``."""
    if not votes or len({v.value for v in votes}) > 1:
        return None
    return votes[0]


def _polar(
    text: str,
    yes: list[re.Pattern[str]],
    no: list[re.Pattern[str]],
    keep: Callable[[str], bool] = lambda clause: True,
    unit: Callable[[str, re.Match[str]], str] = _sentence,
) -> Finding | None:
    """Votes from ``yes`` and ``no`` patterns; a ``yes`` inside a ``no`` match does not count.

    A match counts only if ``keep`` accepts the span ``unit`` cuts around it.
    """
    no_hits = [m for p in no for m in p.finditer(text) if keep(unit(text, m))]
    spans = [(m.start(), m.end()) for m in no_hits]
    votes = [Finding(False, m.start()) for m in no_hits]
    for p in yes:
        for m in p.finditer(text):
            if any(s <= m.start() < e or s < m.end() <= e for s, e in spans):
                continue
            if keep(unit(text, m)):
                votes.append(Finding(True, m.start()))
    votes.sort(key=lambda f: f.offset)
    return _vote(votes)


def _main_track(clause: str) -> bool:
    return not _OTHER_TRACK.search(clause)


# --- one rule per fact ---

_LIMIT = (
    r"(?:up to|at most|a maximum of|maximum of|maximum|max\.?|limited to|no more than|not (?:to )?exceed|"
    r"no longer than|not be longer than|must not exceed|should not exceed|cannot exceed|may not exceed|"
    r"must be at most|within)"
)
_PAGE_LIMIT = [
    re.compile(rf"\b{_LIMIT}\s+(?:of\s+)?{_NUM}(?:\s*\(\s*\w+\s*\))?\s*(?:[- ]?pages?)\b", re.I),
    re.compile(rf"\b{_NUM}[- ]pages?\s+(?:limit|maximum|max\b)", re.I),
    re.compile(rf"\bpage[- ]limit\s+(?:is|of)\s+{_NUM}\b", re.I),
    re.compile(
        rf"\b{_NUM}\s*pages?\s*,?\s*\(?\s*(?:excluding|not including|exclusive of|plus|\+|without)\s+(?:\w+\s+){{0,2}}?"
        r"(?:references|bibliography|citations)",
        re.I,
    ),
    re.compile(rf"\b{_NUM}\s*pages?\s*(?:max(?:imum)?)\b", re.I),
]


def _number(token: str) -> int:
    token = token.lower()
    return _NUMBER_WORDS[token] if token in _NUMBER_WORDS else int(token)


def page_limit(text: str) -> Finding | None:
    """The page limit of a main-track paper.

    Reads phrases such as "up to 8 pages", "an 8-page limit", "page limit is
    8" and "8 pages excluding references". A clause about another track (short
    papers, posters, demos, workshops) or a later stage (camera-ready) is
    ignored, as is a length the call only recommends ("we recommend up to 10
    pages"). A bare parenthesis ("(up to 6 pages)") takes its track from the
    words before it; a clause that names no track takes it from the nearest
    heading above (a short line), so a limit under "Poster Abstracts" is
    ignored. If the remaining numbers disagree, those in a clause naming the
    main track ("full", "long", "regular", "research") decide; if they still
    disagree, the limit is unknown.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The limit (1 to 60) and its offset, or ``None``.

    Examples:
        >>> page_limit("Long papers: up to 8 pages.\\nShort papers: up to 4 pages.").value
        8
    """
    found: list[tuple[Finding, bool]] = []
    for p in _PAGE_LIMIT:
        for m in p.finditer(text):
            n = _number(m.group(1))
            clause = _clause(text, m)
            if not (_OTHER_TRACK.search(clause) or _MAIN_TRACK.search(clause)):
                clause = _head(text, m) + " " + clause  # a bare parenthesis takes its track from the words before it
            if not (_OTHER_TRACK.search(clause) or _MAIN_TRACK.search(clause)):
                clause = _heading(text, m.start()) + " " + clause  # else from the heading of its section
            sentence = _sentence(text, m)
            if 1 <= n <= 60 and _main_track(clause) and not _LATER_STAGE.search(sentence) and not _NOT_A_LIMIT.search(sentence):
                found.append((Finding(n, m.start()), bool(_MAIN_TRACK.search(clause))))
    found.sort(key=lambda f: f[0].offset)
    return _vote([f for f, _ in found]) or _vote([f for f, main in found if main])


_REFS = r"(?:references|bibliography|bibliographic references|citations)"
_PAGE_CONTEXT = re.compile(r"\bpages?\b|\blimit\b|\blength\b", re.I)
_REFS_OUT = [
    re.compile(
        rf"\b(?:excluding|exclusive of|not including|without|plus|\+|in addition to|not counting|apart from)\s+(?:the\s+)?"
        rf"(?:\w+\s+){{0,2}}?{_REFS}",
        re.I,
    ),
    re.compile(rf"\b{_REFS}(?:\s+\w+){{0,6}}?\s+(?:do|does|will|shall|would)\s+not\s+count", re.I),
    re.compile(rf"\b{_REFS}(?:\s+\w+){{0,4}}?\s+(?:are|is)\s+(?:not\s+(?:included|counted)|excluded)", re.I),
    re.compile(rf"\bunlimited\s+(?:\w+\s+){{0,3}}?{_REFS}", re.I),
]
_REFS_IN = [
    re.compile(rf"(?<!not )\b(?:including|inclusive of|includes?)\s+(?:the\s+|all\s+)?(?:\w+\s+){{0,2}}?{_REFS}", re.I),
    re.compile(
        rf"\b{_REFS}(?:\s+(?!(?:not|never|do|does|don|doesn)\b)\w+){{0,6}}?\s+(?:counts?|are counted|is counted|are included|is included)\s+"
        r"(?:in|towards?|against|within)\s+(?:the\s+)?(?:\w+\s+)?(?:page|length|limit)",
        re.I,
    ),
]


def references_excluded(text: str) -> Finding | None:
    """Whether references are outside the page limit.

    ``True`` for "excluding references", "plus unlimited references",
    "references do not count"; ``False`` for "including references" or
    "references count towards the page limit". Only clauses that also speak of
    pages, a limit or a length count.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """

    def about_pages(clause: str) -> bool:
        return bool(_PAGE_CONTEXT.search(clause)) and _main_track(clause)

    return _polar(text, _REFS_OUT, _REFS_IN, about_pages, _clause_or_sentence)


def _clause_or_sentence(text: str, m: re.Match[str]) -> str:
    # A clause, widened to its sentence when the clause alone has no page context.
    clause = _clause(text, m)
    return clause if _PAGE_CONTEXT.search(clause) else _sentence(text, m)


_TEMPLATE_NAMES = [
    ("acm", r"acm|acmart|sigconf|acm\s+sig\w*"),
    ("ieee", r"ieee|ieeetran"),
    ("lncs", r"lncs|llncs|springer\s+lncs|lecture notes in computer science"),
    ("neurips", r"neurips|nips"),
    ("aaai", r"aaai"),
    ("acl", r"\*?acl"),
]
_TEMPLATE_WORD = r"(?:templates?|format(?:ted|ting)?|style(?:\s+files?)?|(?:document\s+)?class|author\s+kit|latex|proceedings\s+format)"


def template(text: str) -> Finding | None:
    """The paper template the call requires.

    A template counts only next to a word such as "template", "format",
    "style files" or "author kit": a sponsor's name alone is not a template.
    Two different templates leave the fact unknown. ``other`` is never
    returned by the rules; it is for a person or a reviewed suggestion.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        One of ``acm``, ``ieee``, ``lncs``, ``neurips``, ``aaai``, ``acl``,
        and its offset, or ``None``.
    """
    votes = []
    for name, pat in _TEMPLATE_NAMES:
        before = re.compile(rf"(?<![\w-])(?:{pat})(?![\w-])(?:\s+(?:[\w'’-]+\s+){{0,3}}?){_TEMPLATE_WORD}\b", re.I)
        after = re.compile(rf"\b{_TEMPLATE_WORD}\s+(?:\w+\s+){{0,3}}?(?:{pat})(?![\w-])", re.I)
        for p in (before, after):
            for m in p.finditer(text):
                if _main_track(_clause(text, m)):
                    votes.append(Finding(name, m.start()))
    votes.sort(key=lambda f: f.offset)
    return _vote(votes)


_BLIND_YES = [
    re.compile(r"\bdouble[- ]?(?:blind|anonymi[sz]ed|anonymous)\b", re.I),
    re.compile(r"\b(?:submissions?|papers?|manuscripts?)\s+(?:must|should|need to|are to)\s+be\s+(?:fully\s+|properly\s+)?anonymi[sz]ed", re.I),
    re.compile(r"\banonymi[sz]ed\s+submissions?\b", re.I),
]
_BLIND_NO = [
    re.compile(r"\bsingle[- ]?(?:blind|anonymous)\b", re.I),
    re.compile(r"\b(?:do|does|need|should|must)\s+not\s+(?:need\s+to\s+)?be\s+(?:\([^()]{0,60}\)\s+)?anonymi[sz]ed", re.I),
    re.compile(r"\bnot\s+(?:be\s+)?double[- ]?(?:blind|anonymous)\b", re.I),
]


def double_blind(text: str) -> Finding | None:
    """Whether reviewing is double-blind.

    ``True`` for "double-blind", "double-anonymous" or "submissions must be
    anonymized"; ``False`` for "single-blind" or "need not be anonymized".
    Sentences about other tracks (demos, posters, workshops) are ignored, so a
    single-blind demo track does not contradict a double-blind main track.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """
    return _polar(text, _BLIND_YES, _BLIND_NO, _main_track)


_REBUTTAL_YES = [
    re.compile(r"\brebuttals?\b", re.I),
    re.compile(r"\bauthor(?:s'?|'s)?\s+(?:response|feedback)\b", re.I),
    re.compile(r"\bauthors?\s+(?:will\s+)?(?:have|be given)\s+(?:the|an)\s+(?:opportunity|chance)\s+to\s+respond", re.I),
]
_REBUTTAL_NO = [
    re.compile(r"\bno\s+(?:author\s+)?(?:rebuttals?|response)\b(?:\s+(?:phase|period|stage))?", re.I),
    re.compile(r"\bwithout\s+(?:a\s+|any\s+)?(?:rebuttals?|author\s+response)\b", re.I),
    re.compile(r"\b(?:not|never)\s+(?:have|include|offer|hold)\s+(?:a\s+|an\s+|any\s+)?(?:rebuttals?|author\s+response)\b", re.I),
]


def rebuttal(text: str) -> Finding | None:
    """Whether authors can respond to reviews before the decision.

    ``True`` for "rebuttal" or "author response"; ``False`` for "no rebuttal"
    or "without a rebuttal". Sentences about other tracks are ignored.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """
    return _polar(text, _REBUTTAL_YES, _REBUTTAL_NO, _main_track)


def _stance(
    text: str,
    mention: re.Pattern[str],
    yes_negated: re.Pattern[str],
    no: re.Pattern[str],
    yes: re.Pattern[str],
    skip: re.Pattern[str] | None = None,
) -> Finding | None:
    """Vote per sentence that mentions a topic: yes, no, or neither when it says both.

    A sentence that matches ``skip`` is about something else and does not vote.

    ``yes_negated`` are permissive phrases that contain a negation ("does not
    violate"); they are read first, then removed, then ``no`` is read and
    removed, then ``yes``.
    """
    votes, seen = [], set()
    for m in mention.finditer(text):
        s = _sentence(text, m)
        start = text.rfind(s, 0, m.end())
        if start in seen or (skip is not None and skip.search(s)):
            continue
        seen.add(start)
        # Removed phrases leave a mark, so "are not allowed" minus "not" is not "are allowed".
        pos = bool(yes_negated.search(s))
        s1 = yes_negated.sub(" \x00 ", s)
        neg = bool(no.search(s1))
        pos = pos or bool(yes.search(no.sub(" \x00 ", s1)))
        if pos != neg:
            votes.append(Finding(pos, m.start()))
    return _vote(votes)


_PREPRINT = re.compile(r"\barxiv\b|\bpre-?prints?\b", re.I)
_PREPRINT_YES_NEG = re.compile(
    r"\b(?:does|do|will|would|shall)\s+not\s+(?:violate|prevent|preclude|disqualify|count|constitute|affect|break|jeopardi[sz]e)\b|"
    r"\bnot\s+(?:prohibited|forbidden|discouraged|considered|counted|regarded)\b|\bno\s+(?:restrictions?|problem)\b",
    re.I,
)
_PREPRINT_NO = re.compile(
    r"\b(?:may|must|should|shall|can|could)\s*not\b|\bcannot\b|\b(?:are|is)\s+not\s+(?:allowed|permitted)\b|"
    r"\bnot\s+be\s+(?:posted|made|publicly)\b|\bprohibited\b|\bforbidden\b|\bnot\s+allowed\b|\bnot\s+permitted\b|"
    r"\bdisallowed\b|\brefrain\b",
    re.I,
)
_PREPRINT_YES = re.compile(
    r"\b(?:may|can|allowed|permitted|welcome|free\s+to|fine|acceptable|ok|okay|encouraged)\b", re.I
)


def preprints_allowed(text: str) -> Finding | None:
    """Whether the submission may be posted as a preprint (e.g. on arXiv).

    Each sentence that mentions arXiv or preprints votes: ``True`` for "may
    post", "is permitted", "does not violate"; ``False`` for "must not",
    "is not allowed", "prohibited". A sentence that says both does not vote.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """
    return _stance(text, _PREPRINT, _PREPRINT_YES_NEG, _PREPRINT_NO, _PREPRINT_YES)


_DUAL = re.compile(
    r"\b(?:concurrent(?:ly)?|simultaneous(?:ly)?|parallel|dual|double)[- ]?(?:submi\w+|under\s+review|reviewed)\b|"
    r"\bunder\s+review\s+(?:elsewhere|at\s+an(?:other)?|at\s+other|in\s+an(?:other)?|for\s+an(?:other)?|by\s+an(?:other)?)\b|"
    r"\bsubmitted\s+(?:elsewhere|to\s+an(?:other)?\s+\w+)\b|\bconsidered\s+for\s+publication\s+elsewhere\b",
    re.I,
)
_DUAL_YES_NEG = re.compile(r"(?!)")
_DUAL_NO = re.compile(
    r"\bnot\b|\bno\b|\bcannot\b|\bprohibit\w*|\bforbid\w*|\breject\w*|\bviolat\w*|\bdisallow\w*|\bnor\b|\bmust\s+be\s+original\b",
    re.I,
)
_DUAL_YES = re.compile(r"\b(?:are|is)\s+(?:allowed|permitted|acceptable)\b|\bmay\s+be\s+(?:submitted|under\s+review)\b", re.I)


def dual_submission_allowed(text: str) -> Finding | None:
    """Whether the paper may be under review elsewhere at the same time.

    Each sentence that mentions concurrent, simultaneous or dual submission,
    or being under review elsewhere, votes: ``False`` when it says "not",
    "rejected", "prohibited" or "violation"; ``True`` when it says such
    submissions "are allowed". A sentence that says both does not vote, nor
    does one that mentions arXiv or preprints: that is the preprint policy.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """
    return _stance(text, _DUAL, _DUAL_YES_NEG, _DUAL_NO, _DUAL_YES, skip=_PREPRINT)


_OA = re.compile(r"\bopen[- ]access\b", re.I)
_OA_OPTION = re.compile(
    r"\boption\w*|\bopt(?:[- ]in)?\b|\bchoose\b|\bchoice\b|\belect\b|\bfor\s+an?\s+(?:additional\s+|extra\s+)?fee\b|"
    r"\bupon\s+payment\b|\bif\s+(?:the\s+)?authors?\s+(?:wish|want|prefer)|\bhybrid\b|"
    r"\brepositor(?:y|ies)\b|\bself[- ]archiv\w*|\bencourag\w*|\bagreements?\b|\bpay(?:s|ing|ment)?\b|"
    r"\b(?:may|can)\s+(?:\w+\s+){0,2}?publish\w*|\balternative\w*|\bpre-?prints?\b",
    re.I,
)
_OA_CONTEXT = re.compile(r"\bproceedings\b|\bpublish\w*|\bpapers?\b|\barticles?\b|\bavailable\b", re.I)
_OA_NO = re.compile(r"\bnot\b[^.]{0,20}\bopen[- ]access\b", re.I)


def open_access(text: str) -> Finding | None:
    """Whether accepted papers are published open access.

    Each sentence that says "open access" next to proceedings, papers or
    publishing votes ``True``, or ``False`` for "not ... open access". A
    sentence that offers open access as an option (for a fee, if authors
    choose) does not vote: that is a paid choice, not the venue's default.
    Nor does one about sharing in an open-access repository or as an
    open-access preprint, an institution's open-access agreement, or paying
    to publish open access.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """
    votes, seen = [], set()
    for m in _OA.finditer(text):
        s = _sentence(text, m)
        if s in seen or not _OA_CONTEXT.search(s) or _OA_OPTION.search(s):
            continue
        seen.add(s)
        votes.append(Finding(not _OA_NO.search(s), m.start()))
    return _vote(votes)


_APC = re.compile(
    r"(?<![\w-])APCs?(?![\w-])|\barticle[- ]processing\s+(?:charges?|fees?)\b|\bpublication\s+(?:charges?|fees?)\b|"
    r"\bpage\s+charges?\b|\bopen[- ]access\s+(?:charges?|fees?)\b|\bpublishing\s+(?:charges?|fees?)\b"
)
_APC_I = re.compile(_APC.pattern.replace("(?<![\\w-])APCs?(?![\\w-])|", ""), re.I)
_APC_NO = re.compile(
    r"\bno\s+(?:\w+\s+){0,3}?(?:APCs?|charges?|fees?|costs?)\b|\bfree\s+of\s+(?:charge|cost)\b|"
    r"\bwithout\s+(?:any\s+|an?\s+)?(?:\w+\s+){0,2}?(?:APCs?|charges?|fees?)\b|\bwaived\s+for\s+all\b|"
    r"\bcovered\s+by\s+the\s+(?:conference|organi[sz]ers?|society|sponsors?)\b|\b(?:does|do|will)\s+not\s+(?:charge|pay)\b|"
    r"\bat\s+no\s+(?:\w+\s+)?cost\b",
    re.I,
)
# Optional over-length charges, and charges that depend on the author, say nothing about the venue.
_APC_SKIP = re.compile(
    r"\bover[- ]?length\b|\b(?:additional|extra|excess|further)\s+pages?\b|\bper[- ]page\b|\bif\b|\bunless\b|"
    r"\bwhether\b|\bwaivers?\b|\bdepend\w*|\bnot\s+yet\b|\binstitutions?\b|\boptional\w*|\boptions?\b|"
    r"\bmajority\b|\bdiscount\w*|\beligible\b|\bsubsidi[sz]\w*|\b(?:non-?)?members?\b|"
    r"\b(?:may|can)\s+(?:\w+\s+){0,3}?publish\w*|\bchoose\b|\bselect\b|\bopt(?:[- ]in)?\b",
    re.I,
)
# A paragraph about a journal route describes the journal's charge, not the conference's.
_APC_JOURNAL = re.compile(r"\bjournals?\b", re.I)
# Under ACM Open, whether an author pays depends on their institution: the call cannot settle it.
_ACM_OPEN = re.compile(r"\bACM\s+Open\b", re.I)
# The bare acronym "APC" is also a committee role (area paper chair); count it only beside money words.
_APC_MONEY = re.compile(
    r"\bcharg\w*|\bfees?\b|\bpa(?:y|id|ying|yment)\b|\bcosts?\b|\bpric\w*|[$€£]|\b(?:USD|EUR|GBP)\b|"
    r"\bopen[- ]access\b|\bpublish\w*",
    re.I,
)


def article_charge(text: str) -> Finding | None:
    """Whether authors pay an article processing or publication charge.

    Each sentence that mentions an APC, an article processing charge, a
    publication fee or page charges votes ``False`` if it says "no ...
    charges", "free of charge", "waived for all" or "covered by the
    conference", and ``True`` otherwise. A sentence about optional
    over-length page charges, or a charge that depends on the author ("if",
    "unless", "institutions", "options", "discounted", a member's rate, or
    paying to publish open access by choice), does not vote, nor does one in
    a paragraph about a journal, nor one about buying further pages. The bare
    acronym "APC" counts only beside a money word or a "no charge" phrase (it also names a paper
    chair). A page under the ACM Open model gives no answer: whether an
    author pays depends on their institution. Registration fees do not count.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        The boolean and its offset, or ``None``.
    """
    if _ACM_OPEN.search(text):
        return None
    votes, seen = [], set()
    acronyms = {m.start() for m in _APC.finditer(text)} - {m.start() for m in _APC_I.finditer(text)}
    hits = sorted([*_APC.finditer(text), *_APC_I.finditer(text)], key=lambda m: m.start())
    for m in hits:
        s = _sentence(text, m)
        if s in seen or _APC_SKIP.search(s) or _APC_JOURNAL.search(_around(text, m.start(), m.end(), _LINE_END)):
            continue
        if m.start() in acronyms and not (_APC_MONEY.search(s.replace(m.group(0), "")) or _APC_NO.search(s)):
            continue
        seen.add(s)
        votes.append(Finding(not _APC_NO.search(s), m.start()))
    return _vote(votes)


EXTRACTORS: dict[str, Callable[[str], Finding | None]] = {
    "page_limit": page_limit,
    "references_excluded": references_excluded,
    "template": template,
    "double_blind": double_blind,
    "rebuttal": rebuttal,
    "preprints_allowed": preprints_allowed,
    "dual_submission_allowed": dual_submission_allowed,
    "open_access": open_access,
    "article_charge": article_charge,
}
"""One rule per fact, in :data:`conftrack.schema.SUBMISSION_FACTS` order."""


def extract_from_text(text: str) -> dict[str, Finding]:
    """Run every rule over one page's visible text.

    Args:
        text: Output of :func:`visible_text`.

    Returns:
        ``{fact: Finding}`` for the facts found, in fact order.
    """
    out = {}
    for fact, rule in EXTRACTORS.items():
        found = rule(text)
        if found is not None:
            out[fact] = found
    return out


# --- finding the submission guidelines ---

_GUIDE_TEXT = [
    re.compile(r"\b(?:submission|author(?:s'?)?|paper)\s+(?:guidelines?|instructions?|policies|policy|kit)\b", re.I),
    re.compile(r"\binstructions?\s+(?:for|to)\s+authors?\b|\bformatting\s+(?:instructions?|guidelines?)\b", re.I),
    re.compile(r"\bhow\s+to\s+submit\b|\bpaper\s+submission\b|\bsubmission\s+(?:information|details|requirements)\b", re.I),
]
_GUIDE_HREF = [
    re.compile(r"(?:submission|author)[-_]?(?:guidelines?|instructions?|polic(?:y|ies)|kit|info)", re.I),
    re.compile(r"(?:for|instructions)[-_]?authors?|authors?[-_]?(?:guide|info)", re.I),
    re.compile(r"/(?:submission|submissions|authors?)(?:[/.\-_]|$)", re.I),
]


def find_guideline_links(html: str, base: str) -> list[str]:
    """List links to the submission or author-guidelines page, best first.

    A link counts if its text or address names submission guidelines, author
    instructions, a submission policy or an author kit, and it stays on the
    same site as ``base``.

    Args:
        html: The call for papers' HTML.
        base: Its final URL, for resolving relative links.

    Returns:
        Absolute http(s) URLs without fragments, each once, best first.

    Examples:
        >>> find_guideline_links('<a href="guide.html">Author guidelines</a>', "https://x.org/cfp")
        ['https://x.org/guide.html']
    """
    parser = _Anchors()
    parser.feed(html)
    home = _site(urlsplit(base).netloc)
    ranked: dict[str, int] = {}
    for href, text in parser.links:
        url = urldefrag(urljoin(base, href.strip()))[0]
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or _site(parts.netloc) != home:
            continue
        ranks = [i for i, p in enumerate(_GUIDE_TEXT) if p.search(text)]
        ranks += [i for i, p in enumerate(_GUIDE_HREF) if p.search(parts.path + "?" + parts.query)]
        if ranks and url.rstrip("/") != base.rstrip("/"):
            ranked[url] = min(ranked.get(url, 99), min(ranks))
    return sorted(ranked, key=lambda u: ranked[u])


# --- reading venues ---


def target_edition(venue: dict[str, Any]) -> dict[str, Any] | None:
    """The edition whose page the call for papers was found from: the newest with a link, else the newest."""
    eds = sorted(venue.get("editions") or [], key=lambda e: e["year"])
    linked = [e for e in eds if e.get("url")]
    return (linked or eds or [None])[-1]


def known_cfp(venue: dict[str, Any]) -> str | None:
    """The call for papers recorded with the venue's categories (card #5), if any."""
    for c in venue.get("categories") or []:
        if c.get("basis") in ("cfp-topics", "cfp-keywords"):
            return c["source_url"]
    return None


_OTHER_TRACK_URL = re.compile(
    r"workshop|tutorial|demo|poster|journal[-_]?(?:track|first)|doctoral|industry|artifact|competition|committee|"
    r"volunteer|(?<![a-z])(?:pods?|phd|students?|svs?|short[-_]?papers?)(?![a-z])",
    re.I,
)
_RESEARCHR_TRACK = re.compile(r"^/(?:track|committee|details|program)/([^/]+)/")


def other_track_url(url: str, venue: dict[str, Any]) -> bool:
    """Whether a call-for-papers address belongs to another track or event.

    True when the path names a workshop, tutorial, demo, poster, journal
    track, doctoral or industry track, artifacts, a competition, a committee,
    student volunteers or a pod, or when a ``conf.researchr.org`` track is not the venue's own (its slug does
    not start with the venue's acronym, as with a co-located event).

    Examples:
        >>> other_track_url("https://x.org/2027/CallForWorkshops", {})
        True
        >>> other_track_url("https://conf.researchr.org/track/icse-2027/icse-2027-research-track", {"acronym": "ICSE"})
        False
    """
    parts = urlsplit(url)
    if _OTHER_TRACK_URL.search(parts.path):
        return True
    m = _RESEARCHR_TRACK.match(parts.path)
    acronym = re.sub(r"[^a-z0-9]", "", (venue.get("acronym") or "").lower())
    if parts.netloc.lower() == "conf.researchr.org" and m and acronym:
        return not re.sub(r"[^a-z0-9]", "", m.group(1).lower()).startswith(acronym)
    return False


def main_cfp_links(html: str, base: str, venue: dict[str, Any]) -> list[str]:
    """Call-for-papers links that name papers and this venue's main track, best first.

    Narrower than :func:`conftrack.categories.find_cfp_links`: a link counts
    only if its text or address says "call for papers" (or contributions,
    submissions) or "CFP", not a bare "calls", and its address does not name
    another track (:func:`other_track_url`).

    Examples:
        >>> main_cfp_links('<a href="/v">Call for Volunteers</a><a href="/cfp">CFP</a>', "https://x.org/", {})
        ['https://x.org/cfp']
    """
    parser = _Anchors()
    parser.feed(html)
    texts: dict[str, list[str]] = {}
    for href, text in parser.links:
        texts.setdefault(urldefrag(urljoin(base, href.strip()))[0], []).append(text)
    out = []
    for url in find_cfp_links(html, base):
        path = urlsplit(url).path + "?" + urlsplit(url).query
        named = any(p.search(x) for p in _CFP_TEXT[:2] for x in texts.get(url, [])) or any(
            p.search(path) for p in _CFP_HREF[:2]
        )
        if named and not other_track_url(url, venue):
            out.append(url)
    return out


def read_pages(
    venue: dict[str, Any], get: Callable[[str], Page | str]
) -> tuple[dict[str, Any], list[tuple[str, str, str]]]:
    """Fetch one venue's call for papers and guidelines page.

    Args:
        venue: The venue record.
        get: A getter from :func:`conftrack.categories.polite_getter`.

    Returns:
        ``(record, pages)``: the record holds ``page``, ``cfp_url``,
        ``guide_url``, ``status`` and ``pages`` (each URL's fetch status);
        ``pages`` lists ``(role, url, visible_text)`` for every page read,
        role ``cfp``, ``guide`` or ``page``. The text is for the caller to
        read, never to store.
    """
    rec: dict[str, Any] = {"page": None, "cfp_url": None, "guide_url": None, "status": None, "pages": {}}
    texts: list[tuple[str, str, str]] = []

    def fetch(url: str) -> Page | str:
        page = get(url)
        rec["pages"][url] = page if isinstance(page, str) else "ok"
        return page

    cfp_url = known_cfp(venue)
    rejected = bool(cfp_url and other_track_url(cfp_url, venue))
    if rejected:
        cfp_url = None
    cfp: Page | str
    if cfp_url:
        rec["page"] = cfp_url
        cfp = fetch(cfp_url)
        if isinstance(cfp, str):
            rec["status"] = f"cfp-{cfp}"
            return rec, texts
    else:
        page_url = _page_url(venue)
        rec["page"] = page_url
        if not page_url:
            rec["status"] = "other-track" if rejected else "no-link"
            return rec, texts
        page = fetch(page_url)
        if isinstance(page, str):
            rec["status"] = "other-track" if rejected else page
            return rec, texts
        links = main_cfp_links(page.text, page.final_url or page_url, venue)
        if not links:
            rec["status"] = "other-track" if rejected else "no-cfp"
            if rec["status"] == "no-cfp":
                texts.append(("page", page_url, visible_text(page.text)))
            return rec, texts
        cfp_url = links[0]
        cfp = fetch(cfp_url)
        if isinstance(cfp, str):
            rec["status"] = f"cfp-{cfp}"
            return rec, texts
    rec["cfp_url"], rec["status"] = cfp_url, "ok"
    texts.append(("cfp", cfp_url, visible_text(cfp.text)))
    for guide_url in find_guideline_links(cfp.text, cfp.final_url or cfp_url)[:1]:
        if guide_url.rstrip("/") == cfp_url.rstrip("/"):
            continue
        guide = fetch(guide_url)
        if not isinstance(guide, str):
            rec["guide_url"] = guide_url
            texts.append(("guide", guide_url, visible_text(guide.text)))
    return rec, texts


def combine(pages: list[tuple[str, str, str]]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Run the rules on each page and merge: a fact both pages give must agree.

    Args:
        pages: ``(role, url, visible_text)`` as from :func:`read_pages`.

    Returns:
        ``({fact: {value, source_url, page, offset}}, conflicts)``, where
        ``page`` is the role of the page the value was read on, and
        ``conflicts`` lists facts the pages disagree on (left unknown).
    """
    facts: dict[str, dict[str, Any]] = {}
    conflicts: list[str] = []
    per_page = [(role, url, extract_from_text(text)) for role, url, text in pages]
    for fact in SUBMISSION_FACTS:
        hits = [(role, url, found[fact]) for role, url, found in per_page if fact in found]
        if not hits:
            continue
        if len({f.value for _, _, f in hits}) > 1:
            conflicts.append(fact)
            continue
        role, url, f = hits[0]
        facts[fact] = {"value": f.value, "source_url": url, "page": role, "offset": f.offset}
    return facts, conflicts


def extract_facts(
    venues: list[dict[str, Any]], fetch: Fetcher, workers: int = 1, delay: float = 0.0
) -> dict[str, dict[str, Any]]:
    """Propose submission facts for every venue with an edition.

    Status per venue: ``ok`` (call for papers read), ``no-cfp`` (no
    call-for-papers link; facts come from the edition page itself and are for
    review only), ``other-track`` (the only call found is for a workshop, a
    journal track or a co-located event; nothing read), ``no-edition`` or
    ``no-link`` (nothing to read), or a fetch
    failure: ``disallowed``, ``unreachable`` or ``http-error``, prefixed
    ``cfp-`` when it was the call for papers that failed.

    Venues are grouped by the host of their first page. Each host's
    ``robots.txt`` is read once, its requests run one at a time ``delay``
    seconds apart, and up to ``workers`` hosts run in parallel.

    Args:
        venues: Venue records.
        fetch: A :data:`conftrack.linkcheck.Fetcher`.
        workers: Hosts read in parallel.
        delay: Seconds between two requests in one host's queue.

    Returns:
        ``{venue_id: {year, page, cfp_url, guide_url, status, pages, facts,
        conflicts}}`` sorted by id. ``facts`` maps a fact to ``{value,
        source_url, page, offset}``; no page text is returned.
    """
    jobs: dict[str, list[dict[str, Any]]] = {}
    results: list[tuple[str, dict[str, Any]]] = []
    for v in sorted(venues, key=lambda v: v["id"]):
        ed = target_edition(v)
        first = known_cfp(v) or _page_url(v)
        if ed is None or not first:
            status = "no-edition" if ed is None else "no-link"
            results.append((v["id"], _record(v, ed, {"status": status, "pages": {}}, {}, [])))
            continue
        jobs.setdefault(urlsplit(first).netloc.lower(), []).append(v)

    def run_host(items: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
        robots: dict[str, RobotFileParser | None] = {}
        get = polite_getter(fetch, robots, delay)
        out = []
        for v in items:
            rec, pages = read_pages(v, get)
            facts, conflicts = combine(pages)
            out.append((v["id"], _record(v, target_edition(v), rec, facts, conflicts)))
        return out

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for chunk in pool.map(run_host, [jobs[h] for h in sorted(jobs)]):
            results.extend(chunk)
    return dict(sorted(results))


def _record(
    venue: dict[str, Any], ed: dict[str, Any] | None, rec: dict[str, Any], facts: dict[str, Any], conflicts: list[str]
) -> dict[str, Any]:
    return {
        "year": ed["year"] if ed else None,
        "page": rec.get("page"),
        "cfp_url": rec.get("cfp_url"),
        "guide_url": rec.get("guide_url"),
        "status": rec["status"],
        "pages": rec.get("pages", {}),
        "facts": facts,
        "conflicts": conflicts,
    }


# --- applying ---

PERSON_BASES = ("hand", "model-approved")
"""Bases a person stands behind; the rules never replace them."""


def write_fact(
    ed: dict[str, Any], fact: str, value: Any, source_url: str, verified: str, basis: str
) -> str:
    """Set one fact on an edition, keeping ``verified`` when nothing else changed.

    Only the four contracted keys are written, whatever else the caller holds,
    so no evidence or locator text can reach a venue file.

    Args:
        ed: The edition (modified in place).
        fact: One of :data:`conftrack.schema.SUBMISSION_FACTS`.
        value: The normalised value.
        source_url: The page it was read on.
        verified: ``YYYY-MM-DD``, used only when the fact is new or changed.
        basis: ``rules``, ``model-approved`` or ``hand``.

    Returns:
        ``"written"`` or ``"unchanged"``.
    """
    sub = ed.get("submission") or {}
    old = sub.get(fact)
    if old and old["value"] == value and old["source_url"] == source_url and old["basis"] == basis:
        return "unchanged"
    sub[fact] = {"value": value, "source_url": source_url, "verified": verified, "basis": basis}
    ed["submission"] = {k: sub[k] for k in SUBMISSION_FACTS if k in sub}
    return "written"


def _check_date(applied_on: str) -> None:
    try:
        date.fromisoformat(applied_on)
    except ValueError:
        raise ValueError(f"apply date {applied_on!r} is not YYYY-MM-DD") from None


def apply_facts(
    venues: list[dict[str, Any]], proposals: dict[str, dict[str, Any]], applied_on: str
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Write rule proposals into the editions they were read for.

    Only proposals with status ``ok`` are applied. A fact a person entered or
    approved (``basis: hand`` or ``model-approved``) is never replaced.

    A rules fact the rules no longer find is withdrawn (made unknown, never
    "no"), but only when the page it was read from was read again in this run
    (``cfp_url`` or ``guide_url``, status ``ok``). Without this, a fixed rule
    could never take back what the old rule wrote; the precision check of
    2026-12-14 found 31 article charges the fixed rules no longer give. A page
    that failed to load, or a fact from a page not read this run, is kept.

    Args:
        venues: Venue records (not modified).
        proposals: Output of :func:`extract_facts`, possibly edited.
        applied_on: ``YYYY-MM-DD``, written as ``verified`` on new or changed
            facts.

    Returns:
        The updated venues, and a report with keys ``written``,
        ``unchanged``, ``kept_person`` and ``withdrawn`` (``venue/fact``
        entries), and
        ``skipped`` and ``no_edition`` (venue ids).

    Raises:
        ValueError: On a bad date or a value of the wrong type. Nothing is
            written in that case.
    """
    _check_date(applied_on)
    for vid, p in sorted(proposals.items()):
        for fact, f in (p.get("facts") or {}).items():
            try:
                check_fact_value(fact, f.get("value"))
            except ValueError as e:
                raise ValueError(f"{vid}: {e}") from None

    report: dict[str, list[str]] = {
        "written": [], "unchanged": [], "kept_person": [], "withdrawn": [], "skipped": [], "no_edition": []
    }
    out = []
    for v in venues:
        p = proposals.get(v["id"])
        if p is None:
            out.append(v)
            continue
        v = copy.deepcopy(v)
        out.append(v)
        if p.get("status") != "ok":
            report["skipped"].append(v["id"])
            continue
        ed = next((e for e in v.get("editions") or [] if e["year"] == p.get("year")), None)
        if ed is None:
            report["no_edition"].append(v["id"])
            continue
        for fact in SUBMISSION_FACTS:
            f = (p.get("facts") or {}).get(fact)
            if f is None:
                continue
            key = f"{v['id']}/{fact}"
            old = (ed.get("submission") or {}).get(fact)
            if old and old.get("basis") in PERSON_BASES:
                report["kept_person"].append(key)
                continue
            report[write_fact(ed, fact, f["value"], f["source_url"], applied_on, "rules")].append(key)
        read = {u for u in (p.get("cfp_url"), p.get("guide_url")) if u}
        sub = ed.get("submission") or {}
        for fact in SUBMISSION_FACTS:
            old = sub.get(fact)
            if fact in (p.get("facts") or {}) or not old or old.get("basis") != "rules":
                continue
            if old.get("source_url") in read:
                del sub[fact]
                report["withdrawn"].append(f"{v['id']}/{fact}")
        if "submission" in ed and not ed["submission"]:
            del ed["submission"]
    return out, report


# --- review sheet ---

REVIEW_COLUMNS = ["id", "acronym", "name", "rank", "year", "status", *SUBMISSION_FACTS, "conflicts", "evidence", "cfp_url", "guide_url", "page"]


def _cell(value: Any) -> str:
    if value is True:
        return "yes"
    if value is False:
        return "no"
    return "" if value is None else str(value)


def review_rows(venues: list[dict[str, Any]], found: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """One review row per venue, best-ranked first.

    Args:
        venues: Venue records, for acronym, name and rank.
        found: Output of :func:`extract_facts`.

    Returns:
        Rows keyed by :data:`REVIEW_COLUMNS`, for venues with a page to
        read (not ``no-edition`` or ``no-link``). A fact's cell is its value
        (``yes``/``no`` for booleans), empty when unknown. ``evidence`` reads
        like ``"page_limit: guide@1234; double_blind: cfp@56"``: the page and
        the character offset in its visible text. No page text is included.
    """
    rows = []
    for v in venues:
        f = found.get(v["id"])
        if f is None or f["status"] in ("no-edition", "no-link"):
            continue
        facts = f.get("facts") or {}
        row = {
            "id": v["id"],
            "acronym": v.get("acronym") or "",
            "name": v["name"],
            "rank": _core_rank(v).get("value", ""),
            "year": _cell(f.get("year")),
            "status": f["status"],
            "conflicts": "; ".join(f.get("conflicts") or []),
            "evidence": "; ".join(f"{k}: {x.get('page', '')}@{x.get('offset', '')}" for k, x in facts.items()),
            "cfp_url": f.get("cfp_url") or "",
            "guide_url": f.get("guide_url") or "",
            "page": f.get("page") or "",
        }
        row |= {k: _cell(facts[k]["value"]) if k in facts else "" for k in SUBMISSION_FACTS}
        rows.append(row)
    return sorted(rows, key=lambda r: (_TIER.get(r["rank"], 9), r["acronym"].lower(), r["id"]))


def write_review(path: Path, rows: list[dict[str, str]]) -> None:
    """Write review rows as UTF-8 CSV with a header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def coverage(found: dict[str, dict[str, Any]]) -> dict[str, int]:
    """How many ``ok`` venues each fact was found for, plus ``ok`` itself.

    Examples:
        >>> coverage({"a": {"status": "ok", "facts": {"rebuttal": {}}}})["rebuttal"]
        1
    """
    ok = [f for f in found.values() if f.get("status") == "ok"]
    out = {"ok": len(ok)}
    for fact in SUBMISSION_FACTS:
        out[fact] = sum(1 for f in ok if fact in (f.get("facts") or {}))
    return out


# --- the site ---


def published_submission(venue: dict[str, Any], today: str | None) -> dict[str, Any] | None:
    """The submission facts the site shows for a venue: ``{fact: value}``.

    They come from the edition whose deadline is next (on or after
    ``today``), if it has facts; else from the latest edition with facts.

    Args:
        venue: A validated venue record.
        today: ``YYYY-MM-DD``, the build date. ``None``, or a string that is
            not a date, skips the next-deadline choice.

    Returns:
        ``{fact: value}`` in fact order, or ``None`` when no edition has a
        fact.

    Examples:
        >>> f = {"source_url": "https://x.org", "verified": "2026-12-12", "basis": "rules"}
        >>> published_submission({"editions": [{"year": 2026, "submission": {"rebuttal": {"value": True, **f}}}]}, "2026-12-12")
        {'rebuttal': True}
    """
    try:
        day = date.fromisoformat(today or "")
    except ValueError:
        day = None
    eds = venue.get("editions") or []
    upcoming = [
        (min(dues), e["year"], e)
        for e in eds
        if day
        and (dues := [d["due"][:10] for d in e.get("deadlines") or [] if date.fromisoformat(d["due"][:10]) >= day])
    ]
    chosen = min(upcoming, key=lambda t: (t[0], t[1]))[2] if upcoming else None
    if not (chosen and chosen.get("submission")):
        with_facts = [e for e in eds if e.get("submission")]
        chosen = max(with_facts, key=lambda e: e["year"]) if with_facts else None
    if not chosen:
        return None
    sub = chosen["submission"]
    return {k: sub[k]["value"] for k in SUBMISSION_FACTS if k in sub}
