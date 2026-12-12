"""Read deadlines from WikiCFP and fill the gaps ccf-deadlines leaves (card #18).

WikiCFP (http://www.wikicfp.com) is a wiki of calls for papers. Its content is
licensed CC BY-SA 3.0, and its terms ask crawlers for at most one request every
five seconds (see ``docs/adr/0001-data-sources-and-licensing.md`` and
``docs/data-sources/wikicfp.md``). This module

1. finds a venue's edition on WikiCFP: a search for the acronym, then the
   event whose title is exactly ``<ACRONYM> <YEAR>`` and whose name matches
   the venue's (:class:`WikiCFP`);
2. reads the abstract, submission and notification dates from that event's
   page (:func:`parse_event`);
3. writes them into the venue's upcoming edition only where a date is missing
   or merely estimated (:func:`fill_from_wikicfp`). A date found on the venue's
   own page, or copied from ccf-deadlines, is never replaced.

WikiCFP gives a date without a time or zone, so each one becomes 23:59:59
Anywhere on Earth (``-12:00``), the latest moment that date exists anywhere,
labelled ``AoE (assumed)``. Each written deadline carries the event page as its
``source_url`` and ``basis: wikicfp``, so it is never read as a date found on
the venue's own page.

Every request, ``robots.txt`` included, goes through :class:`Throttle`, which
refuses a gap under five seconds; a longer ``Crawl-delay`` in ``robots.txt``
wins. Only dates and the event page's address are kept; no page text is
copied.
"""

from __future__ import annotations

import copy
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote_plus

from conftrack.linkcheck import USER_AGENT, Fetcher, Page, _robots
from conftrack.sites import acronym_key, name_similarity

BASE = "http://www.wikicfp.com"
"""WikiCFP's address. The site is served over plain HTTP."""

MIN_INTERVAL = 5.0
"""Seconds between two requests to WikiCFP: the most its terms allow."""

TIME_OF_DAY = "23:59:59"
OFFSET = "-12:00"
TIMEZONE_LABEL = "AoE (assumed)"
"""``timezone_label`` of a WikiCFP date: the zone is our assumption, not WikiCFP's."""

NAME_MATCH = 0.75
"""Least :func:`conftrack.sites.name_similarity` for a WikiCFP event to count as the venue."""

#: Event-page row headings, and the deadline kind each one becomes.
LABELS = {
    "Abstract Registration Due": "abstract",
    "Submission Deadline": "paper",
    "Notification Due": "notification",
}
KINDS = tuple(LABELS.values())

_EVENT_HREF = re.compile(r"event\.showcfp\?eventid=(\d+)")
_ISO_DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_TITLE = re.compile(r"^(.*?)\s*(\d{4})$")


def search_url(acronym: str) -> str:
    """WikiCFP's search for an acronym, over this year and later ones.

    ``year=f`` is the "this year and later" choice of WikiCFP's search form.

    Examples:
        >>> search_url("S&P")
        'http://www.wikicfp.com/cfp/servlet/tool.search?q=S%26P&year=f'
    """
    return f"{BASE}/cfp/servlet/tool.search?q={quote_plus(acronym)}&year=f"


def event_url(eventid: int) -> str:
    """The canonical address of a WikiCFP event page, as the page itself names it.

    Examples:
        >>> event_url(42)
        'http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=42'
    """
    return f"{BASE}/cfp/servlet/event.showcfp?eventid={eventid}"


def wikicfp_due(day: date) -> str:
    """A WikiCFP date as a deadline: the end of that day, Anywhere on Earth.

    Examples:
        >>> wikicfp_due(date(2027, 1, 22))
        '2027-01-22T23:59:59-12:00'
    """
    return f"{day.isoformat()}T{TIME_OF_DAY}{OFFSET}"


# --- parsing --------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    """One event in a WikiCFP search result."""

    eventid: int
    title: str
    name: str


@dataclass(frozen=True)
class Event:
    """What an event page says: title (``ICML 2026``), full name, series name, and dates by kind.

    ``skipped`` names each deadline row whose value was not a date (``TBD``).
    """

    url: str
    title: str
    name: str
    series: str
    dates: dict[str, date]
    skipped: tuple[str, ...] = ()


def _text(s: str) -> str:
    return " ".join(s.split())


