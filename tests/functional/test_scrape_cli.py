"""Functional test: import-core -> scrape -> validate -> build-site (card #18).

The network is replaced by canned pages: the invented ccf-deadlines fixture
(ESPD: a 2026 edition, paper deadline 2025-11-14 AoE, nothing for 2027), the
invented WikiCFP pages under ``tests/fixtures/wikicfp/`` (ESPD 2027: abstract
2027-01-15, paper 2027-01-22, notification 2027-04-02), and a venue call for
papers. WikiCFP's clock is a fake one, so the five-second gap is measured
without waiting for it.
"""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from conftrack import cli, wikicfp
from conftrack.cli import main
from conftrack.deadlines import CCF_BLOB
from conftrack.linkcheck import Page
from conftrack.wikicfp import BASE, event_url, search_url

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional
CFP = "https://espd2026.example.org/cfp"
EVENT = event_url(900027)


class FakeTime:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.now += s


@pytest.fixture
def net(monkeypatch):
    """Canned pages for every host; records each request with the fake time it was made at."""
    clock = FakeTime()
    monkeypatch.setattr(wikicfp, "time", clock)
    pages = {
        "https://espd2026.example.org/robots.txt": Page(404, "", ""),
        CFP: Page(200, CFP, "<h2>Important dates</h2><p>Paper submission: November 14th, 2025 (AoE)</p>"),
        f"{BASE}/robots.txt": Page(200, f"{BASE}/robots.txt", (FIX / "wikicfp/robots.txt").read_text()),
        search_url("ESPD"): Page(200, search_url("ESPD"), (FIX / "wikicfp/search_espd.html").read_text()),
        EVENT: Page(200, EVENT, (FIX / "wikicfp/event_espd2027.html").read_text()),
    }
    calls: list[tuple[str, float]] = []

    def fetch(url):
        calls.append((url, clock.now))
        if url not in pages:
            return Page(404, url, "")
        return pages[url]

    monkeypatch.setattr(cli, "http_fetcher", lambda: fetch)
    return pages, calls


