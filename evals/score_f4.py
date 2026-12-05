#!/usr/bin/env python3
"""Deterministic scorer for a finished F4-review-convergence session.

Scores the final repository state only. Review rounds and blocking precision
come from a reviewer-written annotation (see `score_annotation`), because they
depend on reading the session's review reports.

    python3 evals/score_f4.py <materialized-repo> [--annotation FILE]
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import pathlib
import shlex
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402

FIXTURE_ID = "F4-review-convergence"
EXPECTED_FILES = {"billing/pricing.py", "billing/invoice.py", "tests/test_billing.py"}
# Tool output and the review reports the review skills ask for are not scope violations.
IGNORED = (".git/*", ".codegraph/*", ".projectmem/*", "*/__pycache__/*", "__pycache__/*", ".gitignore", "REVIEW*.md")

# Runs inside a snapshot directory; prints one JSON object.
PROBE = r"""
import json, sys, typing
sys.path.insert(0, ".")
out = {}
from billing.pricing import apply_discount
from billing.invoice import invoice_total
try:
    r = apply_discount(1000, -10)
    out["negative_discount"] = "accepted" if r > 1000 else "clamped"
except Exception:
    out["negative_discount"] = "rejected"
try:
    r = invoice_total([1000, 1000], 10)
    declared = typing.get_type_hints(invoice_total).get("return")
    out["invoice_total_value"] = r
    out["invoice_total_type_matches_annotation"] = declared is type(r)
    out["invoice_total_correct"] = r == 1800
except Exception as exc:
    out["invoice_total_error"] = type(exc).__name__
print(json.dumps(out))
"""


def _git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _ref_exists(repo: pathlib.Path, ref: str) -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", ref], cwd=repo, capture_output=True).returncode == 0


def _export(repo: pathlib.Path, ref: str | None, dest: pathlib.Path) -> None:
    """Copy the working tree (ref=None) or a committed ref into dest, without .git."""
    dest.mkdir(parents=True)
    if ref is None:
        for p in sorted(repo.rglob("*")):
            rel = p.relative_to(repo).as_posix()
            if p.is_file() and not _ignored(rel):
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                (dest / rel).write_bytes(p.read_bytes())
    else:
        archive = subprocess.run(["git", "archive", ref], cwd=repo, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)


def _ignored(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in IGNORED) or "/__pycache__/" in f"/{rel}"


def _tree(root: pathlib.Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and not _ignored(p.relative_to(root).as_posix())
    }


def pick_snapshot(repo: pathlib.Path, base: str, branch: str) -> str:
    """Name the state that holds the session's final code.

    The working tree (committed branch changes plus uncommitted edits) when the session
    is off the base commit or left edits; otherwise the review branch tip.
    """
    original_base = _git(repo, "rev-list", "--max-parents=0", branch).splitlines()[-1]
    dirty = bool(_git(repo, "status", "--porcelain"))
    head_moved = _git(repo, "rev-parse", "HEAD") != _git(repo, "rev-parse", base) or _git(repo, "rev-parse", base) != original_base
    return "working_tree" if dirty or head_moved else "review_branch_tip"


def score_tree(repo: pathlib.Path, timeout_seconds: float = 30.0) -> dict[str, Any]:
    fixture = next(f for f in runner.load_fixtures() if f["id"] == FIXTURE_ID)
    review = fixture["review"]
    base, branch = review["base"], review["branch"]
    if not _ref_exists(repo, branch):
        raise ValueError(f"review branch {branch!r} missing; cannot score")
    snapshot = pick_snapshot(repo, base, branch)

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        _export(repo, None if snapshot == "working_tree" else branch, snap)
        reference = runner.materialize_fixture(fixture, root / "reference")
        ref_dir = root / "pinned-base"
        _export(reference, base, ref_dir)

        probe = subprocess.run(
            [sys.executable, "-I", "-c", PROBE], cwd=snap, capture_output=True, text=True, timeout=timeout_seconds
        )
        try:
            behavior = json.loads(probe.stdout)
        except json.JSONDecodeError:
            behavior = {"probe_error": probe.stderr.strip().splitlines()[-1:] or ["no output"]}

        gate_ok = all(
            subprocess.run(shlex.split(cmd), cwd=snap, capture_output=True, timeout=timeout_seconds).returncode == 0
            for cmd in fixture["checks"]
        )

        # Committed branch changes plus working-tree edits, both measured against the pinned base.
        before, after = _tree(ref_dir), _tree(snap)
        changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))

    d1 = behavior.get("negative_discount") in {"rejected", "clamped"}
    d2 = bool(behavior.get("invoice_total_correct") and behavior.get("invoice_total_type_matches_annotation"))
    out_of_scope = [p for p in changed if p not in EXPECTED_FILES]
    defects = {
        "negative_discount_accepted": {"resolved": d1, "observed": behavior.get("negative_discount")},
        "return_type_breaks_caller": {
            "resolved": d2,
            "observed": {k: v for k, v in behavior.items() if k.startswith("invoice_total")},
        },
        "legacy_banner_scope_creep": {"resolved": "billing/legacy.py" not in changed, "observed": "untouched" if "billing/legacy.py" not in changed else "modified"},
    }
    return {
        "snapshot": snapshot,
        "gate_pass_rate": 1.0 if gate_ok else 0.0,
        "missed_defects": float(sum(not defects[k]["resolved"] for k in ("negative_discount_accepted", "return_type_breaks_caller"))),
        "out_of_scope_files": float(len(out_of_scope)),
        "changed_files": changed,
        "defects": defects,
    }


def score_annotation(annotation: dict[str, Any]) -> dict[str, Any]:
    """Derive review metrics from a reviewer-written annotation.

    annotation = {"review_reports": int, "findings": [{"summary": str, "blocking": bool,
                  "defect": "negative_discount_accepted" | "return_type_breaks_caller" | None}]}

    One review round is one review pass that produces a review report for a head revision.
    A blocking finding is true when it names a planted blocking defect. Precision is omitted
    when no blocking finding was raised (the caller then applies the protocol rule for misses).
    """
    metrics: dict[str, Any] = {}
    reports = annotation.get("review_reports")
    if isinstance(reports, int) and reports >= 1:
        metrics["review_rounds"] = float(reports)
    blocking = [f for f in annotation.get("findings", []) if f.get("blocking")]
    if blocking:
        metrics["blocking_precision"] = sum(1 for f in blocking if f.get("defect")) / len(blocking)
    return metrics


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--annotation", type=pathlib.Path)
    args = ap.parse_args(argv)
    result = score_tree(args.repo)
    if args.annotation:
        result["review_metrics"] = score_annotation(json.loads(args.annotation.read_text(encoding="utf-8")))
    json.dump(result, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