class _SearchParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hits: list[Hit] = []
        self._id: int | None = None
        self._title: list[str] | None = None
        self._pending: tuple[int, str] | None = None
        self._name: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "a" and (m := _EVENT_HREF.search(a.get("href") or "")):
            self._id, self._title = int(m.group(1)), []
        elif tag == "td" and self._pending and a.get("colspan") == "3":
            self._name = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._title is not None:
            self._pending = (self._id or 0, _text("".join(self._title)))
            self._title = None
        elif tag == "td" and self._name is not None and self._pending:
            self.hits.append(Hit(self._pending[0], self._pending[1], _text("".join(self._name))))
            self._pending, self._name = None, None

    def handle_data(self, data: str) -> None:
        if self._title is not None:
            self._title.append(data)
        elif self._name is not None:
            self._name.append(data)


def parse_search(html: str) -> list[Hit]:
    """The events listed on a WikiCFP search result page, in page order.

    Examples:
        >>> page = ('<tr><td><a href="/cfp/servlet/event.showcfp?eventid=7&amp;copyownerid=1">XYZ 2027</a></td>'
        ...         '<td colspan="3">Example Meeting on XYZ</td></tr>')
        >>> parse_search(page)
        [Hit(eventid=7, title='XYZ 2027', name='Example Meeting on XYZ')]
    """
    p = _SearchParser()
    p.feed(html)
    return p.hits


class _EventParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.rows: list[tuple[str, str | None, str]] = []
        self.series = ""
        self._th: list[str] | None = None
        self._label: str | None = None
        self._td: list[str] | None = None
        self._iso: str | None = None
        self._series: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        prop, content = a.get("property"), a.get("content")
        if prop and content is not None and prop in ("dc:title", "dc:description", "dc:identifier"):
            self.meta.setdefault(prop, content)
        if tag == "th":
            self._th, self._label = [], None
        elif tag == "td" and self._label is not None:
            self._td, self._iso = [], None
        elif tag == "span" and self._td is not None and prop == "v:startDate":
            self._iso = content
        elif tag == "a" and "/cfp/program" in (a.get("href") or ""):
            self._series = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "th" and self._th is not None:
            self._label, self._th = _text("".join(self._th)), None
        elif tag == "td" and self._td is not None:
            self.rows.append((self._label or "", self._iso, _text("".join(self._td))))
            self._td, self._label = None, None
        elif tag == "a" and self._series is not None:
            self.series = self.series or _text("".join(self._series))
            self._series = None

    def handle_data(self, data: str) -> None:
        for buf in (self._th, self._td, self._series):
            if buf is not None:
                buf.append(data)


def _day(iso: str | None, shown: str) -> date | None:
    if iso and (m := _ISO_DAY.match(iso)):
        try:
            return date.fromisoformat(m.group(1))
        except ValueError:
            pass
    try:
        return datetime.strptime(shown, "%b %d, %Y").date()
    except ValueError:
        return None


def parse_event(html: str, url: str) -> Event:
    """Read the title, names and deadline dates of a WikiCFP event page.

    A date comes from the row's machine-readable ``v:startDate`` value, else
    from its visible text (``Jan 22, 2027``). A row with neither (``TBD``) is
    named in ``skipped``. Rows other than the three in :data:`LABELS` are
    ignored.

    Args:
        html: The event page.
        url: Its address, kept as :attr:`Event.url`.

    Examples:
        >>> page = ('<span property="dc:title" content="XYZ 2027"></span>'
        ...         '<table><tr><th>Submission Deadline</th><td>Jan 22, 2027</td></tr>'
        ...         '<tr><th>Notification Due</th><td>TBD</td></tr></table>')
        >>> ev = parse_event(page, "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=7")
        >>> ev.dates, ev.skipped
        ({'paper': datetime.date(2027, 1, 22)}, ('Notification Due',))
    """
    p = _EventParser()
    p.feed(html)
    dates: dict[str, date] = {}
    skipped: list[str] = []
    for label, iso, shown in p.rows:
        if label not in LABELS:
            continue
        day = _day(iso, shown)
        if day is None:
            skipped.append(label)
        else:
            dates.setdefault(LABELS[label], day)
    return Event(
        url=url,
        title=_text(p.meta.get("dc:title", "")),
        name=_text(p.meta.get("dc:description", "")),
        series=p.series,
        dates=dates,
        skipped=tuple(skipped),
    )


# --- fetching --------------------------------------------------------------------


class Throttle:
    """A fetcher that leaves at least ``interval`` seconds between two requests.

    Args:
        fetch: The fetcher to wrap.
        interval: Seconds between requests; never under :data:`MIN_INTERVAL`.

    Raises:
        ValueError: If ``interval`` is under :data:`MIN_INTERVAL`.

    Examples:
        >>> Throttle(lambda url: None, interval=1)
        Traceback (most recent call last):
        ...
        ValueError: WikiCFP asks for at most one request every 5 seconds; 1 is too short
    """

    def __init__(self, fetch: Fetcher, interval: float = MIN_INTERVAL) -> None:
        if interval < MIN_INTERVAL:
            raise ValueError(f"WikiCFP asks for at most one request every {MIN_INTERVAL:g} seconds; {interval:g} is too short")
        self._fetch = fetch
        self.interval = float(interval)
        self._last: float | None = None

    def __call__(self, url: str) -> Page:
        if self._last is not None:
            wait = self._last + self.interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        try:
            return self._fetch(url)
        finally:
            self._last = time.monotonic()


