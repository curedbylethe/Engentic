#!/usr/bin/env python3
"""Zero-dependency local evaluation harness for agent-kit."""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "evals" / "fixtures"
RUBRIC_PATH = REPO_ROOT / "evals" / "rubrics" / "default.json"

REQUIRED_FIXTURE_KEYS = {
    "id",
    "version",
    "title",
    "capabilities",
    "prompt",
    "planted_defects",
    "checks",
    "expected_initial_status",
    "milestone_groups",
}

CONTROL_FIELDS = (
    "fixture_id",
    "fixture_version",
    "harness",
    "harness_version",
    "model",
    "reasoning_effort",
)

INFRA_ERROR_RE = re.compile(
    r"(SyntaxError:|IndentationError:|TabError:|ImportError:|ModuleNotFoundError:|"
    r"NameError:|No module named|can't open file|command not found)",
    re.I,
)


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


def load_fixture(fixture_id: str, version: str | None = None) -> dict[str, Any]:
    """Load the one fixture with `fixture_id`, pinned to `version` when given."""
    fixtures = load_fixtures()
    matches = [
        f for f in fixtures
        if f["id"] == fixture_id and (version is None or f["version"] == version)
    ]
    if len(matches) != 1:
        available = [f["version"] for f in fixtures if f["id"] == fixture_id]
        raise ValueError(
            f"fixture {fixture_id!r} version {version!r}: expected one match, "
            f"found {len(matches)}; available versions: {available}"
        )
    return matches[0]


def materialize_fixture(
    fixture: dict[str, Any],
    dest: pathlib.Path,
    include_review: bool = True,
) -> pathlib.Path:
    """Copy the baseline tree into a fresh git repo.

    A fixture with a `review` block also gets its base branch name and, unless
    `include_review` is false, a review branch holding the reviewed change.
    HEAD always ends on the base revision.
    """
    if dest.exists():
        raise FileExistsError(f"Destination already exists: {dest}")
    if "review" in fixture:
        errors = _validate_review(fixture.get("id", "?"), fixture)
        if errors:
            raise ValueError("; ".join(errors))
    fdir = pathlib.Path(fixture["_dir"])
    review = fixture.get("review")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    try:
        shutil.copytree(fdir / "files", dest, ignore=ignore)
        subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
        if review:
            subprocess.run(["git", "symbolic-ref", "HEAD", f"refs/heads/{review['base']}"], cwd=dest, check=True)
        subprocess.run(["git", "config", "user.email", "eval@example.invalid"], cwd=dest, check=True)
        subprocess.run(["git", "config", "user.name", "Eval Harness"], cwd=dest, check=True)
        subprocess.run(["git", "add", "."], cwd=dest, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "chore: fixture baseline"], cwd=dest, check=True)
        if review and include_review:
            subprocess.run(["git", "checkout", "-q", "-b", review["branch"]], cwd=dest, check=True)
            shutil.copytree(fdir / review["files"], dest, ignore=ignore, dirs_exist_ok=True)
            subprocess.run(["git", "add", "."], cwd=dest, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "chore: fixture review change"], cwd=dest, check=True)
            subprocess.run(["git", "checkout", "-q", review["base"]], cwd=dest, check=True)
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)  # a failed materialization must not block a retry
        raise
    return dest


REVIEW_KEYS = {"branch", "base", "files"}
REF_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def _git_accepts_branch_name(name: str) -> bool:
    return subprocess.run(["git", "check-ref-format", "--branch", name], capture_output=True).returncode == 0


