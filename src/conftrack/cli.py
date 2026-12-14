"""Command-line entry point: ``uv run conftrack <command>``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import json
from datetime import date

import yaml

from conftrack.build import build_site_data
from conftrack.ics import build_feeds, write_feeds
from conftrack.categories import apply_categories, extract_categories, review_rows, write_review
from conftrack import facts as facts_mod
from conftrack.suggest import DEFAULT_MODEL, apply_suggestions, approve_ids, make_client, review_interactive, suggest_facts
from conftrack.history import seed_history
from conftrack.deadlines import apply_checks, check_deadlines, seed_deadlines
from conftrack.catalog import add_links, catalog_rows, read_catalog, write_catalog
from conftrack.core_import import CURRENT_EDITION, import_core
from conftrack.linkcheck import apply_links, check_candidates, http_fetcher
from conftrack.schema import validate_collection
from conftrack.sourcecheck import check_sources, load_ref, load_tree
from conftrack.scrape import render_report, scrape
from conftrack.sites import candidates_document, find_sites, load_ccfddl, load_wikidata
from conftrack.store import load_venues, write_venue
from conftrack.taxonomy import load_taxonomy
from conftrack.themes import apply_themes, extract_themes, load_themes
from conftrack.themes import review_rows as theme_review_rows
from conftrack.themes import write_review as write_theme_review
from conftrack.wikicfp import MIN_INTERVAL, WikiCFP


def ccf_commit(root: Path) -> str | None:
    """The commit and commit date of a ccf-deadlines git checkout, or ``None`` if it is not one.

    Examples:
        >>> ccf_commit(Path("/no/such/checkout")) is None
        True
    """
    if not (root / ".git").exists():
        return None
    import subprocess

    r = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H %cI"], capture_output=True, text=True)
    return r.stdout.strip() or None if r.returncode == 0 else None


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    p = argparse.ArgumentParser(prog="conftrack", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    imp = sub.add_parser("import-core", help="import the CORE CSV export into venue YAML files")
    imp.add_argument("csv", type=Path)
    imp.add_argument("venues_dir", type=Path)
    imp.add_argument("--current-edition", default=CURRENT_EDITION)

    val = sub.add_parser("validate", help="validate every venue file in a directory")
    val.add_argument("venues_dir", type=Path)
    val.add_argument("--taxonomy", type=Path, help="defaults to taxonomy.yaml beside the venues directory, if present")
    val.add_argument("--themes", type=Path, help="defaults to themes.yaml beside the venues directory, if present")

    bld = sub.add_parser("build-site", help="validate venues and write the site's JSON data file")
    bld.add_argument("venues_dir", type=Path)
    bld.add_argument("out", type=Path)
    bld.add_argument("--generated", default=None, help="build date; defaults to today")
    bld.add_argument("--taxonomy", type=Path, help="defaults to taxonomy.yaml beside the venues directory, if present")
    bld.add_argument("--themes", type=Path, help="defaults to themes.yaml beside the venues directory, if present")
    bld.add_argument("--linked-only", action="store_true", help="publish only venues with a website link")

    fs = sub.add_parser("find-sites", help="match venues to website candidates from ccf-deadlines and Wikidata")
    fs.add_argument("venues_dir", type=Path)
    fs.add_argument("--ccfddl", type=Path, required=True, help="a checkout of github.com/ccfddl/ccf-deadlines")
    fs.add_argument("--wikidata", type=Path, required=True, help="SPARQL JSON result of the conference-series query")
    fs.add_argument("--out", type=Path, required=True, help="review file to write (YAML)")

    ck = sub.add_parser("check-links", help="check strong website candidates over the network (respects robots.txt)")
    ck.add_argument("venues_dir", type=Path)
    ck.add_argument("candidates", type=Path, help="output of find-sites")
    ck.add_argument("--out", type=Path, required=True, help="check results to write (YAML)")
    ck.add_argument("--workers", type=int, default=8, help="hosts checked in parallel")
    ck.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one host")

    ap = sub.add_parser("apply-links", help="write links that passed the check into venue files")
    ap.add_argument("venues_dir", type=Path)
    ap.add_argument("candidates", type=Path, help="output of find-sites")
    ap.add_argument("checks", type=Path, help="output of check-links")
    ap.add_argument("--reject", type=Path, help="YAML list of {url, reason} reviewed as wrong")

    cat = sub.add_parser("catalog", help="write a CSV of venues without a link, to search and fill in")
    cat.add_argument("venues_dir", type=Path)
    cat.add_argument("--out", type=Path, required=True, help="catalog CSV; links already typed into it are kept")
    cat.add_argument("--candidates", type=Path, help="find-sites output, for hints")
    cat.add_argument("--checks", type=Path, help="check-links output, for hints")

    al = sub.add_parser("add-links", help="write links typed into the catalog CSV into venue files")
    al.add_argument("venues_dir", type=Path)
    al.add_argument("catalog", type=Path)
    al.add_argument("--date", default=None, help="date the links were entered; defaults to today")

    ex = sub.add_parser("extract-categories", help="propose categories from each linked venue's call for papers")
    ex.add_argument("venues_dir", type=Path)
    ex.add_argument("--taxonomy", type=Path, help="defaults to taxonomy.yaml beside the venues directory")
    ex.add_argument("--out", type=Path, required=True, help="proposals to write (YAML)")
    ex.add_argument("--review", type=Path, help="also write a review sheet (CSV)")
    ex.add_argument("--workers", type=int, default=8, help="hosts read in parallel")
    ex.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one host")

    ac = sub.add_parser("apply-categories", help="write proposals read from a call for papers into venue files")
    ac.add_argument("venues_dir", type=Path)
    ac.add_argument("proposals", type=Path, help="output of extract-categories, after review")
    ac.add_argument("--taxonomy", type=Path, help="defaults to taxonomy.yaml beside the venues directory")
    ac.add_argument("--date", default=None, help="date written as verified; defaults to the extraction date")

    et = sub.add_parser("extract-themes", help="propose cross-cutting themes from each linked venue's call for papers")
    et.add_argument("venues_dir", type=Path)
    et.add_argument("--taxonomy", type=Path, help="defaults to taxonomy.yaml beside the venues directory")
    et.add_argument("--themes", type=Path, help="defaults to themes.yaml beside the venues directory")
    et.add_argument("--out", type=Path, required=True, help="proposals to write (YAML)")
    et.add_argument("--review", type=Path, help="also write a review sheet (CSV)")
    et.add_argument("--workers", type=int, default=8, help="hosts read in parallel")
    et.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one host")

    at = sub.add_parser("apply-themes", help="write theme proposals into venue files")
    at.add_argument("venues_dir", type=Path)
    at.add_argument("proposals", type=Path, help="output of extract-themes, after review")
    at.add_argument("--taxonomy", type=Path, help="defaults to taxonomy.yaml beside the venues directory")
    at.add_argument("--themes", type=Path, help="defaults to themes.yaml beside the venues directory")
    at.add_argument("--date", default=None, help="date written as verified; defaults to the extraction date")

    sd = sub.add_parser("seed-deadlines", help="copy deadlines from a ccf-deadlines checkout into venues linked from it")
    sd.add_argument("venues_dir", type=Path)
    sd.add_argument("ccf_root", type=Path, help="checkout of github.com/ccfddl/ccf-deadlines")
    sd.add_argument("--today", default=None, help="date written as verified (default: today)")

    sh = sub.add_parser("seed-history", help="add past editions, locations and acceptance counts from a ccf-deadlines checkout")
    sh.add_argument("venues_dir", type=Path)
    sh.add_argument("ccf_root", type=Path, help="checkout of github.com/ccfddl/ccf-deadlines")
    sh.add_argument("--today", default=None, help="date written as verified (default: today)")

    cd = sub.add_parser("check-deadlines", help="look for each seeded deadline on the venue's own pages")
    cd.add_argument("venues_dir", type=Path)
    cd.add_argument("--out", type=Path, required=True, help="check results to write (YAML), for review")
    cd.add_argument("--ranks", default="A*,A", help="current CORE ranks to check, comma-separated ('' for all)")
    cd.add_argument("--workers", type=int, default=8, help="hosts read in parallel")
    cd.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one host")

    ad = sub.add_parser("apply-deadline-checks", help="give deadlines found on a venue's page that page as their source")
    ad.add_argument("venues_dir", type=Path)
    ad.add_argument("checks", type=Path, help="output of check-deadlines, after review")
    ad.add_argument("--date", default=None, help="date written as verified; defaults to the check date")

    cs = sub.add_parser("check-sources", help="check a pull request's venue changes against the base: sources, re-verification, CORE fields")
    cs.add_argument("venues_dir", type=Path, help="venue files as changed by the pull request")
    base = cs.add_mutually_exclusive_group(required=True)
    base.add_argument("--base-ref", help="git revision holding the base version of venues_dir (CI uses HEAD^1)")
    base.add_argument("--base-dir", type=Path, help="a directory holding the base version of the venue files")
    sc = sub.add_parser(
        "scrape",
        help="refresh deadlines: seed from ccf-deadlines, check venue pages, fill gaps from WikiCFP; write a report",
    )
    sc.add_argument("venues_dir", type=Path)
    sc.add_argument("ccf_root", type=Path, help="checkout of github.com/ccfddl/ccf-deadlines")
    sc.add_argument("--today", default=None, help="date written as verified (default: today)")
    sc.add_argument("--report", type=Path, help="write the change report (Markdown) here, e.g. for a pull request body")
    sc.add_argument("--ranks", default="A*,A", help="current CORE ranks checked on their pages and on WikiCFP ('' for all)")
    sc.add_argument("--only", default="", help="comma-separated venue ids to refresh (default: all)")
    sc.add_argument("--workers", type=int, default=8, help="venue hosts read in parallel")
    sc.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one venue host")
    sc.add_argument("--wikicfp-interval", type=float, default=MIN_INTERVAL,
                    help=f"seconds between WikiCFP requests (at least {MIN_INTERVAL:g}, as its terms ask)")

    ef = sub.add_parser("extract-facts", help="read submission facts from each linked venue's call for papers, by rules")
    ef.add_argument("venues_dir", type=Path)
    ef.add_argument("--out", type=Path, help="proposals to write (default: data/work/fact-proposals.yaml)")
    ef.add_argument("--review", type=Path, help="review sheet to write (default: data/work/fact-review.csv)")
    ef.add_argument("--workers", type=int, default=8, help="hosts read in parallel")
    ef.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one host")

    af = sub.add_parser("apply-facts", help="write rule-read submission facts into venue files")
    af.add_argument("venues_dir", type=Path)
    af.add_argument("proposals", type=Path, nargs="?", help="output of extract-facts (default: data/work/fact-proposals.yaml)")
    af.add_argument("--date", default=None, help="date written as verified; defaults to the extraction date")

    sf = sub.add_parser("suggest-facts", help="ask a model about facts the rules left unknown (needs ANTHROPIC_API_KEY; billed)")
    sf.add_argument("venues_dir", type=Path)
    sf.add_argument("--proposals", type=Path, help="output of extract-facts (default: data/work/fact-proposals.yaml)")
    sf.add_argument("--out", type=Path, help="suggestions file (default: data/work/fact-suggestions.yaml); earlier ones are kept")
    sf.add_argument("--model", default=DEFAULT_MODEL, help=f"model id (default: {DEFAULT_MODEL})")
    sf.add_argument("--limit", type=int, default=10, help="at most this many venues are sent to the model")
    sf.add_argument("--delay", type=float, default=2.0, help="seconds between page requests")

    rf = sub.add_parser("review-facts", help="approve or reject model suggestions; write the approved ones")
    rf.add_argument("venues_dir", type=Path)
    rf.add_argument("--suggestions", type=Path, help="suggestions file (default: data/work/fact-suggestions.yaml)")
    rf.add_argument("--approve-file", type=Path, help="approve the ids listed in this file (one per line) instead of asking")
    rf.add_argument("--date", default=None, help="date written as verified (default: today)")
    rf.add_argument("--ledger", type=Path, help="approval log (default: local/ledger.md beside data/)")

    args = p.parse_args(argv)

    def work(name: str) -> Path:
        return args.venues_dir.parent / "work" / name

    def dump(path: Path, doc) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")

    def write_changed(venues, updated):
        by_id = {v["id"]: v for v in venues} | {v["id"]: v for v in updated}
        validate_collection(by_id.values(), taxonomy(), theme_ids())
        for v in updated:
            write_venue(args.venues_dir, v)

    def taxonomy(required: bool = False):
        given = getattr(args, "taxonomy", None)
        path = given or args.venues_dir.parent / "taxonomy.yaml"
        if given or required or path.exists():
            return load_taxonomy(path)
        return None

    def themes(required: bool = False):
        given = getattr(args, "themes", None)
        path = given or args.venues_dir.parent / "themes.yaml"
        if given or required or path.exists():
            return load_themes(path, taxonomy())
        return None

    def theme_ids():
        vocab = themes()
        return None if vocab is None else [t.id for t in vocab]

    try:
        if args.command == "import-core":
            r = import_core(args.csv, args.venues_dir, args.current_edition)
            print(
                f"created {len(r.created)}, updated {len(r.updated)}, "
                f"unchanged {len(r.unchanged)}, orphaned {len(r.orphaned)}"
            )
            for vid in r.orphaned:
                print(f"  orphaned (no longer in the CSV, kept): {vid}")
        elif args.command == "validate":
            venues = load_venues(args.venues_dir)
            validate_collection(venues, taxonomy(), theme_ids())
            print(f"{len(venues)} venues valid")
        elif args.command == "build-site":
            venues = load_venues(args.venues_dir)
            tax = taxonomy()
            vocab = themes()
            validate_collection(venues, tax, None if vocab is None else [t.id for t in vocab])
            generated = args.generated or date.today().isoformat()
            data = build_site_data(venues, generated, args.linked_only, tax, vocab)
            feeds = build_feeds(data["venues"], tax, generated)
            data["feeds"] = {
                kind: [Path(p).stem for p in feeds if p.startswith(f"{kind}/")] for kind in ("venues", "areas")
            }
            write_feeds(args.out.parent / "ics", feeds)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"wrote {data['count']} venues to {args.out} and {len(feeds)} calendar feeds to {args.out.parent / 'ics'}")
        elif args.command == "find-sites":
            venues = load_venues(args.venues_dir)
            doc = candidates_document(find_sites(venues, load_ccfddl(args.ccfddl), load_wikidata(args.wikidata)))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
            s = doc["summary"]
            print(f"{s['venues']} venues with candidates: {s['with_strong']} strong, {s['weak_only']} weak only")
        elif args.command == "check-links":
            venues = load_venues(args.venues_dir)
            cands = yaml.safe_load(args.candidates.read_text(encoding="utf-8"))["venues"]
            checks = check_candidates(cands, venues, http_fetcher(), args.workers, args.delay)
            doc = {"checked_on": date.today().isoformat(), "venues": checks}
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
            counts: dict[str, int] = {}
            for rows in checks.values():
                for c in rows:
                    counts[c["status"]] = counts.get(c["status"], 0) + 1
            print(", ".join(f"{k} {counts[k]}" for k in sorted(counts)))
        elif args.command == "apply-links":
            venues = load_venues(args.venues_dir)
            cands = yaml.safe_load(args.candidates.read_text(encoding="utf-8"))["venues"]
            checks = yaml.safe_load(args.checks.read_text(encoding="utf-8"))
            rejected = set()
            if args.reject:
                rejected = {r["url"] for r in yaml.safe_load(args.reject.read_text(encoding="utf-8")) or []}
            updated, report = apply_links(venues, cands, checks["venues"], checks["checked_on"], rejected)
            validate_collection(updated)
            for before, after in zip(venues, updated):
                if before != after:
                    write_venue(args.venues_dir, after)
            print(
                f"homepages added {len(report['homepage_added'])}, editions added {len(report['edition_added'])}, "
                f"re-verified {len(report['reverified'])}, conflicts {len(report['conflicts'])}, "
                f"ambiguous {len(report['ambiguous'])}, failed checks {len(report['failed'])}, "
                f"rejected {len(report['rejected'])}"
            )
            for c in report["conflicts"]:
                print(f"  conflict {c[0]} {c[1]}: kept {c[2]}, found {c[3]}")
        elif args.command == "catalog":
            venues = load_venues(args.venues_dir)

            def section(path):
                return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("venues", {}) if path else {}

            rows = catalog_rows(venues, section(args.candidates), section(args.checks), read_catalog(args.out))
            write_catalog(args.out, rows)
            filled = sum(1 for r in rows if r["url"])
            print(f"wrote {len(rows)} venues without a link to {args.out} ({filled} with a link typed in)")
        elif args.command == "add-links":
            venues = load_venues(args.venues_dir)
            updated, report = add_links(venues, read_catalog(args.catalog), args.date or date.today().isoformat())
            validate_collection(updated)
            for before, after in zip(venues, updated):
                if before != after:
                    write_venue(args.venues_dir, after)
            print(
                f"added {len(report['added'])}, skipped (already linked) {len(report['skipped_has_link'])}, "
                f"unknown ids {len(report['unknown_id'])}"
            )
            for vid in report["unknown_id"]:
                print(f"  unknown id: {vid}")
        elif args.command == "extract-categories":
            venues = load_venues(args.venues_dir)
            tax = taxonomy(required=True)
            found = extract_categories(venues, tax, http_fetcher(), args.workers, args.delay)
            doc = {"extracted_on": date.today().isoformat(), "venues": found}
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
            if args.review:
                write_review(args.review, review_rows(venues, found))
            counts: dict[str, int] = {}
            for r in found.values():
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            print(f"{len(found)} venues: " + ", ".join(f"{k} {counts[k]}" for k in sorted(counts)))
        elif args.command == "apply-categories":
            venues = load_venues(args.venues_dir)
            tax = taxonomy(required=True)
            doc = yaml.safe_load(args.proposals.read_text(encoding="utf-8")) or {}
            when = args.date or str(doc.get("extracted_on") or date.today().isoformat())
            updated, report = apply_categories(venues, doc.get("venues") or {}, tax, when)
            validate_collection(updated, tax)
            for before, after in zip(venues, updated):
                if before != after:
                    write_venue(args.venues_dir, after)
            print(", ".join(f"{k.replace('_', ' ')} {len(v)}" for k, v in report.items()))
        elif args.command == "extract-themes":
            venues = load_venues(args.venues_dir)
            vocab = themes(required=True)
            found = extract_themes(venues, vocab, taxonomy(), http_fetcher(), args.workers, args.delay)
            doc = {"extracted_on": date.today().isoformat(), "venues": found}
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
            if args.review:
                write_theme_review(args.review, theme_review_rows(venues, found))
            counts: dict[str, int] = {}
            for r in found.values():
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            print(f"{len(found)} venues: " + ", ".join(f"{k} {counts[k]}" for k in sorted(counts)))
        elif args.command == "apply-themes":
            venues = load_venues(args.venues_dir)
            vocab = themes(required=True)
            doc = yaml.safe_load(args.proposals.read_text(encoding="utf-8")) or {}
            when = args.date or str(doc.get("extracted_on") or date.today().isoformat())
            updated, report = apply_themes(venues, doc.get("venues") or {}, vocab, when)
            validate_collection(updated, taxonomy(), [t.id for t in vocab])
            for before, after in zip(venues, updated):
                if before != after:
                    write_venue(args.venues_dir, after)
            print(", ".join(f"{k.replace('_', ' ')} {len(v)}" for k, v in report.items()))
        elif args.command == "seed-deadlines":
            venues = load_venues(args.venues_dir)
            today = date.fromisoformat(args.today) if args.today else date.today()
            updated, report = seed_deadlines(venues, args.ccf_root, today)
            write_changed(venues, updated)
            print(f"wrote {len(updated)} venues; " + ", ".join(f"{k.replace('_', ' ')} {len(v)}" for k, v in report.items()))
            for key in ("missing", "no_dates", "dropped"):
                for vid in report[key]:
                    print(f"  {key.replace('_', ' ')}: {vid}")
        elif args.command == "seed-history":
            venues = load_venues(args.venues_dir)
            today = date.fromisoformat(args.today) if args.today else date.today()
            updated, report = seed_history(venues, args.ccf_root, today)
            validate_collection(updated)
            write_changed(venues, updated)
            print(f"wrote {len(updated)} venues; " + ", ".join(f"{k.replace('_', ' ')} {len(v)}" for k, v in report.items()))
            for key in ("no_dates", "bad_timezone", "acceptance_unplaced", "acceptance_unsourced", "acceptance_invalid"):
                for item in report[key]:
                    print(f"  {key.replace('_', ' ')}: {item}")
        elif args.command == "check-deadlines":
            venues = load_venues(args.venues_dir)
            ranks = {r for r in args.ranks.split(",") if r}
            if ranks:
                venues = [
                    v for v in venues
                    if any(r.get("system") == "core" and r.get("current") and r.get("value") in ranks for r in v.get("ranks") or [])
                ]
            found = check_deadlines(venues, http_fetcher(), args.workers, args.delay)
            doc = {"checked_on": date.today().isoformat(), "venues": found}
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
            counts: dict[str, int] = {}
            for r in found.values():
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            print(f"{len(found)} venues: " + ", ".join(f"{k} {counts[k]}" for k in sorted(counts)))
        elif args.command == "apply-deadline-checks":
            venues = load_venues(args.venues_dir)
            doc = yaml.safe_load(args.checks.read_text(encoding="utf-8")) or {}
            when = args.date or str(doc.get("checked_on") or date.today().isoformat())
            updated, report = apply_checks(venues, doc.get("venues") or {}, when)
            write_changed(venues, updated)
            print(", ".join(f"{k} {len(v)}" for k, v in report.items()))
        elif args.command == "check-sources":
            before = load_ref(args.base_ref, args.venues_dir) if args.base_ref else load_tree(args.base_dir)
            after = load_tree(args.venues_dir)
            changed = sum(1 for name in set(before) | set(after) if before.get(name) != after.get(name))
            problems = check_sources(before, after)
            for prob in problems:
                print(f"{args.venues_dir}/{prob}", file=sys.stderr)
            if problems:
                print(f"{len(problems)} problems in {changed} changed venue files; see CONTRIBUTING.md", file=sys.stderr)
                return 1
            print(f"{changed} changed venue files, no problems")
        elif args.command == "scrape":
            reader = WikiCFP(http_fetcher(), args.wikicfp_interval)  # refuses a gap under five seconds
            venues = load_venues(args.venues_dir)
            today = date.fromisoformat(args.today) if args.today else date.today()
            only = [x for x in args.only.split(",") if x]
            unknown = sorted(set(only) - {v["id"] for v in venues})
            if unknown:
                raise ValueError(f"unknown venue id(s): {', '.join(unknown)}")
            chosen = [v for v in venues if not only or v["id"] in only]
            ranks = {r for r in args.ranks.split(",") if r}
            updated, summary = scrape(chosen, args.ccf_root, today, http_fetcher(), reader.lookup,
                                      ranks=ranks, workers=args.workers, delay=args.delay)  # fmt: skip
            write_changed(venues, updated)
            if args.report:
                args.report.parent.mkdir(parents=True, exist_ok=True)
                before = {v["id"]: v for v in chosen}
                args.report.write_text(render_report(before, updated, summary, today, ccf_commit(args.ccf_root)), encoding="utf-8")
            wiki: dict[str, int] = {}
            for w in summary["wikicfp"].values():
                wiki[w["status"]] = wiki.get(w["status"], 0) + 1
            print(f"wrote {len(updated)} venues; WikiCFP: " + (", ".join(f"{k} {wiki[k]}" for k in sorted(wiki)) or "nothing to look up"))
        elif args.command == "extract-facts":
            venues = load_venues(args.venues_dir)
            found = facts_mod.extract_facts(venues, http_fetcher(), args.workers, args.delay)
            dump(args.out or work("fact-proposals.yaml"), {"extracted_on": date.today().isoformat(), "venues": found})
            facts_mod.write_review(args.review or work("fact-review.csv"), facts_mod.review_rows(venues, found))
            counts: dict[str, int] = {}
            for r in found.values():
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            print(f"{len(found)} venues: " + ", ".join(f"{k} {counts[k]}" for k in sorted(counts)))
            cov = facts_mod.coverage(found)
            ok = cov.pop("ok")
            print("facts found, of calls for papers read: " + ", ".join(f"{k} {v}/{ok}" for k, v in cov.items()))
        elif args.command == "apply-facts":
            venues = load_venues(args.venues_dir)
            path = args.proposals or work("fact-proposals.yaml")
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            when = args.date or str(doc.get("extracted_on") or date.today().isoformat())
            updated, report = facts_mod.apply_facts(venues, doc.get("venues") or {}, when)
            write_changed(venues, [a for b, a in zip(venues, updated) if a != b])
            print(", ".join(f"{k.replace('_', ' ')} {len(v)}" for k, v in report.items()))
        elif args.command == "suggest-facts":
            venues = load_venues(args.venues_dir)
            ppath = args.proposals or work("fact-proposals.yaml")
            proposals = (yaml.safe_load(ppath.read_text(encoding="utf-8")) or {}).get("venues") or {}
            out = args.out or work("fact-suggestions.yaml")
            existing = (yaml.safe_load(out.read_text(encoding="utf-8")) or {}).get("suggestions") or [] if out.exists() else []
            client = make_client()
            today = date.today().isoformat()
            items, runs = suggest_facts(venues, proposals, existing, http_fetcher(), client, args.model, args.limit, args.delay, today)
            dump(out, {"suggestions": items})
            new = sum(1 for s in items if s["status"] == "pending" and s.get("suggested_on") == today)
            print(f"asked about {len(runs)} venues; {new} pending suggestions from this run in {out}")
            for vid, status in runs.items():
                if status != "ok":
                    print(f"  {vid}: {status}")
        elif args.command == "review-facts":
            venues = load_venues(args.venues_dir)
            spath = args.suggestions or work("fact-suggestions.yaml")
            items = (yaml.safe_load(spath.read_text(encoding="utf-8")) or {}).get("suggestions") or []
            if args.approve_file:
                ids = [line.strip() for line in args.approve_file.read_text(encoding="utf-8").splitlines()]
                items, rep = approve_ids(items, [i for i in ids if i and not i.startswith("#")])
                decided = {"approved": rep["approved"], "rejected": []}
                for key in ("not_pending", "unknown"):
                    for sid in rep[key]:
                        print(f"  {key.replace('_', ' ')}: {sid}")
            else:
                before = {s["id"]: s["status"] for s in items}
                items, counts = review_interactive(items, input, print)
                decided = {
                    k: [s["id"] for s in items if s["status"] == k and before[s["id"]] == "pending"]
                    for k in ("approved", "rejected")
                }
            dump(spath, {"suggestions": items})
            when = args.date or date.today().isoformat()
            updated, report = apply_suggestions(venues, items, when)
            write_changed(venues, [a for b, a in zip(venues, updated) if a != b])
            if decided["approved"] or decided["rejected"]:
                ledger = args.ledger or args.venues_dir.parent.parent / "local" / "ledger.md"
                ledger.parent.mkdir(parents=True, exist_ok=True)
                with ledger.open("a", encoding="utf-8") as f:
                    f.write(
                        f"\n- {when} review-facts: approved {', '.join(decided['approved']) or 'none'}; "
                        f"rejected {', '.join(decided['rejected']) or 'none'}\n"
                    )
            print(", ".join(f"{k} {len(v)}" for k, v in report.items()))
    except ValueError as e:  # every conftrack error (CoreImportError, VenueInvalid, ...) is a ValueError
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