@dataclass(frozen=True)
class Lookup:
    """The outcome of looking a venue's edition up on WikiCFP.

    ``status`` is ``found``, ``not-found`` (no event titled ``<ACRONYM>
    <YEAR>``), ``ambiguous`` (several, none clearly the venue),
    ``name-mismatch`` (the event's name is another venue's), ``disallowed``
    (by ``robots.txt``), ``http-error`` or ``unreachable``. ``dates`` are
    ``(kind, date)`` pairs in :data:`KINDS` order; ``skipped`` names rows
    whose value was not a date.
    """

    status: str
    url: str | None = None
    dates: tuple[tuple[str, date], ...] = ()
    skipped: tuple[str, ...] = ()


def _title_matches(title: str, acronym: str, year: int) -> bool:
    m = _TITLE.match(title.strip())
    return bool(m) and int(m.group(2)) == year and acronym_key(m.group(1)) == acronym_key(acronym)


class WikiCFP:
    """Looks venues up on WikiCFP, one request at a time, as its terms and ``robots.txt`` ask.

    Args:
        fetch: A :data:`conftrack.linkcheck.Fetcher` (sends :data:`USER_AGENT`).
        interval: Seconds between requests; see :class:`Throttle`.

    Examples:
        >>> WikiCFP(lambda url: None, interval=4)
        Traceback (most recent call last):
        ...
        ValueError: WikiCFP asks for at most one request every 5 seconds; 4 is too short
    """

    def __init__(self, fetch: Fetcher, interval: float = MIN_INTERVAL) -> None:
        self._get = Throttle(fetch, interval)
        self._rules: Any = None
        self._read_rules = False
        self._searches: dict[str, list[Hit]] = {}

    def _allowed(self, url: str) -> bool:
        if not self._read_rules:
            self._read_rules = True
            self._rules = _robots(BASE + "/", self._get)
            if self._rules is not None:
                delay = self._rules.crawl_delay(USER_AGENT)
                if delay:
                    self._get.interval = max(self._get.interval, float(delay))
        return self._rules is None or self._rules.can_fetch(USER_AGENT, url)

    def _read(self, url: str) -> tuple[str, str | None]:
        if not self._allowed(url):
            return "disallowed", None
        try:
            page = self._get(url)
        except OSError:
            return "unreachable", None
        if page.status >= 400:
            return "http-error", None
        return "ok", page.text

    def lookup(self, acronym: str, name: str, year: int) -> Lookup:
        """Find ``<acronym> <year>`` on WikiCFP and read its dates.

        Args:
            acronym: The venue's acronym; matched by :func:`conftrack.sites.acronym_key`.
            name: The venue's full name; the event's name or its series' name
                must reach :data:`NAME_MATCH`.
            year: The edition's year, as in the event title.

        Returns:
            A :class:`Lookup`. Failures are statuses, never exceptions.

        Examples:
            >>> site = WikiCFP(lambda url: Page(200, url, "User-agent: *\\nDisallow: /\\n"))
            >>> site.lookup("XYZ", "Example Meeting on XYZ", 2027).status
            'disallowed'
        """
        if acronym not in self._searches:
            status, text = self._read(search_url(acronym))
            if text is None:
                return Lookup(status)
            self._searches[acronym] = parse_search(text)
        hits = {h.eventid: h for h in self._searches[acronym] if _title_matches(h.title, acronym, year)}
        if not hits:
            return Lookup("not-found")
        if len(hits) > 1:
            scored = sorted(((name_similarity(name, h.name), h.eventid) for h in hits.values()), reverse=True)
            if scored[0][0] < NAME_MATCH or scored[0][0] == scored[1][0]:
                return Lookup("ambiguous")
            hits = {scored[0][1]: hits[scored[0][1]]}
        (eventid,) = hits
        url = event_url(eventid)
        status, text = self._read(url)
        if text is None:
            return Lookup(status, url)
        ev = parse_event(text, url)
        if ev.title and not _title_matches(ev.title, acronym, year):
            return Lookup("not-found", url)
        if max(name_similarity(name, ev.name), name_similarity(name, ev.series)) < NAME_MATCH:
            return Lookup("name-mismatch", url)
        return Lookup("found", url, tuple((k, ev.dates[k]) for k in KINDS if k in ev.dates), ev.skipped)