@pytest.fixture
def venues(tmp_path):
    d = tmp_path / "data/venues"
    d.mkdir(parents=True)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(d)]) == 0
    p = d / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [
        {"year": 2026, "url": "https://espd2026.example.org/", "source_url": f"{CCF_BLOB}/conference/AI/espd.yml", "verified": "2026-12-01"}
    ]
    v["categories"] = [{"node": "systems", "source_url": CFP, "verified": "2026-12-01", "basis": "cfp-topics"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    return d


def editions(venues: Path) -> dict:
    return {e["year"]: e for e in yaml.safe_load((venues / "espd.yaml").read_text())["editions"]}


def scrape(venues: Path, report: Path, *extra: str) -> int:
    return main(["scrape", str(venues), str(FIX / "ccfddl"), "--today", "2026-12-10", "--report", str(report), "--delay", "0", *extra])


def test_scrape_refreshes_checks_and_fills_from_wikicfp(venues, net, tmp_path, capsys):
    _, calls = net
    report = tmp_path / "report.md"
    assert scrape(venues, report) == 0

    eds = editions(venues)
    # ccf-deadlines date, then found on the venue's call for papers.
    assert eds[2026]["deadlines"] == [
        {"kind": "paper", "due": "2025-11-14T23:59:59-12:00", "timezone_label": "AoE", "source_url": CFP, "verified": "2026-12-10"}
    ]
    # The 2027 estimate is replaced by WikiCFP's dates, each citing the event page.
    d27 = eds[2027]["deadlines"]
    assert [(d["kind"], d["due"]) for d in d27] == [
        ("abstract", "2027-01-15T23:59:59-12:00"),
        ("paper", "2027-01-22T23:59:59-12:00"),
        ("notification", "2027-04-02T23:59:59-12:00"),
    ]
    assert all(d["basis"] == "wikicfp" and d["source_url"] == EVENT and not d.get("estimated") for d in d27)

    # The report names each change and its source.
    text = report.read_text()
    assert EVENT in text and CFP in text and f"{CCF_BLOB}/conference/AI/espd.yml" in text
    assert "CC BY-SA 3.0" in text
    assert "wrote 1 venues" in capsys.readouterr().out

    # Rate limit held across the whole run, robots.txt included.
    wiki = [at for url, at in calls if url.startswith(BASE)]
    assert len(wiki) == 3 and all(b - a >= 5 for a, b in zip(wiki, wiki[1:]))

    out = tmp_path / "venues.json"
    assert main(["validate", str(venues)]) == 0
    assert main(["build-site", str(venues), str(out), "--generated", "2026-12-10"]) == 0
    built = {v["id"]: v for v in json.loads(out.read_text())["venues"]}
    assert [e["year"] for e in built["espd"]["editions"]] == [2026, 2027]


def test_scrape_is_deterministic_and_a_second_run_changes_nothing(venues, net, tmp_path, capsys):
    other = tmp_path / "copy"
    shutil.copytree(venues, other)
    assert scrape(venues, tmp_path / "a.md") == 0
    assert scrape(other, tmp_path / "b.md") == 0
    assert (tmp_path / "a.md").read_text() == (tmp_path / "b.md").read_text()
    assert {p.name: p.read_text() for p in venues.iterdir()} == {p.name: p.read_text() for p in other.iterdir()}

    before = {p.name: p.read_text() for p in venues.iterdir()}
    capsys.readouterr()
    assert main(["scrape", str(venues), str(FIX / "ccfddl"), "--today", "2026-12-17", "--report", str(tmp_path / "c.md"), "--delay", "0"]) == 0
    assert {p.name: p.read_text() for p in venues.iterdir()} == before
    assert "wrote 0 venues" in capsys.readouterr().out
    assert "No venue file changed." in (tmp_path / "c.md").read_text()


def test_guard_scrape_never_overwrites_a_date_found_on_the_venue_page(venues, net, tmp_path):
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    own = {"kind": "paper", "due": "2027-01-23T23:59:59-12:00", "timezone_label": "AoE", "source_url": "https://espd2027.example.org/cfp", "verified": "2026-12-01"}
    v["editions"].append({"year": 2027, "source_url": v["editions"][0]["source_url"], "verified": "2026-12-01", "deadlines": [own]})
    p.write_text(yaml.safe_dump(v, sort_keys=False))

    report = tmp_path / "r.md"
    assert scrape(venues, report) == 0
    d27 = editions(venues)[2027]["deadlines"]
    assert own in d27
    assert [d["kind"] for d in d27 if d.get("basis") == "wikicfp"] == ["abstract", "notification"]
    assert "2027-01-22T23:59:59-12:00" in report.read_text()  # the disagreement is shown, not applied


def test_guard_scrape_respects_a_robots_disallow(venues, net, tmp_path):
    pages, calls = net
    pages[f"{BASE}/robots.txt"] = Page(200, f"{BASE}/robots.txt", (FIX / "wikicfp/robots_disallow.txt").read_text())
    assert scrape(venues, tmp_path / "r.md") == 0
    assert [u for u, _ in calls if u.startswith(BASE)] == [f"{BASE}/robots.txt"]
    assert all(d.get("estimated") for d in editions(venues)[2027]["deadlines"])
    assert "disallowed" in (tmp_path / "r.md").read_text()


def test_guard_scrape_refuses_a_wikicfp_interval_under_five_seconds(venues, net, tmp_path, capsys):
    before = (venues / "espd.yaml").read_text()
    assert scrape(venues, tmp_path / "r.md", "--wikicfp-interval", "2") == 1
    assert "5" in capsys.readouterr().err
    assert (venues / "espd.yaml").read_text() == before


def test_guard_scrape_refuses_an_unknown_venue_id(venues, net, tmp_path, capsys):
    before = (venues / "espd.yaml").read_text()
    assert scrape(venues, tmp_path / "r.md", "--only", "espd,nosuch") == 1
    assert "nosuch" in capsys.readouterr().err
    assert (venues / "espd.yaml").read_text() == before


def test_a_venue_wikicfp_does_not_list_is_reported_not_found(venues, net, tmp_path):
    pages, _ = net
    pages[search_url("ESPD")] = Page(200, search_url("ESPD"), "<html><table></table></html>")
    assert scrape(venues, tmp_path / "r.md") == 0
    assert all(d.get("estimated") for d in editions(venues)[2027]["deadlines"])
    assert "not-found" in (tmp_path / "r.md").read_text()
