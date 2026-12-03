#!/usr/bin/env python3
"""Zero-dependency local evaluation harness for agent-kit."""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import statistics
import subprocess
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "evals" / "fixtures"
RUBRIC_PATH = REPO_ROOT / "evals" / "rubrics" / "default.json"

REQUIRED_FIXTURE_KEYS = {
    "id",
    "title",
    "capabilities",
    "prompt",
    "planted_defects",
    "checks",
    "milestone_groups",
}


def load_fixtures() -> list[dict[str, Any]]:
    fixtures: list[dict[str, Any]] = []
    if not FIXTURES_DIR.exists():
        return fixtures
    for entry in sorted(FIXTURES_DIR.iterdir()):
        manifest = entry / "fixture.json"
        if entry.is_dir() and manifest.is_file():
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["_dir"] = str(entry)
            fixtures.append(data)
    return fixtures


def verify_fixture(fixture: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    missing = REQUIRED_FIXTURE_KEYS - set(fixture.keys())
    if missing:
        errors.append(f"{fixture.get('id', '?')}: missing keys {sorted(missing)}")
    fdir = pathlib.Path(fixture["_dir"])
    files_dir = fdir / "files"
    if not files_dir.is_dir() or not any(files_dir.iterdir()):
        errors.append(f"{fixture.get('id', '?')}: missing non-empty files/ directory")
    if not isinstance(fixture.get("planted_defects"), list) or not fixture["planted_defects"]:
        errors.append(f"{fixture.get('id', '?')}: planted_defects must be a non-empty list")
    if not isinstance(fixture.get("checks"), list) or not fixture["checks"]:
        errors.append(f"{fixture.get('id', '?')}: checks must be a non-empty list")
    return errors


def materialize_fixture(fixture: dict[str, Any], dest: pathlib.Path) -> pathlib.Path:
    if dest.exists():
        raise FileExistsError(f"Destination already exists: {dest}")
    src_files = pathlib.Path(fixture["_dir"]) / "files"
    shutil.copytree(src_files, dest)
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.email", "eval@example.invalid"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.name", "Eval Harness"], cwd=dest, check=True)
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "chore: fixture baseline"], cwd=dest, check=True)
    return dest


def aggregate_runs(records: list[dict[str, Any]], rubric: dict[str, Any] | None = None) -> dict[str, Any]:
    """Aggregate repeated fresh-session run metrics with explicit min/max variability."""
    rubric = rubric or json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))
    by_fixture: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_fixture.setdefault(rec["fixture_id"], []).append(rec)

    summary: dict[str, Any] = {"fixtures": {}, "total_runs": len(records)}
    for fid, runs in sorted(by_fixture.items()):
        metrics_out: dict[str, dict[str, Any]] = {}
        for metric in rubric["metrics"]:
            vals = [
                float(r["metrics"][metric])
                for r in runs
                if metric in r.get("metrics", {}) and r["metrics"][metric] is not None
            ]
            if not vals:
                continue
            metrics_out[metric] = {
                "n": len(vals),
                "mean": round(statistics.mean(vals), 4),
                "min": min(vals),
                "max": max(vals),
                "spread": round(max(vals) - min(vals), 4),
            }
        summary["fixtures"][fid] = {
            "runs": len(runs),
            "preliminary": len(runs) < 5,
            "models": sorted({r.get("model", "unknown") for r in runs}),
            "harnesses": sorted({r.get("harness", "unknown") for r in runs}),
            "metrics": metrics_out,
        }
    return summary


def compare_summaries(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    rubric: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare candidate against baseline, explicitly recording both improvements and regressions."""
    rubric = rubric or json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))
    higher = set(rubric["regression_rules"]["higher_is_better"])
    lower = set(rubric["regression_rules"]["lower_is_better"])

    improvements: list[dict[str, Any]] = []
    regressions: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []

    for fid, cdata in sorted(candidate.get("fixtures", {}).items()):
        bdata = baseline.get("fixtures", {}).get(fid)
        if not bdata:
            continue
        for metric, cm in cdata.get("metrics", {}).items():
            bm = bdata.get("metrics", {}).get(metric)
            if not bm:
                continue
            delta = round(cm["mean"] - bm["mean"], 4)
            entry = {
                "fixture": fid,
                "metric": metric,
                "baseline_mean": bm["mean"],
                "candidate_mean": cm["mean"],
                "delta": delta,
                "candidate_spread": cm["spread"],
            }
            if delta == 0:
                unchanged.append(entry)
            elif (metric in higher and delta > 0) or (metric in lower and delta < 0):
                improvements.append(entry)
            else:
                regressions.append(entry)

    return {
        "improvements": improvements,
        "regressions": regressions,
        "unchanged": unchanged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local evaluation harness for agent-kit.")
    parser.add_argument("--list", action="store_true", help="List available fixtures")
    parser.add_argument("--verify-fixtures", action="store_true", help="Validate fixture manifests and files")
    parser.add_argument("--fixture", action="append", default=[], help="Select specific fixture ID(s)")
    parser.add_argument("--all", action="store_true", help="Select all fixtures")
    parser.add_argument("--materialize", nargs=2, metavar=("FIXTURE_ID", "DEST"), help="Create isolated git repo for a fixture")
    parser.add_argument("--aggregate", metavar="RUNS_JSON", help="Aggregate repeated run records JSON")
    parser.add_argument("--compare", metavar="BASELINE_JSON", help="Compare aggregated runs against baseline JSON")
    args = parser.parse_args(argv)

    fixtures = load_fixtures()

    if args.list:
        for f in fixtures:
            print(f"{f['id']}: {f['title']} [{', '.join(f['capabilities'])}]")
        return 0

    if args.materialize:
        fid, dest = args.materialize
        match = next((f for f in fixtures if f["id"] == fid), None)
        if not match:
            print(f"Unknown fixture: {fid}", file=sys.stderr)
            return 2
        out = materialize_fixture(match, pathlib.Path(dest))
        print(f"Materialized {fid} -> {out}")
        return 0

    if args.aggregate:
        records = json.loads(pathlib.Path(args.aggregate).read_text(encoding="utf-8"))
        agg = aggregate_runs(records)
        if args.compare:
            base = json.loads(pathlib.Path(args.compare).read_text(encoding="utf-8"))
            agg["comparison"] = compare_summaries(base, agg)
        print(json.dumps(agg, indent=2))
        return 0

    if args.verify_fixtures:
        selected = fixtures if args.all or not args.fixture else [f for f in fixtures if f["id"] in args.fixture]
        if not selected:
            print("No matching fixtures selected.", file=sys.stderr)
            return 2
        all_errors: list[str] = []
        for f in selected:
            all_errors.extend(verify_fixture(f))
        if all_errors:
            for e in all_errors:
                print(f"FAIL: {e}", file=sys.stderr)
            return 1
        print(f"Verified {len(selected)} fixture(s): PASS")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
