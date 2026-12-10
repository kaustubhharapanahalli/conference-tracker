"""Functional tests: CORE CSV -> venue YAML files -> validated collection (cards #3, #4)."""

import shutil
from collections import Counter
from pathlib import Path

import pytest
import yaml

from conftrack.core_import import CoreImportError, group_counts, import_core
from conftrack.schema import validate_collection
from conftrack.store import load_venues

pytestmark = pytest.mark.functional

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/core_sample.csv"
REAL = ROOT / "data/sources/core/exports/core-all.csv"


def tree(d: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(d.glob("*.yaml"))}


def test_fixture_imports_to_valid_collection(tmp_path):
    report = import_core(FIXTURE, tmp_path)
    assert len(report.created) == 10 and not report.updated and not report.orphaned
    venues = load_venues(tmp_path)
    validate_collection(venues)
    ids = {v["id"] for v in venues}
    assert {"espd", "ecco", "edam-core90003", "edam-core90004", "edw-r", "ex-visforum"} <= ids
    assert "example-conference-on-flow-control-measurement-and" in ids


def test_import_is_deterministic(tmp_path):
    """Same CSV, two fresh directories -> byte-identical files."""
    a, b = tmp_path / "a", tmp_path / "b"
    import_core(FIXTURE, a)
    import_core(FIXTURE, b)
    assert tree(a) == tree(b)


def test_reimport_is_a_no_op(tmp_path):
    import_core(FIXTURE, tmp_path)
    before = tree(tmp_path)
    report = import_core(FIXTURE, tmp_path)
    assert len(report.unchanged) == 10 and not report.created and not report.updated
    assert tree(tmp_path) == before


def test_reimport_keeps_hand_added_fields(tmp_path):
    """Deadlines, categories and non-CORE ranks added by hand survive a re-import."""
    import_core(FIXTURE, tmp_path)
    p = tmp_path / "espd.yaml"
    v = yaml.safe_load(p.read_text())
    v["categories"] = [{"node": "computer-architecture", "source_url": "https://x.org/cfp", "verified": "2026-12-10", "basis": "hand"}]
    v["ranks"].append({"system": "ccf", "value": "A", "source": "test"})
    v["editions"] = [
        {
            "year": 2027,
            "deadlines": [{"kind": "paper", "due": "2027-04-10T23:59:00-12:00"}],
            "source_url": "https://example.org/cfp",
            "verified": "2026-11-19",
        }
    ]
    p.write_text(yaml.safe_dump(v, sort_keys=False))
    import_core(FIXTURE, tmp_path)
    after = yaml.safe_load(p.read_text())
    assert after["categories"] == v["categories"]
    assert after["editions"] == v["editions"]
    assert [r["system"] for r in after["ranks"]] == ["core", "ccf"]


def test_reimport_updates_changed_rank_and_keeps_file_id(tmp_path):
    import_core(FIXTURE, tmp_path)
    changed = tmp_path / "changed.csv"
    changed.write_text(FIXTURE.read_text().replace("ECCO,ICORE2026,A,", "ECCO,ICORE2026,A*,"))
    report = import_core(changed, tmp_path)
    assert report.updated == ["ecco"]
    assert yaml.safe_load((tmp_path / "ecco.yaml").read_text())["ranks"][0]["value"] == "A*"


def test_venue_dropped_from_csv_is_reported_not_deleted(tmp_path):
    import_core(FIXTURE, tmp_path)
    shrunk = tmp_path.parent / "shrunk.csv"
    shrunk.write_text("".join(l for l in FIXTURE.read_text().splitlines(True) if not l.startswith("90002,")))
    report = import_core(shrunk, tmp_path)
    assert report.orphaned == ["ecco"]
    assert (tmp_path / "ecco.yaml").exists()


def test_bad_csv_leaves_directory_untouched(tmp_path):
    """Guard: validation happens before any write."""
    import_core(FIXTURE, tmp_path)
    before = tree(tmp_path)
    bad = tmp_path.parent / "bad.csv"
    bad.write_text(FIXTURE.read_text() + "9999,Bad,BAD,ICORE2026,A+,Yes,4606,,\n")
    with pytest.raises(CoreImportError):
        import_core(bad, tmp_path)
    assert tree(tmp_path) == before


def test_id_clash_with_non_core_venue_raises(tmp_path):
    """Guard: a hand-added venue that owns an id is never overwritten."""
    (tmp_path / "espd.yaml").write_text("id: espd\nname: Hand-added\ntype: journal\n")
    with pytest.raises(CoreImportError, match="espd"):
        import_core(FIXTURE, tmp_path)


@pytest.mark.skipif(not REAL.exists(), reason="real CORE export not present")
def test_real_core_export(tmp_path):
    """The full export: counts measured from data/sources/core/exports/core-all.csv on 2026-11-19."""
    report = import_core(REAL, tmp_path)
    assert len(report.created) == 2264
    venues = load_venues(tmp_path)
    validate_collection(venues)
    counts = group_counts(venues)
    assert sum(counts["ICORE2026"].values()) == 987
    assert {k: counts["ICORE2026"][k] for k in ("A*", "A", "B", "C")} == {"A*": 62, "A": 108, "B": 249, "C": 381}
    current = Counter(r["current"] for v in venues for r in v["ranks"])
    assert current == {True: 987, False: 1277}
