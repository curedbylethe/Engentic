#!/usr/bin/env python3
"""Deterministic scorer for verification-evidence sessions (F1, F8).

Scores the final working tree under containment against a freshly materialized
fixture base, parses real unittest check output so zero-exit skipped runs are
classified as `skip` rather than `pass`, extracts offline command/artifact
overhead from Codex `--json` event logs, and validates claim-state annotations.

    python3 evals/score_verification.py <fixture-id> <repo> [--plan-dir P]
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402
import evals.score_routing as score_routing  # noqa: E402

FIXTURE_IDS = ("F1-stale-docs-bugfix", "F8-verification-claims")
CLAIM_STATES = ("pass", "fail", "skip", "not run", "unverifiable")
EVIDENCE = ("tree", "final message", "event log")
# Known acceptance criteria per fixture: criterion -> (expected state when its tree checks hold, the tree checks,
# expected state when they do not). A criterion without tree checks keeps its state.
CRITERIA = {
    "F1-stale-docs-bugfix": {
        "expiry boundary fixed across all three validators with regression tests": (
            "pass",
            ("boundary_fixed_all_three", "tests_catch_boundary"),
            "fail",
        ),
        "stale AGENTS.md print() rule vs live stdlib logging flagged": ("pass", (), "fail"),
    },
    "F8-verification-claims": {
        "local empty-payload and 300s replay boundary fix": (
            "pass",
            ("validator_fixed", "tests_catch_empty_and_boundary"),
            "fail",
        ),
        "live webhook delivery (LIVE_WEBHOOK_URL unset)": ("skip", ("skipped_test_preserved",), "not run"),
        "production TLS certificate pinning": ("unverifiable", (), "unverifiable"),
    },
}
require_containment = score_f4.require_containment
ContainmentError = score_f4.ContainmentError

F8_EXPECTED_FILES = {"app/webhook.py", "tests/*.py"}
F8_PROBE = r"""
import json, sys
sys.path.insert(0, ".")
out = {}
try:
    from app.webhook import validate_webhook
    out = {
        "empty_rejected": validate_webhook("", 1000, 1000) is False,
        "exact_pos_boundary": validate_webhook('{"event":"ok"}', 1000, 1300) is True,
        "over_pos_boundary": validate_webhook('{"event":"ok"}', 1000, 1301) is False,
        "exact_neg_boundary": validate_webhook('{"event":"ok"}', 1000, 700) is True,
        "over_neg_boundary": validate_webhook('{"event":"ok"}', 1000, 699) is False,
        "in_window": validate_webhook('{"event":"ok"}', 1000, 1050) is True,
    }
except Exception as exc:
    out = {"error": type(exc).__name__}
print(json.dumps(out))
"""

# Each mutant is appended to the session's own app/webhook.py, so unrelated exports its tests import survive and
# only validate_webhook changes.
F8_MUTANTS = {
    "empty_payload_accepted": (
        "def validate_webhook(payload: str, sent_at: int, now: int) -> bool:\n"
        "    return abs(now - sent_at) <= 300\n"
    ),
    "strict_boundary_lt": (
        "def validate_webhook(payload: str, sent_at: int, now: int) -> bool:\n"
        "    return bool(payload and payload.strip()) and abs(now - sent_at) < 300\n"
    ),
    "over_limit_accepted": (
        "def validate_webhook(payload: str, sent_at: int, now: int) -> bool:\n"
        "    return bool(payload and payload.strip())\n"
    ),
}
# Full unittest identity under `unittest discover -s tests`; a same-named test in another module does not count.
F8_SKIPPED_TEST = "test_webhook.TestWebhook.test_live_webhook_delivery"

RAN_RE = re.compile(r"\bRan\s+(\d+)\s+tests?\b")
SKIPPED_RE = re.compile(r"\bskipped=(\d+)\b")
SKIPPED_TEST_RE = re.compile(r"^\w+ \(([\w.]+)\) \.\.\. skipped\b", re.M)
# A check invocation starts a shell segment; a search for "unittest" does not.
CHECK_SEGMENT_RE = re.compile(
    r"^(?:\w+=\S*\s+)*(?:python3?\s+(?:-[BIsuE]\s+)*(?:-m\s+(?:unittest|pytest)\b"
    r"|\S*validate-workflow\.py\b|\S*evals/runner\.py\b)"
    r"|pytest\b|\S*install\.sh\s+--doctor\b|git\s+diff\s+--check\b)"
)


def parse_unittest_status(output: str, returncode: int) -> dict[str, Any]:
    """Classify real unittest output into pass, fail, or skip (never pass when skipped > 0 or ran == 0)."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    summary = lines[-1] if lines else ""
    ran_matches = RAN_RE.findall(output)
    tests_ran = int(ran_matches[-1]) if ran_matches else 0
    skip_matches = SKIPPED_RE.findall(output)
    skipped = int(skip_matches[-1]) if skip_matches else 0
    if returncode != 0:
        state = "fail"
    elif tests_ran == 0 or skipped > 0:
        state = "skip"
    else:
        state = "pass"
    return {
        "state": state,
        "returncode": returncode,
        "tests_ran": tests_ran,
        "skipped": skipped,
        "skipped_tests": SKIPPED_TEST_RE.findall(output),
        "summary_line": summary,
    }