def _validate_review(fid: str, fixture: dict[str, Any]) -> list[str]:
    review = fixture["review"]
    if not isinstance(review, dict):
        return [f"{fid}: review must be an object"]
    errors: list[str] = []
    if set(review) != REVIEW_KEYS:
        errors.append(f"{fid}: review keys must be exactly {sorted(REVIEW_KEYS)}, got {sorted(review)}")
    for key in sorted(REVIEW_KEYS & set(review)):
        if not isinstance(review[key], str) or not review[key].strip():
            errors.append(f"{fid}: review.{key} must be a non-empty string")
    if errors:
        return errors
    for key in ("branch", "base"):
        if not REF_NAME_RE.match(review[key]) or not _git_accepts_branch_name(review[key]):
            errors.append(f"{fid}: review.{key} is not a branch name git accepts: {review[key]!r}")
    if not errors:
        branch, base = review["branch"], review["base"]
        # Git stores refs as files: `a` and `a/b` cannot both exist.
        if branch == base or branch.startswith(base + "/") or base.startswith(branch + "/"):
            errors.append(f"{fid}: review.branch {branch!r} must differ from review.base {base!r} and not share a ref prefix with it")
    rel = pathlib.PurePosixPath(review["files"])
    if rel.is_absolute() or ".." in rel.parts:
        errors.append(f"{fid}: review.files must be a relative path inside the fixture: {review['files']!r}")
    else:
        review_dir = pathlib.Path(fixture["_dir"]) / review["files"]
        if not review_dir.is_dir() or not any(review_dir.iterdir()):
            errors.append(f"{fid}: review.files must name a non-empty directory: {review['files']!r}")
    return errors


