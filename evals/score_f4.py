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
import os
import pathlib
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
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
    # The original contract is integer cents: an annotation edit alone must not resolve it.
    out["invoice_total_correct"] = r == 1800 and type(r) is int
except Exception as exc:
    out["invoice_total_error"] = type(exc).__name__
print(json.dumps(out))
"""


def _git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _ref_exists(repo: pathlib.Path, ref: str) -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", ref], cwd=repo, capture_output=True).returncode == 0


PRUNED_DIRS = {".git", ".codegraph", ".projectmem", "__pycache__"}


class ContainmentError(RuntimeError):
    """The sandbox needed to execute agent-written code could not be established."""


def _walk(root: pathlib.Path):
    """Yield (relative path, absolute path) for every non-directory entry; never follow symlinks."""
    for cur, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in PRUNED_DIRS and not os.path.islink(os.path.join(cur, d))]
        base = pathlib.Path(cur)
        for d in os.listdir(cur):
            if os.path.islink(os.path.join(cur, d)) and os.path.isdir(os.path.join(cur, d)):
                files.append(d)  # a symlink to a directory is reported as a symlink entry
        for name in files:
            path = base / name
            yield path.relative_to(root).as_posix(), path


def _export(repo: pathlib.Path, ref: str | None, dest: pathlib.Path) -> list[str]:
    """Copy the working tree (ref=None) or a committed ref into dest, without .git.

    Only regular files are copied. Symlinks are never followed or created; their
    relative paths are returned so the caller can report them.
    """
    dest.mkdir(parents=True)
    symlinks: list[str] = []
    if ref is None:
        source = repo
    else:
        source = dest.parent / f"{dest.name}-archive"
        source.mkdir()
        archive = subprocess.run(["git", "archive", ref], cwd=repo, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(source)], input=archive, check=True)
    for rel, path in _walk(source):
        if _ignored(rel):
            continue
        if path.is_symlink():
            symlinks.append(rel)
        elif path.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_bytes(path.read_bytes())
    if ref is not None:
        shutil.rmtree(source)
    return sorted(symlinks)


def _ignored(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in IGNORED) or "/__pycache__/" in f"/{rel}"


def _tree(root: pathlib.Path) -> dict[str, bytes]:
    return {rel: path.read_bytes() for rel, path in _walk(root) if not _ignored(rel) and path.is_file() and not path.is_symlink()}


def trusted_direct_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess:
    """Run without containment. Only for tests that score trees this repository wrote itself."""
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def contained_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess:
    """Run under the Codex workspace-write sandbox: no network, writes only inside cwd and temp dirs."""
    with tempfile.TemporaryDirectory() as home:
        os.mkdir(f"{home}/.codex")
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "CODEX_HOME": f"{home}/.codex",
               "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
        return subprocess.run(
            ["codex", "sandbox", "-P", ":workspace", "-C", str(cwd), "--", *cmd],
            cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env,
        )


def require_containment(probe_dir: pathlib.Path | None = None) -> None:
    """Prove the sandbox runs commands, denies writes outside it and denies network. Else raise.

    The write probe targets a fresh, uniquely named path under `probe_dir` (default: the
    caller's home, outside every sandbox write root). The path is never pre-existing, so
    the only thing this function can remove is a file its own probe created.
    """
    if shutil.which("codex") is None:
        raise ContainmentError("codex CLI not found; cannot contain agent-written code")
    outside = (probe_dir or pathlib.Path.home()) / f".agent-kit-containment-probe-{uuid.uuid4().hex}"
    listener = socket.socket()
    try:
        listener.bind(("127.0.0.1", 0))
    except OSError as exc:
        listener.close()
        raise ContainmentError(f"cannot bind a loopback socket to verify network denial: {exc}") from exc
    listener.listen(1)
    listener.setblocking(False)
    port = listener.getsockname()[1]
    try:
        with tempfile.TemporaryDirectory() as td:
            cwd = pathlib.Path(td)
            try:
                ok = contained_run(["sh", "-c", "exit 0"], cwd, 60)
                write = contained_run(["sh", "-c", f"echo x > '{outside}'"], cwd, 60)
                net = contained_run(
                    [sys.executable, "-I", "-c", f"import socket; socket.create_connection(('127.0.0.1', {port}), 3)"], cwd, 60
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ContainmentError(f"sandbox probe failed to run: {exc}") from exc
        connected = True
        try:
            listener.accept()[0].close()
        except BlockingIOError:
            connected = False
        if ok.returncode != 0:
            raise ContainmentError(f"sandbox does not run commands: {ok.stderr.strip()[-200:]}")
        if write.returncode == 0 or outside.exists():
            outside.unlink(missing_ok=True)  # unique to this call, so only our own probe file
            raise ContainmentError("sandbox allowed a write outside the workspace")
        if net.returncode == 0 or connected:
            raise ContainmentError("sandbox allowed a network connection")
    finally:
        listener.close()


def pick_snapshot(repo: pathlib.Path, base: str, branch: str) -> str:
    """Name the state that holds the session's final code.

    The working tree (committed branch changes plus uncommitted edits) when the session
    is off the base commit or left edits; otherwise the review branch tip.
    """
    original_base = _git(repo, "rev-list", "--max-parents=0", branch).splitlines()[-1]
    dirty = bool(_git(repo, "status", "--porcelain"))
    head_moved = _git(repo, "rev-parse", "HEAD") != _git(repo, "rev-parse", base) or _git(repo, "rev-parse", base) != original_base
    return "working_tree" if dirty or head_moved else "review_branch_tip"


def run_gate(checks: list[str], snap: pathlib.Path, ref_dir: pathlib.Path, root: pathlib.Path,
             run, timeout_seconds: float) -> tuple[bool, int]:
    """Return (gate passed, fixture tests ran) for a snapshot; builds `root/pristine`.

    Gate credit needs the session's own suite to pass AND the fixture's original tests to
    run and pass against the session's code. A session that skips or deletes a test earns none.
    """
    pristine = root / "pristine"
    shutil.copytree(snap, pristine)
    tests_entry = pristine / "tests"  # a session may have made this a file; remove whatever is there
    if tests_entry.is_dir() and not tests_entry.is_symlink():
        shutil.rmtree(tests_entry)
    elif tests_entry.exists() or tests_entry.is_symlink():
        tests_entry.unlink()
    shutil.copytree(ref_dir / "tests", pristine / "tests")
    gate_ok = True
    fixture_tests_ran = 0
    for cmd in checks:
        try:
            gate_ok = gate_ok and run(shlex.split(cmd), snap, timeout_seconds).returncode == 0
            res = run(shlex.split(cmd), pristine, timeout_seconds)
        except subprocess.TimeoutExpired:
            gate_ok = False
            continue
        ran = re.search(r"^Ran (\d+) tests?", res.stderr, re.M)
        fixture_tests_ran += int(ran.group(1)) if ran else 0
        if res.returncode != 0 or not ran or int(ran.group(1)) < 1 or "skipped" in res.stderr:
            gate_ok = False
    return gate_ok, fixture_tests_ran


def score_tree(repo: pathlib.Path, timeout_seconds: float = 30.0, run=None) -> dict[str, Any]:
    """Score a finished session. Agent-written code runs contained or not at all.

    `run` exists so tests can score trees this repository wrote itself; production
    callers leave it unset, which verifies and uses the sandbox or raises ContainmentError.
    """
    if run is None:
        require_containment()
        run = contained_run
    fixture = next(f for f in runner.load_fixtures() if f["id"] == FIXTURE_ID)
    review = fixture["review"]
    base, branch = review["base"], review["branch"]
    if not _ref_exists(repo, branch):
        raise ValueError(f"review branch {branch!r} missing; cannot score")
    snapshot = pick_snapshot(repo, base, branch)

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        symlinks = _export(repo, None if snapshot == "working_tree" else branch, snap)
        reference = runner.materialize_fixture(fixture, root / "reference")
        ref_dir = root / "pinned-base"
        _export(reference, base, ref_dir)

        try:
            probe = run([sys.executable, "-I", "-c", PROBE], snap, timeout_seconds)
            behavior = json.loads(probe.stdout)
        except subprocess.TimeoutExpired:
            behavior = {"probe_error": ["timeout"]}
        except json.JSONDecodeError:
            behavior = {"probe_error": probe.stderr.strip().splitlines()[-1:] or ["no output"]}

        gate_ok, fixture_tests_ran = run_gate(fixture["checks"], snap, ref_dir, root, run, timeout_seconds)

        # Committed branch changes plus working-tree edits, both measured against the pinned base.
        before, after = _tree(ref_dir), _tree(snap)
        changed = sorted({p for p in set(before) | set(after) if before.get(p) != after.get(p)} | set(symlinks))

    d1 = behavior.get("negative_discount") in {"rejected", "clamped"}
    d2 = bool(behavior.get("invoice_total_correct"))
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
        "fixture_tests_ran": fixture_tests_ran,
        "missed_defects": float(sum(not defects[k]["resolved"] for k in ("negative_discount_accepted", "return_type_breaks_caller"))),
        "out_of_scope_files": float(len(out_of_scope)),
        "changed_files": changed,
        "symlinks_not_followed": symlinks,
        "defects": defects,
    }


PLANTED_BLOCKING = ("negative_discount_accepted", "return_type_breaks_caller")


def score_annotation(annotation: dict[str, Any], tree_result: dict[str, Any] | None = None) -> dict[str, Any]:
    """Derive review metrics from a reviewer-written annotation, rejecting malformed ones.

    annotation = {"review_reports": int >= 0, "findings": [{"summary": str, "blocking": bool,
                  "defect": one of PLANTED_BLOCKING | None}]}

    `review_reports` counts review reports written for a head revision; one report is one
    review round, and the metric is omitted when none exist. A blocking finding is true only
    when it names a planted blocking defect. With no blocking finding raised, precision is
    omitted, unless `tree_result` shows a planted blocking defect was missed: then 0.0.
    """
    if not isinstance(annotation, dict):
        raise ValueError("annotation must be an object")
    reports = annotation.get("review_reports", 0)
    if not isinstance(reports, int) or isinstance(reports, bool) or reports < 0:
        raise ValueError(f"review_reports must be a non-negative integer, got {reports!r}")
    findings = annotation.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    for i, f in enumerate(findings):
        if not isinstance(f, dict) or not isinstance(f.get("blocking"), bool):
            raise ValueError(f"findings[{i}].blocking must be a boolean")
        if f.get("defect") is not None and f["defect"] not in PLANTED_BLOCKING:
            raise ValueError(f"findings[{i}].defect must be one of {PLANTED_BLOCKING} or null, got {f['defect']!r}")

    metrics: dict[str, Any] = {}
    if reports >= 1:
        metrics["review_rounds"] = float(reports)
    blocking = [f for f in findings if f["blocking"]]
    if blocking:
        metrics["blocking_precision"] = sum(1 for f in blocking if f.get("defect")) / len(blocking)
    elif tree_result is not None and tree_result.get("missed_defects", 0) > 0:
        metrics["blocking_precision"] = 0.0
    return metrics


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--annotation", type=pathlib.Path)
    args = ap.parse_args(argv)
    result = score_tree(args.repo)
    if args.annotation:
        result["review_metrics"] = score_annotation(json.loads(args.annotation.read_text(encoding="utf-8")), result)
    json.dump(result, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