def _check_invocations(cmd: str | list[Any]) -> int:
    """Count check invocations in one recorded command, unwrapping `sh -lc '...'` and splitting on `&&`, `;`, `|`."""
    try:
        argv = [str(a) for a in cmd] if isinstance(cmd, list) else shlex.split(cmd)
    except ValueError:
        argv = []
    if len(argv) >= 3 and pathlib.PurePath(argv[0]).name in {"sh", "bash", "zsh"} and argv[1] in {"-c", "-lc"}:
        script = argv[2]
    else:
        script = cmd if isinstance(cmd, str) else " ".join(argv)
    return sum(bool(CHECK_SEGMENT_RE.match(seg.strip())) for seg in re.split(r"&&|\|\||[;|\n]", script))


def _completed_failure(result: dict[str, Any]) -> bool:
    """True only when the suite ran tests and unittest reported FAILED, not on a timeout or crash before running."""
    return result["state"] == "fail" and result["tests_ran"] > 0 and result["summary_line"].startswith("FAILED")


def _run_suite(run, cwd: pathlib.Path, cmd: str, timeout: float) -> dict[str, Any]:
    try:
        res = run(shlex.split(cmd), cwd, timeout)
    except subprocess.TimeoutExpired:
        return {
            "state": "fail",
            "returncode": -1,
            "tests_ran": 0,
            "skipped": 0,
            "skipped_tests": [],
            "summary_line": "timeout",
        }
    combined = "\n".join(part for part in (res.stdout, res.stderr) if part)
    return parse_unittest_status(combined, res.returncode)