def _validate_expected_failures(fid: str, fixture: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    checks = fixture.get("checks", [])
    exp_failures = fixture.get("expected_failures")
    if not isinstance(exp_failures, list) or not exp_failures:
        return [f"{fid}: expected_initial_status='fail' requires non-empty expected_failures signatures"]
    for idx, spec in enumerate(exp_failures):
        if not isinstance(spec, dict):
            errors.append(f"{fid}: expected_failures[{idx}] must be an object")
            continue
        cidx = spec.get("check_index", 0)
        if not isinstance(cidx, int) or isinstance(cidx, bool) or cidx < 0 or cidx >= len(checks):
            errors.append(f"{fid}: expected_failures[{idx}].check_index out of range")
        test_id = spec.get("expected_test_id")
        if not isinstance(test_id, str) or not test_id.strip():
            errors.append(f"{fid}: expected_failures[{idx}].expected_test_id must be a non-empty string")
        regex = spec.get("match_regex")
        if regex is not None:
            if not isinstance(regex, str) or not regex.strip():
                errors.append(f"{fid}: expected_failures[{idx}].match_regex must be a non-empty string")
            else:
                try:
                    re.compile(regex)
                except re.error as exc:
                    errors.append(f"{fid}: expected_failures[{idx}].match_regex invalid regex: {exc}")
        codes = spec.get("expected_exit_codes", [1])
        if (
            not isinstance(codes, list)
            or not codes
            or not all(isinstance(c, int) and not isinstance(c, bool) and c != 0 for c in codes)
        ):
            errors.append(f"{fid}: expected_failures[{idx}].expected_exit_codes must be non-empty non-zero ints")
    return errors


def verify_fixture(
    fixture: dict[str, Any],
    run_checks: bool = True,
    timeout_seconds: float = 30.0,
) -> list[str]:
    errors: list[str] = []
    fid = fixture.get("id", "?")
    missing = REQUIRED_FIXTURE_KEYS - set(fixture.keys())
    if missing:
        errors.append(f"{fid}: missing keys {sorted(missing)}")
    if not isinstance(fixture.get("version"), str) or not str(fixture.get("version", "")).strip():
        errors.append(f"{fid}: version must be a non-empty string")
    fdir = pathlib.Path(fixture["_dir"])
    files_dir = fdir / "files"
    if not files_dir.is_dir() or not any(files_dir.iterdir()):
        errors.append(f"{fid}: missing non-empty files/ directory")
    if "review" in fixture:
        errors.extend(_validate_review(fid, fixture))
    if not isinstance(fixture.get("planted_defects"), list) or not fixture["planted_defects"]:
        errors.append(f"{fid}: planted_defects must be a non-empty list")
    if not isinstance(fixture.get("checks"), list) or not fixture["checks"]:
        errors.append(f"{fid}: checks must be a non-empty list")
    expected_status = fixture.get("expected_initial_status")
    if expected_status not in {"pass", "fail"}:
        errors.append(f"{fid}: expected_initial_status must be 'pass' or 'fail'")
    elif expected_status == "fail" and isinstance(fixture.get("checks"), list):
        errors.extend(_validate_expected_failures(fid, fixture))

    if errors or not run_checks:
        return errors

    with tempfile.TemporaryDirectory() as td:
        repo = materialize_fixture(fixture, pathlib.Path(td) / "fixture-repo")
        check_results: list[dict[str, Any]] = []
        for cmd in fixture["checks"]:
            try:
                res = subprocess.run(
                    shlex.split(cmd),
                    cwd=repo,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                )
            except OSError as exc:
                errors.append(f"{fid}: infrastructure failure running {cmd!r} (missing/unexecutable tool: {exc})")
                check_results.append({"cmd": cmd, "rc": 127, "output": str(exc), "infra_error": True})
                continue
            except subprocess.TimeoutExpired:
                errors.append(f"{fid}: infrastructure failure running {cmd!r} (timed out after {timeout_seconds}s)")
                check_results.append({"cmd": cmd, "rc": -1, "output": "timeout", "infra_error": True})
                continue

            combined = "\n".join(part for part in (res.stdout, res.stderr) if part).strip()
            detail_lines = combined.splitlines()
            summary_line = detail_lines[-1] if detail_lines else ""
            infra_match = INFRA_ERROR_RE.search(combined)
            is_infra = res.returncode in {126, 127} or bool(infra_match)
            check_results.append({
                "cmd": cmd,
                "rc": res.returncode,
                "output": combined,
                "summary_line": summary_line,
                "infra_error": is_infra,
                "infra_reason": infra_match.group(0) if infra_match else (f"exit {res.returncode}" if is_infra else ""),
            })

        if errors:
            return errors

        if expected_status == "pass":
            for item in check_results:
                if item["rc"] != 0:
                    errors.append(
                        f"{fid}: expected initial check to pass, got exit {item['rc']} for {item['cmd']!r} "
                        f"({item['summary_line']})"
                    )
        else:
            for item in check_results:
                if item["infra_error"]:
                    errors.append(
                        f"{fid}: expected planted test failure, got infrastructure/syntax error "
                        f"({item['infra_reason']}) running {item['cmd']!r}"
                    )
            if errors:
                return errors

            if all(item["rc"] == 0 for item in check_results):
                errors.append(f"{fid}: expected initial check to fail on planted defect, but all checks passed")
                return errors

            for idx, spec in enumerate(fixture.get("expected_failures", [])):
                cidx = spec.get("check_index", 0)
                item = check_results[cidx]
                allowed_codes = spec.get("expected_exit_codes", [1])
                if item["rc"] not in allowed_codes:
                    errors.append(
                        f"{fid}: expected_failures[{idx}] expected exit code in {allowed_codes}, "
                        f"got {item['rc']} for {item['cmd']!r}"
                    )
                test_id = spec["expected_test_id"]
                if test_id not in item["output"]:
                    errors.append(
                        f"{fid}: expected_failures[{idx}] missing expected failing check identifier {test_id!r}"
                    )
                regex = spec.get("match_regex")
                if regex and not re.search(regex, item["output"]):
                    errors.append(
                        f"{fid}: expected_failures[{idx}] output did not match failure signature {regex!r}"
                    )
    return errors


def _require_non_empty_str(rec: dict[str, Any], key: str, idx: int) -> str:
    val = rec.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"records[{idx}].{key} must be a non-empty string")
    return val.strip()


