"""Functional test: extract-facts -> suggest-facts (mocked model) -> review-facts -> validate (card #25).

The network and the model are both stand-ins: no live API call is made.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from conftrack import cli
from conftrack.cli import main
from conftrack.linkcheck import Page

FIX = Path(__file__).resolve().parents[1] / "fixtures"
pytestmark = pytest.mark.functional

CFP = "https://espd.example.org/2027/cfp"
PAGES = {
    "https://espd.example.org/robots.txt": Page(404, "", ""),
    "https://espd.example.org/2027/": Page(200, "https://espd.example.org/2027/", '<a href="cfp">Call for Papers</a>'),
    CFP: Page(200, CFP, "<h2>Formatting</h2><p>Reviewing is double-blind. Use the eight-page IEEE layout.</p>"),
}
LOCATOR = "Formatting"


def fetch(url):
    if url not in PAGES:
        raise OSError("unreachable")
    return PAGES[url]


class FakeClient:
    def __init__(self):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        asked = kw["output_config"]["format"]["schema"]["properties"]
        answers = {f: {"found": False, "value": False, "page_url": CFP, "locator": ""} for f in asked}
        answers["page_limit"] = {"found": True, "value": 8, "page_url": CFP, "locator": LOCATOR}
        answers["template"] = {"found": True, "value": "ieee", "page_url": CFP, "locator": LOCATOR}
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(answers))])


@pytest.fixture
def repo(tmp_path, monkeypatch):
    data = tmp_path / "data"
    venues = data / "venues"
    venues.mkdir(parents=True)
    assert main(["import-core", str(FIX / "core_sample.csv"), str(venues)]) == 0
    p = venues / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["editions"] = [{"year": 2027, "url": "https://espd.example.org/2027/", "source_url": "https://espd.example.org/2027/", "verified": "2026-12-10"}]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    monkeypatch.setattr(cli, "http_fetcher", lambda: fetch)
    client = FakeClient()
    monkeypatch.setattr(cli, "make_client", lambda: client)
    assert main(["extract-facts", str(venues), "--delay", "0"]) == 0
    assert main(["apply-facts", str(venues), "--date", "2026-12-12"]) == 0
    return SimpleNamespace(data=data, venues=venues, client=client, root=tmp_path)


def _sub(repo):
    return yaml.safe_load((repo.venues / "espd.yaml").read_text())["editions"][0].get("submission") or {}


def test_suggest_then_approve_from_a_file(repo):
    assert _sub(repo) == {"double_blind": {"value": True, "source_url": CFP, "verified": "2026-12-12", "basis": "rules"}}
    assert main(["suggest-facts", str(repo.venues), "--limit", "5", "--delay", "0"]) == 0
    [call] = repo.client.calls
    assert call["model"] == "claude-opus-5-5"
    assert "double_blind" not in call["output_config"]["format"]["schema"]["properties"]

    sfile = repo.data / "work" / "fact-suggestions.yaml"
    doc = yaml.safe_load(sfile.read_text())
    assert {s["id"]: s["status"] for s in doc["suggestions"]} == {"espd-2027-page_limit": "pending", "espd-2027-template": "pending"}
    assert _sub(repo).keys() == {"double_blind"}  # nothing written yet

    approve = repo.root / "approve.txt"
    approve.write_text("espd-2027-page_limit\n")
    assert main(["review-facts", str(repo.venues), "--approve-file", str(approve), "--date", "2026-12-13"]) == 0
    sub = _sub(repo)
    assert sub["page_limit"] == {"value": 8, "source_url": CFP, "verified": "2026-12-13", "basis": "model-approved"}
    assert "template" not in sub  # still pending, so not written
    assert sub["double_blind"]["basis"] == "rules"
    assert LOCATOR not in (repo.venues / "espd.yaml").read_text()
    doc = yaml.safe_load(sfile.read_text())
    assert {s["id"]: s["status"] for s in doc["suggestions"]} == {"espd-2027-page_limit": "approved", "espd-2027-template": "pending"}
    assert "espd-2027-page_limit" in (repo.root / "local" / "ledger.md").read_text()
    assert main(["validate", str(repo.venues)]) == 0

    # A second run asks nothing already suggested.
    assert main(["suggest-facts", str(repo.venues), "--limit", "5", "--delay", "0"]) == 0
    assert "page_limit" not in repo.client.calls[-1]["output_config"]["format"]["schema"]["properties"]


def test_interactive_review(repo, monkeypatch, capsys):
    assert main(["suggest-facts", str(repo.venues), "--delay", "0"]) == 0
    answers = iter(["r", "a"])  # page_limit rejected, template approved
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert main(["review-facts", str(repo.venues), "--date", "2026-12-13"]) == 0
    shown = capsys.readouterr().out
    assert CFP in shown and LOCATOR in shown
    sub = _sub(repo)
    assert "page_limit" not in sub and sub["template"]["basis"] == "model-approved"


def test_suggest_fails_clearly_without_a_key(repo, monkeypatch, capsys):
    from conftrack.suggest import make_client

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(cli, "make_client", make_client)
    assert main(["suggest-facts", str(repo.venues), "--delay", "0"]) == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
    assert not (repo.data / "work" / "fact-suggestions.yaml").exists()
