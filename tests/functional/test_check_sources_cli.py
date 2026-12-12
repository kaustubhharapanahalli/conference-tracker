"""Functional tests for ``conftrack check-sources`` on two fixture trees (card #19)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from conftrack.cli import main

pytestmark = pytest.mark.functional
FIXTURES = Path(__file__).resolve().parents[2] / "tests/fixtures/check_sources"
BASE, PR = FIXTURES / "base", FIXTURES / "pr"

EXPECTED = [
    "demo-journal.yaml: special_issues[title=Graph Learning]: [missing-source]",
    "demo.yaml: editions[year=2027]/deadlines[kind=paper]: [stale-verified]",
    "demo.yaml: name: [core-owned]",
]


def problem_lines(err: str) -> list[str]:
    return [line.split("] ")[0] + "]" for line in err.splitlines() if "[" in line and ": " in line]


def test_pr_tree_fails_with_one_line_per_problem(capsys):
    assert main(["check-sources", str(PR), "--base-dir", str(BASE)]) == 1
    captured = capsys.readouterr()
    assert problem_lines(captured.err) == [f"{PR}/{line}" for line in EXPECTED]
    assert "3 problems in 2 changed venue files" in captured.err


def test_identical_trees_pass(capsys):
    assert main(["check-sources", str(BASE), "--base-dir", str(BASE)]) == 0
    assert "0 changed venue files" in capsys.readouterr().out


def test_fixed_pr_passes(tmp_path, capsys):
    pr = tmp_path / "venues"
    shutil.copytree(PR, pr)
    demo = (pr / "demo.yaml").read_text()
    demo = demo.replace("name: Demo Conference on Things", "name: Demo Conference")
    demo = demo.replace("  verified: '2026-12-01'\n  deadlines:", "  verified: '2026-12-11'\n  deadlines:")
    (pr / "demo.yaml").write_text(demo)
    journal = (pr / "demo-journal.yaml").read_text()
    journal += "  source_url: https://journal.example.org/si/graphs\n  verified: '2026-12-11'\n"
    (pr / "demo-journal.yaml").write_text(journal)
    assert main(["check-sources", str(pr), "--base-dir", str(BASE)]) == 0
    assert "2 changed venue files, no problems" in capsys.readouterr().out


def test_output_is_deterministic(capsys):
    main(["check-sources", str(PR), "--base-dir", str(BASE)])
    first = capsys.readouterr()
    main(["check-sources", str(PR), "--base-dir", str(BASE)])
    assert capsys.readouterr() == first


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_base_ref_reads_the_base_from_git(tmp_path, capsys):
    repo = tmp_path / "repo"
    venues = repo / "data" / "venues"
    shutil.copytree(BASE, venues)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    shutil.rmtree(venues)
    shutil.copytree(PR, venues)
    assert main(["check-sources", str(venues), "--base-ref", "HEAD"]) == 1
    assert problem_lines(capsys.readouterr().err) == [f"{venues}/{line}" for line in EXPECTED]


def test_base_ref_without_the_directory_treats_every_file_as_new(tmp_path, capsys):
    repo = tmp_path / "repo"
    (repo / "README").parent.mkdir(parents=True)
    (repo / "README").write_text("x\n")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    venues = repo / "data" / "venues"
    shutil.copytree(PR, venues)
    assert main(["check-sources", str(venues), "--base-ref", "HEAD"]) == 1
    err = capsys.readouterr().err
    assert "special_issues[title=Graph Learning]: [missing-source]" in err
    assert "demo.yaml: core: [core-owned]" in err  # CORE data added by hand


# --- guards ---------------------------------------------------------------------------


def test_unknown_ref_is_an_error_not_a_pass(tmp_path, capsys):
    repo = tmp_path / "repo"
    shutil.copytree(BASE, repo)
    git(repo, "init", "-q")
    assert main(["check-sources", str(repo), "--base-ref", "no-such-ref"]) == 1
    assert "error:" in capsys.readouterr().err


def test_unknown_ref_for_a_subdirectory_is_an_error_not_an_empty_base(tmp_path, capsys):
    """Guard: a mistyped ref must not make every file look new (or every check pass)."""
    repo = tmp_path / "repo"
    venues = repo / "data" / "venues"
    shutil.copytree(BASE, venues)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    assert main(["check-sources", str(venues), "--base-ref", "origin/no-such-branch"]) == 1
    err = capsys.readouterr().err
    assert "unknown revision" in err and "[" not in err


def test_missing_base_dir_is_an_error_not_a_pass(tmp_path, capsys):
    assert main(["check-sources", str(PR), "--base-dir", str(tmp_path / "nope")]) == 1
    assert "not a directory" in capsys.readouterr().err


def test_unreadable_yaml_is_an_error(tmp_path, capsys):
    pr = tmp_path / "venues"
    shutil.copytree(PR, pr)
    (pr / "broken.yaml").write_text("id: [unclosed\n")
    assert main(["check-sources", str(pr), "--base-dir", str(BASE)]) == 1
    assert "broken.yaml: not valid YAML" in capsys.readouterr().err


@pytest.mark.parametrize("extra", [[], ["--base-dir", str(BASE), "--base-ref", "HEAD"]])
def test_exactly_one_base_is_required(extra):
    with pytest.raises(SystemExit) as e:
        main(["check-sources", str(PR), *extra])
    assert e.value.code == 2