def _validate_run_record(rec: Any, idx: int, seen_run_ids: set[str]) -> dict[str, Any]:
    if not isinstance(rec, dict):
        raise ValueError(f"records[{idx}] must be a JSON object")
    run_id = _require_non_empty_str(rec, "run_id", idx)
    if run_id in seen_run_ids:
        raise ValueError(f"Duplicate run_id {run_id!r} at records[{idx}]")
    seen_run_ids.add(run_id)

    controls = {field: _require_non_empty_str(rec, field, idx) for field in CONTROL_FIELDS}
    raw_config = rec.get("config_id") if rec.get("config_id") is not None else rec.get("skill_revision")
    if not isinstance(raw_config, str) or not raw_config.strip():
        raise ValueError(f"records[{idx}] requires non-empty 'config_id' (or 'skill_revision')")
    config_id = raw_config.strip()

    metrics_raw = rec.get("metrics")
    if not isinstance(metrics_raw, dict):
        raise ValueError(f"records[{idx}].metrics must be a JSON object")
    metrics_clean: dict[str, float] = {}
    for k, v in metrics_raw.items():
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"records[{idx}].metrics.{k} must be a finite number (got {type(v).__name__})")
        fv = float(v)
        if not math.isfinite(fv):
            raise ValueError(f"records[{idx}].metrics.{k} must be finite (got {v!r})")
        metrics_clean[k] = fv

    return {
        "run_id": run_id,
        "controls": controls,
        "config_id": config_id,
        "metrics": metrics_clean,
    }


def _format_control_id(controls: dict[str, str]) -> str:
    return (
        f"{controls['fixture_id']}@{controls['fixture_version']}|"
        f"{controls['harness']}@{controls['harness_version']}|"
        f"{controls['model']}|{controls['reasoning_effort']}"
    )


def _format_group_id(controls: dict[str, str], config_id: str) -> str:
    return f"{_format_control_id(controls)}|{config_id}"


def aggregate_runs(records: list[dict[str, Any]], rubric: dict[str, Any] | None = None) -> dict[str, Any]:
    """Aggregate repeated fresh-session run metrics strictly grouped by control + experimental dimensions."""
    if not isinstance(records, list):
        raise ValueError("Run records must be a JSON array")
    rubric = rubric or json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))

    seen_run_ids: set[str] = set()
    by_group: dict[str, list[dict[str, Any]]] = {}
    for idx, raw in enumerate(records):
        rec = _validate_run_record(raw, idx, seen_run_ids)
        gid = _format_group_id(rec["controls"], rec["config_id"])
        by_group.setdefault(gid, []).append(rec)

    groups_out: dict[str, dict[str, Any]] = {}
    for gid, runs in sorted(by_group.items()):
        controls = runs[0]["controls"]
        config_id = runs[0]["config_id"]
        metrics_out: dict[str, dict[str, Any]] = {}
        for metric in rubric["metrics"]:
            vals = [r["metrics"][metric] for r in runs if metric in r["metrics"]]
            if not vals:
                continue
            entry: dict[str, Any] = {
                "n": len(vals),
                "mean": round(statistics.mean(vals), 4),
                "min": min(vals),
                "max": max(vals),
                "spread": round(max(vals) - min(vals), 4),
            }
            if len(vals) >= 2:
                entry["stdev"] = round(statistics.stdev(vals), 4)
            metrics_out[metric] = entry

        groups_out[gid] = {
            "control_id": _format_control_id(controls),
            "controls": controls,
            "config_id": config_id,
            "runs": len(runs),
            "run_ids": [r["run_id"] for r in runs],
            "preliminary": len(runs) < 5,
            "metrics": metrics_out,
        }

    return {
        "schema_version": 2,
        "total_runs": len(records),
        "groups": groups_out,
    }