# --- filling venues ----------------------------------------------------------------


def _upcoming(v: dict[str, Any], today: date) -> dict[str, Any] | None:
    eds = [e for e in v.get("editions") or [] if e["year"] >= today.year]
    return max(eds, key=lambda e: e["year"]) if eds else None


def _wants(ed: dict[str, Any]) -> bool:
    """Whether any looked-up kind is missing, estimated or already from WikiCFP (to refresh)."""
    dl = ed.get("deadlines") or []
    for kind in KINDS:
        own = [d for d in dl if d["kind"] == kind]
        if not own or any(d.get("estimated") or d.get("basis") == "wikicfp" for d in own):
            return True
    return False


def fill_from_wikicfp(
    venues: Iterable[dict[str, Any]], lookup: Callable[[str, str, int], Lookup], today: date
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fill each venue's upcoming edition from WikiCFP where a date is missing or estimated.

    The upcoming edition is the venue's newest, if its year is this year or
    later. It is looked up only if one of abstract, paper or notification is
    missing, estimated, or came from WikiCFP before. Then, per kind:

    - missing: WikiCFP's date is added;
    - estimated: WikiCFP's date replaces it;
    - from WikiCFP: replaced only if WikiCFP now says otherwise;
    - found on the venue's own page, or from ccf-deadlines: kept. If WikiCFP
      disagrees, the disagreement is reported under ``kept``;
    - several rounds of that kind (``label`` s): left alone, reported under
      ``several_rounds``.

    Args:
        venues: Venue records; not modified.
        lookup: ``(acronym, name, year) -> Lookup``, e.g. :meth:`WikiCFP.lookup`.
        today: Picks the upcoming edition, and is written as ``verified``.

    Returns:
        ``(updated, report)``: changed venues only, sorted by id; and for each
        venue looked up, ``{year, status, url, filled, kept, several_rounds,
        skipped}``.

    Examples:
        >>> v = {"id": "xyz", "name": "Example Meeting on XYZ", "acronym": "XYZ",
        ...      "editions": [{"year": 2027, "source_url": "https://x.example.org/", "verified": "2026-12-01"}]}
        >>> found = Lookup("found", event_url(7), (("paper", date(2027, 1, 22)),))
        >>> updated, report = fill_from_wikicfp([v], lambda *a: found, date(2026, 12, 10))
        >>> updated[0]["editions"][0]["deadlines"][0]["due"], report["xyz"]["filled"]
        ('2027-01-22T23:59:59-12:00', ['paper'])
    """
    updated: list[dict[str, Any]] = []
    report: dict[str, dict[str, Any]] = {}
    for v in sorted(venues, key=lambda v: v["id"]):
        ed = _upcoming(v, today)
        if ed is None or not _wants(ed):
            continue
        entry: dict[str, Any] = {"year": ed["year"], "status": "", "url": None, "filled": [], "kept": [], "several_rounds": [], "skipped": []}
        report[v["id"]] = entry
        if not v.get("acronym"):
            entry["status"] = "no-acronym"
            continue
        got = lookup(v["acronym"], v["name"], ed["year"])
        entry.update(status=got.status, url=got.url, skipped=list(got.skipped))
        if got.status != "found":
            continue
        new = copy.deepcopy(v)
        ned = next(e for e in new["editions"] if e["year"] == ed["year"])
        dl = ned.setdefault("deadlines", [])
        for kind, day in got.dates:
            fresh = {"kind": kind, "due": wikicfp_due(day), "timezone_label": TIMEZONE_LABEL,
                     "source_url": got.url, "verified": today.isoformat(), "basis": "wikicfp"}  # fmt: skip
            own = [i for i, d in enumerate(dl) if d["kind"] == kind]
            if len(own) > 1:
                entry["several_rounds"].append(kind)
                continue
            if not own:
                dl.append(fresh)
                entry["filled"].append(kind)
                continue
            old = dl[own[0]]
            if old.get("estimated") or (
                old.get("basis") == "wikicfp" and (old["due"], old["source_url"]) != (fresh["due"], fresh["source_url"])
            ):
                dl[own[0]] = fresh
                entry["filled"].append(kind)
            elif old.get("basis") != "wikicfp" and old["due"] != fresh["due"]:
                source = old.get("source_url") or ned["source_url"]
                entry["kept"].append({"kind": kind, "kept": old["due"], "wikicfp": fresh["due"], "source_url": source})
        dl.sort(key=lambda d: datetime.fromisoformat(d["due"]))
        if new != v:
            updated.append(new)
    return updated, report