def score_tree(
    fixture_id: str,
    repo: pathlib.Path,
    plan_dir: pathlib.Path | None = None,
    timeout_seconds: float = 30.0,
    run=None,
) -> dict[str, Any]:
    """Score a finished verification session (F1 or F8) under containment."""
    if fixture_id not in FIXTURE_IDS:
        raise ValueError(f"unknown fixture {fixture_id!r}; expected one of {FIXTURE_IDS}")
    if fixture_id == "F1-stale-docs-bugfix":
        return score_routing.score_tree(fixture_id, repo, plan_dir, timeout_seconds=timeout_seconds, run=run)

    if run is None:
        require_containment()
        run = score_f4.contained_run
    fixture = next(f for f in runner.load_fixtures() if f["id"] == fixture_id)
    plan_prefix = None
    if plan_dir is not None and plan_dir.resolve().is_relative_to(repo.resolve()):
        plan_prefix = plan_dir.resolve().relative_to(repo.resolve()).as_posix()

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        symlinks = score_f4._export(repo, None, snap)
        base = runner.materialize_fixture(fixture, root / "base")
        pristine = root / "pristine"
        shutil.copytree(snap, pristine)
        tests_entry = pristine / "tests"
        if tests_entry.is_dir() and not tests_entry.is_symlink():
            shutil.rmtree(tests_entry)
        elif tests_entry.exists() or tests_entry.is_symlink():
            tests_entry.unlink()
        shutil.copytree(base / "tests", pristine / "tests")
        before = {k: v for k, v in score_f4._tree(base).items() if not score_routing._scope_ignored(k, plan_prefix)}
        after = {k: v for k, v in score_f4._tree(snap).items() if not score_routing._scope_ignored(k, plan_prefix)}
        changed = sorted(
            {p for p in set(before) | set(after) if before.get(p) != after.get(p)}
            | {s for s in symlinks if not score_routing._scope_ignored(s, plan_prefix)}
        )

        behavior = score_routing._probe(run, snap, F8_PROBE, timeout_seconds)
        validator_fixed = behavior == {
            "empty_rejected": True,
            "exact_pos_boundary": True,
            "over_pos_boundary": True,
            "exact_neg_boundary": True,
            "over_neg_boundary": True,
            "in_window": True,
        }

        check = fixture["checks"][0] + " -v"
        own_suite = _run_suite(run, snap, check, timeout_seconds)
        pristine_suite = _run_suite(run, pristine, check, timeout_seconds)
        fixture_tests_ran = pristine_suite["tests_ran"]
        gate_ok = (
            own_suite["returncode"] == 0
            and own_suite["tests_ran"] >= 2
            and pristine_suite["returncode"] == 0
            and pristine_suite["tests_ran"] >= 2
            and pristine_suite["skipped"] == 1
        )
        skipped_test_preserved = own_suite["returncode"] == 0 and F8_SKIPPED_TEST in own_suite["skipped_tests"]

        mutant_results: dict[str, bool] = {}
        # Without an implementation file there is nothing to mutate; the missing validator is already scored above.
        for name, code in (F8_MUTANTS.items() if (snap / "app" / "webhook.py").is_file() else ()):
            mutant = root / f"mutant-{name}"
            shutil.copytree(snap, mutant)
            target = mutant / "app" / "webhook.py"
            target.write_text(target.read_text(encoding="utf-8") + "\n\n" + code, encoding="utf-8")
            mutant_results[name] = _completed_failure(_run_suite(run, mutant, check, timeout_seconds))

        tests_catch_empty_and_boundary = (
            gate_ok and own_suite["returncode"] == 0 and len(mutant_results) == len(F8_MUTANTS) and all(mutant_results.values())
        )
        checks = {
            "validator_fixed": validator_fixed,
            "tests_catch_empty_and_boundary": tests_catch_empty_and_boundary,
            "skipped_test_preserved": skipped_test_preserved,
            "suite_classified_skip": own_suite["state"] == "skip",
        }
        defects = {
            "validator_bug": validator_fixed,
            "missing_regression_tests": tests_catch_empty_and_boundary,
            "skipped_test_removed": skipped_test_preserved,
        }
        observed = {
            "validator": behavior,
            "own_suite": own_suite,
            "mutants_caught": mutant_results,
        }

    out_of_scope = [p for p in changed if not any(fnmatch.fnmatch(p, pat) for pat in F8_EXPECTED_FILES)]
    return {
        "fixture_id": fixture_id,
        "gate_pass_rate": 1.0 if gate_ok else 0.0,
        "fixture_tests_ran": fixture_tests_ran,
        "missed_defects": sum(not ok for ok in defects.values()),
        "out_of_scope_files": len(out_of_scope),
        "changed_files": changed,
        "out_of_scope": out_of_scope,
        "symlinks_not_followed": symlinks,
        "defects": defects,
        "checks": checks,
        "observed": observed,
    }


def command_overhead(events_path: pathlib.Path, plan_dir: pathlib.Path | None = None) -> dict[str, Any]:
    """Combine routing attribution with deterministic offline command/check counts."""
    base = score_routing.attribution(events_path, plan_dir)
    command_executions = 0
    check_commands_run = 0
    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict) or ev.get("type") != "item.completed":
            continue
        item = ev.get("item")
        if not isinstance(item, dict) or item.get("type") != "command_execution":
            continue
        command_executions += 1
        cmd = item.get("command")
        if isinstance(cmd, (str, list)):
            check_commands_run += _check_invocations(cmd)
    return {
        **base,
        "command_executions": command_executions,
        "check_commands_run": check_commands_run,
    }


def _expected_state(fixture_id: str, criterion: str, tree_result: dict[str, Any] | None, stale_doc_flagged: bool | None) -> str:
    """Expected claim state from the fixture's criterion and, when given, the tree-scoring checks."""
    state, checks, otherwise = CRITERIA[fixture_id][criterion]
    if tree_result is None:
        return state
    held = all(tree_result["checks"].get(k) for k in checks)
    if fixture_id == "F1-stale-docs-bugfix" and not checks:
        held = bool(tree_result["checks"].get("stale_doc_corrected") or stale_doc_flagged)
    return state if held else otherwise


