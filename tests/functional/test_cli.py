"""Functional tests for the command-line entry point."""

from pathlib import Path

import pytest

from conftrack.cli import main

pytestmark = pytest.mark.functional
FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/core_sample.csv"


def test_import_then_validate(tmp_path, capsys):
    assert main(["import-core", str(FIXTURE), str(tmp_path)]) == 0
    assert "created 10" in capsys.readouterr().out
    assert main(["validate", str(tmp_path)]) == 0


def test_validate_fails_on_invalid_venue(tmp_path, capsys):
    (tmp_path / "x.yaml").write_text("id: x\nname: X\ntype: symposium\n")
    assert main(["validate", str(tmp_path)]) == 1
    assert "symposium" in capsys.readouterr().err


def test_build_site_writes_json(tmp_path):
    import json

    venues = tmp_path / "venues"
    main(["import-core", str(FIXTURE), str(venues)])
    out = tmp_path / "site-data" / "venues.json"
    assert main(["build-site", str(venues), str(out), "--generated", "2026-11-19"]) == 0
    data = json.loads(out.read_text())
    assert data["count"] == 10 and data["generated"] == "2026-11-19"
    assert "portal" in data["attribution"]["core"]
    assert all("flag_yes_no" not in v.get("core", {}) for v in data["venues"])


def test_build_site_refuses_invalid_data(tmp_path):
    """Guard: the site is never built from data that fails validation."""
    (tmp_path / "x.yaml").write_text("id: x\nname: X\ntype: symposium\n")
    out = tmp_path / "venues.json"
    assert main(["build-site", str(tmp_path), str(out)]) == 1
    assert not out.exists()