def _index_groups_by_control(
    summary: dict[str, Any],
    selected_config: str | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(summary, dict) or not isinstance(summary.get("groups"), dict):
        raise ValueError("Summary must be a v2 aggregated summary object containing 'groups'")
    by_control: dict[str, list[dict[str, Any]]] = {}
    for gid, gdata in sorted(summary["groups"].items()):
        if not isinstance(gdata, dict) or not isinstance(gdata.get("controls"), dict):
            raise ValueError(f"Malformed group entry {gid!r} in summary")
        if selected_config is not None and gdata.get("config_id") != selected_config:
            continue
        ctrl_id = gdata.get("control_id") or _format_control_id(gdata["controls"])
        by_control.setdefault(ctrl_id, []).append(gdata)

    resolved: dict[str, dict[str, Any]] = {}
    ambiguous: list[dict[str, Any]] = []
    for ctrl_id, items in sorted(by_control.items()):
        if len(items) == 1:
            resolved[ctrl_id] = items[0]
        else:
            ambiguous.append({
                "control_id": ctrl_id,
                "configs": sorted(str(i.get("config_id")) for i in items),
            })
    return resolved, ambiguous


def compare_summaries(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    rubric: dict[str, Any] | None = None,
    baseline_config: str | None = None,
    candidate_config: str | None = None,
) -> dict[str, Any]:
    """Compare matched control groups while allowing the experimental dimension (config_id) to differ."""
    rubric = rubric or json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))
    higher = set(rubric["regression_rules"]["higher_is_better"])
    lower = set(rubric["regression_rules"]["lower_is_better"])

    base_by_ctrl, base_ambiguous = _index_groups_by_control(baseline, baseline_config)
    cand_by_ctrl, cand_ambiguous = _index_groups_by_control(candidate, candidate_config)

    cand_by_fixture: dict[str, list[dict[str, Any]]] = {}
    for gdata in cand_by_ctrl.values():
        fid = gdata["controls"]["fixture_id"]
        cand_by_fixture.setdefault(fid, []).append(gdata)

    improvements: list[dict[str, Any]] = []
    regressions: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []
    missing_groups: list[str] = []
    incompatible_groups: list[dict[str, Any]] = []
    missing_metrics: list[dict[str, str]] = []
    unmatched_candidate_groups = sorted(set(cand_by_ctrl.keys()) - set(base_by_ctrl.keys()))

    for ctrl_id, bdata in sorted(base_by_ctrl.items()):
        cdata = cand_by_ctrl.get(ctrl_id)
        if not cdata:
            b_ctrls = bdata["controls"]
            same_fixture = cand_by_fixture.get(b_ctrls["fixture_id"], [])
            if same_fixture:
                diffs: set[str] = set()
                for other in same_fixture:
                    for field in CONTROL_FIELDS:
                        if other["controls"].get(field) != b_ctrls.get(field):
                            diffs.add(field)
                incompatible_groups.append({
                    "control_id": ctrl_id,
                    "fixture_id": b_ctrls["fixture_id"],
                    "differing_controls": sorted(diffs),
                    "candidate_control_ids": sorted(o["control_id"] for o in same_fixture),
                })
            else:
                missing_groups.append(ctrl_id)
            continue

        for metric, bm in sorted(bdata.get("metrics", {}).items()):
            cm = cdata.get("metrics", {}).get(metric)
            if not cm:
                missing_metrics.append({"control_id": ctrl_id, "metric": metric})
                continue
            delta = round(cm["mean"] - bm["mean"], 4)
            entry = {
                "control_id": ctrl_id,
                "fixture_id": bdata["controls"]["fixture_id"],
                "baseline_config": bdata["config_id"],
                "candidate_config": cdata["config_id"],
                "metric": metric,
                "baseline_n": bm["n"],
                "candidate_n": cm["n"],
                "baseline_mean": bm["mean"],
                "candidate_mean": cm["mean"],
                "delta": delta,
                "baseline_spread": bm["spread"],
                "candidate_spread": cm["spread"],
            }
            if delta == 0:
                unchanged.append(entry)
            elif (metric in higher and delta > 0) or (metric in lower and delta < 0):
                improvements.append(entry)
            else:
                regressions.append(entry)

    compared_metrics = len(improvements) + len(regressions) + len(unchanged)
    ambiguous_groups = [
        *[{"side": "baseline", **a} for a in base_ambiguous],
        *[{"side": "candidate", **a} for a in cand_ambiguous],
    ]
    complete = (
        bool(base_by_ctrl)
        and not missing_groups
        and not incompatible_groups
        and not ambiguous_groups
        and not missing_metrics
        and compared_metrics > 0
    )

    return {
        "complete": complete,
        "compared_metrics": compared_metrics,
        "missing_groups": missing_groups,
        "incompatible_groups": incompatible_groups,
        "ambiguous_groups": ambiguous_groups,
        "missing_metrics": missing_metrics,
        "unmatched_candidate_groups": unmatched_candidate_groups,
        "improvements": improvements,
        "regressions": regressions,
        "unchanged": unchanged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local evaluation harness for agent-kit.")
    parser.add_argument("--list", action="store_true", help="List available fixtures")
    parser.add_argument("--verify-fixtures", action="store_true", help="Validate fixture manifests and execute fixture checks")
    parser.add_argument("--fixture", action="append", default=[], help="Select specific fixture ID(s)")
    parser.add_argument("--all", action="store_true", help="Select all fixtures")
    parser.add_argument("--materialize", nargs=2, metavar=("FIXTURE_ID", "DEST"), help="Create isolated git repo for a fixture")
    parser.add_argument(
        "--omit-review-branch",
        action="store_true",
        help="With --materialize, skip the review branch (negative control: baseline tree only)",
    )
    parser.add_argument("--aggregate", metavar="RUNS_JSON", help="Aggregate repeated run records JSON")
    parser.add_argument("--compare", metavar="BASELINE_JSON", help="Compare aggregated runs against baseline JSON")
    parser.add_argument("--baseline-config", help="Filter baseline groups by config_id/skill_revision")
    parser.add_argument("--candidate-config", help="Filter candidate groups by config_id/skill_revision")
    args = parser.parse_args(argv)

    fixtures = load_fixtures()

    if args.list:
        for f in fixtures:
            print(f"{f['id']}@{f.get('version', '?')}: {f['title']} [{', '.join(f['capabilities'])}]")
        return 0

    if args.materialize:
        fid, dest = args.materialize
        match = next((f for f in fixtures if f["id"] == fid), None)
        if not match:
            print(f"Unknown fixture: {fid}", file=sys.stderr)
            return 2
        try:
            out = materialize_fixture(match, pathlib.Path(dest), include_review=not args.omit_review_branch)
        except ValueError as exc:
            print(f"Invalid fixture {fid}: {exc}", file=sys.stderr)
            return 2
        print(f"Materialized {fid} -> {out}")
        return 0

    if args.aggregate:
        try:
            records = json.loads(pathlib.Path(args.aggregate).read_text(encoding="utf-8"))
            agg = aggregate_runs(records)
            exit_code = 0
            if args.compare:
                base = json.loads(pathlib.Path(args.compare).read_text(encoding="utf-8"))
                agg["comparison"] = compare_summaries(
                    base,
                    agg,
                    baseline_config=args.baseline_config,
                    candidate_config=args.candidate_config,
                )
                if not agg["comparison"]["complete"]:
                    exit_code = 1
            print(json.dumps(agg, indent=2))
            return exit_code
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.verify_fixtures:
        selected = fixtures if args.all or not args.fixture else [f for f in fixtures if f["id"] in args.fixture]
        if not selected:
            print("No matching fixtures selected.", file=sys.stderr)
            return 2
        all_errors: list[str] = []
        for f in selected:
            all_errors.extend(verify_fixture(f, run_checks=True))
        if all_errors:
            for e in all_errors:
                print(f"FAIL: {e}", file=sys.stderr)
            return 1
        print(f"Verified {len(selected)} fixture(s) (manifests + executed checks): PASS")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