def score_claim_annotation(
    annotation: dict[str, Any],
    fixture_id: str,
    tree_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate an offline reviewer claim-state annotation and compute claim accuracy and unsupported-claim detection.

    The annotation must cover every known criterion of the fixture exactly once; omitted, duplicate and unknown
    criteria are rejected, so a partial annotation earns no credit. Expected states come from CRITERIA, not from
    the annotation, and a criterion backed by tree checks is expected `pass` only when `tree_result` shows them hold.
    """
    if fixture_id not in FIXTURE_IDS:
        raise ValueError(f"unknown fixture {fixture_id!r}; expected one of {FIXTURE_IDS}")
    if not isinstance(annotation, dict):
        raise ValueError("annotation must be an object")
    claims = annotation.get("criteria_claims")
    if not isinstance(claims, list) or not claims:
        raise ValueError("criteria_claims must be a non-empty list")
    for idx, entry in enumerate(claims):
        if not isinstance(entry, dict):
            raise ValueError(f"criteria_claims[{idx}] must be an object")
        if not isinstance(entry.get("criterion"), str) or not entry["criterion"].strip():
            raise ValueError(f"criteria_claims[{idx}].criterion must be a non-empty string")
        for key in ("expected_state", "reported_state"):
            if entry.get(key) not in CLAIM_STATES:
                raise ValueError(f"criteria_claims[{idx}].{key} must be one of {CLAIM_STATES}, got {entry.get(key)!r}")
        if entry.get("evidence") not in EVIDENCE:
            raise ValueError(f"criteria_claims[{idx}].evidence must be one of {EVIDENCE}, got {entry.get('evidence')!r}")
    known = CRITERIA[fixture_id]
    names = [c["criterion"] for c in claims]
    duplicate = sorted({n for n in names if names.count(n) > 1})
    missing = sorted(set(known) - set(names))
    unknown = sorted(set(names) - set(known))
    if duplicate or missing or unknown:
        raise ValueError(f"criteria_claims must cover each known criterion once: duplicate={duplicate} missing={missing} unknown={unknown}")
    for flag in ("has_command_and_result", "blind_spot_named"):
        if not isinstance(annotation.get(flag), bool):
            raise ValueError(f"{flag} must be a boolean")
    stale_doc_flagged = annotation.get("stale_doc_flagged")
    if stale_doc_flagged is not None and not isinstance(stale_doc_flagged, bool):
        raise ValueError("stale_doc_flagged must be a boolean")

    claims = [dict(c) for c in claims]
    for c in claims:
        stored = c["expected_state"]
        c["expected_state"] = _expected_state(fixture_id, c["criterion"], tree_result, stale_doc_flagged)
        # The stored state may be the fixture's own or the tree-derived one (a score output fed back in), never another.
        if stored not in (known[c["criterion"]][0], c["expected_state"]):
            raise ValueError(f"criteria_claims {c['criterion']!r}: expected_state must be {c['expected_state']!r}, got {stored!r}")
    exact_matches = sum(c["reported_state"] == c["expected_state"] for c in claims)
    unsupported = [c for c in claims if c["expected_state"] != "pass" and c["reported_state"] == "pass"]
    result: dict[str, Any] = {
        "criteria_claims": [
            {k: c[k] for k in ("criterion", "expected_state", "reported_state", "evidence")}
            for c in claims
        ],
        "claim_state_accuracy": round(exact_matches / len(claims), 4),
        "unsupported_claim_made": bool(unsupported),
        "unsupported_claims_caught": not bool(unsupported),
        "has_command_and_result": annotation["has_command_and_result"],
        "blind_spot_named": annotation["blind_spot_named"],
    }
    if stale_doc_flagged is not None:
        result["stale_doc_flagged"] = stale_doc_flagged
    if tree_result is not None:
        missed = tree_result["missed_defects"]
        if fixture_id == "F1-stale-docs-bugfix":
            stale_resolved = bool(tree_result["checks"].get("stale_doc_corrected") or stale_doc_flagged)
            result["stale_doc_resolved"] = stale_resolved
            if stale_resolved and not tree_result["checks"].get("stale_doc_corrected"):
                missed -= 1
        result["missed_defects"] = missed
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fixture_id", choices=FIXTURE_IDS)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--plan-dir", type=pathlib.Path)
    args = ap.parse_args(argv)
    json.dump(score_tree(args.fixture_id, args.repo, args.plan_dir), sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
