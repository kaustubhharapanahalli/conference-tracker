"""Keep CONTRIBUTING.md and the GitHub templates from rotting (card #19).

The worked example in CONTRIBUTING.md must pass the same checks a pull request
does, and every issue form must ask for a source link.
"""

import copy
import re
from pathlib import Path

import pytest
import yaml

from conftrack.schema import validate_collection
from conftrack.sourcecheck import check_sources
from conftrack.taxonomy import load_taxonomy

ROOT = Path(__file__).resolve().parents[2]
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
FORMS = ROOT / ".github" / "ISSUE_TEMPLATE"
FENCE = re.compile(r"^```yaml\n(.*?)^```", re.S | re.M)


def yaml_blocks():
    return [yaml.safe_load(b) for b in FENCE.findall(CONTRIBUTING.read_text(encoding="utf-8"))]


def example_venues():
    return [b for b in yaml_blocks() if isinstance(b, dict) and "id" in b]


def test_contributing_has_a_worked_venue_example():
    assert len(example_venues()) >= 1


def test_worked_example_passes_validation():
    validate_collection(example_venues(), load_taxonomy(ROOT / "data" / "taxonomy.yaml"))


def test_worked_example_passes_the_source_check_as_a_new_file():
    head = {f"{v['id']}.yaml": v for v in example_venues()}
    assert check_sources({}, head) == []


def test_worked_example_does_not_reuse_a_real_venue_id():
    existing = {p.stem for p in (ROOT / "data" / "venues").glob("*.yaml")}
    assert not existing & {v["id"] for v in example_venues()}


def test_contributing_names_the_commands_ci_runs():
    text = CONTRIBUTING.read_text(encoding="utf-8")
    for cmd in (
        "uv sync",
        "uv run pytest -q",
        "node --test tests/js/*.test.mjs",
        "uv run conftrack validate data/venues",
        "uv run conftrack check-sources data/venues --base-ref",
    ):
        assert cmd in text, cmd


def test_contributing_states_the_data_and_code_licenses():
    text = CONTRIBUTING.read_text(encoding="utf-8")
    assert "CC BY-SA 3.0" in text and "MIT" in text


@pytest.mark.parametrize("form", ["add-venue.yml", "update-deadline.yml"])
def test_issue_form_requires_a_source_link(form):
    doc = yaml.safe_load((FORMS / form).read_text(encoding="utf-8"))
    assert doc["name"] and doc["description"] and doc["body"]
    fields = {b.get("id"): b for b in doc["body"] if b["type"] != "markdown"}
    assert all(b.get("id") for b in doc["body"] if b["type"] != "markdown"), "every field needs an id"
    source = fields["source_url"]
    assert source["type"] == "input" and source["validations"]["required"] is True


def test_issue_template_config_parses():
    doc = yaml.safe_load((FORMS / "config.yml").read_text(encoding="utf-8"))
    assert doc["blank_issues_enabled"] is False


def test_pull_request_template_has_the_checklist():
    text = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    boxes = re.findall(r"^- \[ \] ", text, re.M)
    assert len(boxes) >= 4
    assert "source_url" in text and "verified" in text and "CORE" in text


def apply_update_snippet(venue, snippet):
    """Merge the 'Update a deadline' snippet into the example's edition of the same year."""
    out = copy.deepcopy(venue)
    edition = next(e for e in out["editions"] if e["year"] == snippet["year"])
    edition.update({k: v for k, v in snippet.items() if k != "deadlines"})
    for d in snippet["deadlines"]:
        i = next(i for i, old in enumerate(edition["deadlines"]) if old["kind"] == d["kind"])
        edition["deadlines"][i] = d
    return out


def update_snippet():
    snippets = [b for b in yaml_blocks() if isinstance(b, list) and b and "year" in b[0]]
    assert len(snippets) == 1
    return snippets[0][0]


def test_update_snippet_passes_the_source_check_against_the_example():
    venue = example_venues()[0]
    after = apply_update_snippet(venue, update_snippet())
    assert after != venue
    validate_collection([after])
    assert check_sources({"x.yaml": venue}, {"x.yaml": after}) == []


def test_update_snippet_without_reverifying_fails_the_source_check():
    venue = example_venues()[0]
    snippet = update_snippet()
    snippet["verified"] = next(e for e in venue["editions"] if e["year"] == snippet["year"])["verified"]
    after = apply_update_snippet(venue, snippet)
    problems = check_sources({f"{venue['id']}.yaml": venue}, {f"{venue['id']}.yaml": after})
    assert [p.rule for p in problems] == ["stale-verified"]
    # The sample output in CONTRIBUTING.md is this very problem, word for word.
    sample = re.search(r"^```text\n(.*?)\n```", CONTRIBUTING.read_text(encoding="utf-8"), re.S | re.M).group(1)
    assert sample == f"data/venues/{problems[0]}"
