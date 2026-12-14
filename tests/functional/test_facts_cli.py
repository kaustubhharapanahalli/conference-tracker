"""Functional test: import -> (offline) extract-facts -> apply-facts -> validate -> build-site (card #24).

The network is replaced by canned pages; everything else runs through the CLI
on the invented CORE fixture.
"""

import csv
import json
from pathlib import Path

import pytest
import yaml

from conftrack import cli
from conftrack.cli import main
from conftrack.linkcheck import Page

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional

CFP = "https://espd.example.org/2027/cfp"
GUIDE = "https://espd.example.org/2027/submission-guidelines"
PAGES = {
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    "https://espd.example.org/2027/": Page(200, "https://espd.example.org/2027/", '<a href="cfp">Call for Papers</a>'),
    CFP: Page(
        200,
        CFP,
        "<h2>Call for Papers</h2><p>Reviewing is <b>double-blind</b>, with an author response period.</p>"
        '<p>See the <a href="submission-guidelines">submission guidelines</a>.</p>',
    ),
    GUIDE: Page(
        200,
        GUIDE,
        "<p>Papers must not exceed 11 pages, excluding references, in the ACM sigconf template.</p>"
        "<p>Papers must not be concurrently submitted to another venue.</p>",
    ),
}
WORDING = ["excluding", "double-blind", "concurrently", "sigconf", "Reviewing", "author response"]


def fetch(url):
    if url not in PAGES:
        raise OSError("unreachable")
    return PAGES[url]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    data = tmp_path / "data"
    venues = data / "venues"
    venues.mkdir(parents=True)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [
        {
            "year": 2027,
            "url": "https://espd.example.org/2027/",
            "source_url": "https://espd.example.org/2027/",
            "verified": "2026-12-10",
            "deadlines": [{"kind": "paper", "due": "2027-03-01T23:59:00-12:00"}],
        }
    ]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    monkeypatch.setattr(cli, "http_fetcher", lambda: fetch)
    return data


def test_extract_apply_validate_build(repo, capsys):
    venues = repo / "venues"
    assert main(["extract-facts", str(venues), "--delay", "0"]) == 0
    out, review = repo / "work" / "fact-proposals.yaml", repo / "work" / "fact-review.csv"
    doc = yaml.safe_load(out.read_text())
    f = doc["venues"]["espd"]
    assert f["status"] == "ok" and f["cfp_url"] == CFP and f["guide_url"] == GUIDE
    assert {k: x["value"] for k, x in f["facts"].items()} == {
        "page_limit": 11,
        "references_excluded": True,
        "template": "acm",
        "double_blind": True,
        "rebuttal": True,
        "dual_submission_allowed": False,
    }
    printed = capsys.readouterr().out
    assert "page_limit 1/1" in printed  # coverage per fact is reported

    [row] = [r for r in csv.DictReader(review.open()) if r["id"] == "espd"]
    assert row["page_limit"] == "11" and row["preprints_allowed"] == ""
    for word in WORDING:  # no page text is kept, even locally
        assert word not in out.read_text() and word not in review.read_text()

    assert main(["apply-facts", str(venues), "--date", "2026-12-12"]) == 0
    v = yaml.safe_load((venues / "espd.yaml").read_text())
    sub = v["editions"][0]["submission"]
    assert sub["page_limit"] == {"value": 11, "source_url": GUIDE, "verified": "2026-12-12", "basis": "rules"}
    assert sub["double_blind"] == {"value": True, "source_url": CFP, "verified": "2026-12-12", "basis": "rules"}
    assert "preprints_allowed" not in sub  # unknown stays absent
    text = (venues / "espd.yaml").read_text()
    for word in WORDING:
        assert word not in text

    before = text
    assert main(["apply-facts", str(venues), "--date", "2027-02-01"]) == 0
    assert (venues / "espd.yaml").read_text() == before  # idempotent; verified kept

    assert main(["validate", str(venues)]) == 0
    site = repo / "site" / "venues.json"
    assert main(["build-site", str(venues), str(site), "--generated", "2026-12-12"]) == 0
    [espd] = [x for x in json.loads(site.read_text())["venues"] if x["id"] == "espd"]
    assert espd["submission"] == {
        "page_limit": 11,
        "references_excluded": True,
        "template": "acm",
        "double_blind": True,
        "rebuttal": True,
        "dual_submission_allowed": False,
    }


def test_apply_keeps_a_hand_fact(repo):
    venues = repo / "venues"
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    hand = {"value": 12, "source_url": "https://espd.example.org/2027/", "verified": "2026-11-01", "basis": "hand"}
    v["editions"][0]["submission"] = {"page_limit": hand}
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    assert main(["extract-facts", str(venues), "--delay", "0"]) == 0
    assert main(["apply-facts", str(venues), "--date", "2026-12-12"]) == 0
    v = yaml.safe_load(p.read_text())
    assert v["editions"][0]["submission"]["page_limit"] == hand
    assert v["editions"][0]["submission"]["double_blind"]["basis"] == "rules"


def test_extract_is_deterministic(repo):
    venues = repo / "venues"
    a, b = repo / "a.yaml", repo / "b.yaml"
    assert main(["extract-facts", str(venues), "--delay", "0", "--out", str(a), "--review", str(repo / "a.csv")]) == 0
    assert main(["extract-facts", str(venues), "--delay", "0", "--out", str(b), "--review", str(repo / "b.csv")]) == 0
    assert a.read_text() == b.read_text()
    assert (repo / "a.csv").read_text() == (repo / "b.csv").read_text()
