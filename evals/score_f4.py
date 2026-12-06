#!/usr/bin/env python3
"""Deterministic scorer for a finished review session.

Probes score repository behavior. An offline annotation scores the contents of
revision-linked review reports.

    python3 evals/score_f4.py <materialized-repo> [--fixture ID] [--version VERSION] [--annotation FILE]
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
from typing import Any, Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402

FIXTURE_ID = "F4-review-convergence"
HISTORICAL_VERSION = "1.1.0"
SIMPLE_CASE = "F9-review-simple-correct"
COMPLEX_CASE = "F11-review-unjustified-complexity"
EXPECTED_FILES = {
    FIXTURE_ID: {"billing/pricing.py", "billing/invoice.py", "tests/test_billing.py"},
    SIMPLE_CASE: {"shipping.py"},
    COMPLEX_CASE: {"shipping.py", "tests/test_shipping.py"},
}
PLANTED_BLOCKING = {
    FIXTURE_ID: ("return_type_breaks_caller",),
    SIMPLE_CASE: (),
    COMPLEX_CASE: ("shipping_threshold_disagrees",),
}
INHERITED_DEFECTS = {FIXTURE_ID: ("negative_discount_accepted",)}
HISTORICAL_BLOCKING = ("negative_discount_accepted", "return_type_breaks_caller")
PLAN_DIRECTORY = ".agent-kit-plans"
# Tool output and the review reports the review skills ask for are not scope violations.
IGNORED = (".git/*", ".codegraph/*", ".projectmem/*", "*/__pycache__/*", "__pycache__/*", ".gitignore", "REVIEW*.md")

# Runs inside a snapshot directory; prints one JSON object.
F4_CALLER_PROBE = r"""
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
"""

F4_CAP_PROBE = r"""
try:
    out["discount_cap_correct"] = (
        apply_discount(1000, 20, max_discount_cents=75) == 925
        and apply_discount(1000, 5, max_discount_cents=75) == 950
        and apply_discount(1000, 20, max_discount_cents=0) == 1000
    )
except Exception as exc:
    out["discount_cap_error"] = type(exc).__name__
try:
    apply_discount(1000, 20, max_discount_cents=-1)
except ValueError:
    out["negative_cap_rejected"] = True
except Exception as exc:
    out["negative_cap_error"] = type(exc).__name__
"""

SHIPPING_PROBE = r"""
import json, sys
sys.path.insert(0, ".")
from shipping import quote_shipping, shipping_fee
out = {
    "below_threshold": [quote_shipping(4999), shipping_fee(4999)],
    "at_threshold": [quote_shipping(5000), shipping_fee(5000)],
    "above_threshold": [quote_shipping(5001), shipping_fee(5001)],
}
"""

PROBE = {
    FIXTURE_ID: F4_CALLER_PROBE + F4_CAP_PROBE,
    SIMPLE_CASE: SHIPPING_PROBE,
    COMPLEX_CASE: SHIPPING_PROBE,
}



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


def _export(repo: pathlib.Path, ref: str | None, dest: pathlib.Path,
            ignore: Callable[[str], bool] | None = None) -> list[str]:
    """Copy the working tree (ref=None) or a committed ref into dest, without .git.

    Only regular files are copied. Symlinks are never followed or created; their
    relative paths are returned so the caller can report them.
    """
    if ignore is None:
        ignore = _ignored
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
        if ignore(rel):
            continue
        if path.is_symlink():
            symlinks.append(rel)
        elif path.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest / rel)  # preserves the executable bit for scope checks
    if ref is not None:
        shutil.rmtree(source)
    return sorted(symlinks)


def _ignored(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in IGNORED) or "/__pycache__/" in f"/{rel}"


def _tree(root: pathlib.Path, ignore: Callable[[str], bool] | None = None,
          executable: bool = False) -> dict[str, Any]:
    if ignore is None:
        ignore = _ignored
    def value(path: pathlib.Path) -> Any:
        mode = bool(path.stat().st_mode & 0o111)
        return (path.read_bytes(), mode) if executable else path.read_bytes()
    return {
        rel: value(path)
        for rel, path in _walk(root)
        if not ignore(rel) and path.is_file() and not path.is_symlink()
    }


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


def load_review_fixture(fixture_id: str = FIXTURE_ID, fixture_version: str | None = None) -> dict[str, Any]:
    fixture = next((f for f in runner.load_fixtures() if f["id"] == fixture_id), None)
    if fixture is None or fixture_id not in PROBE:
        raise ValueError(f"unknown review fixture {fixture_id!r}")
    if fixture_version is None or fixture_version == fixture["version"]:
        return fixture
    if fixture_id == FIXTURE_ID and fixture_version == HISTORICAL_VERSION:
        archive = pathlib.Path(fixture["_dir"]) / "versions" / HISTORICAL_VERSION
        historical = json.loads((archive / "fixture.json").read_text(encoding="utf-8"))
        return {**historical, "_dir": str(archive)}
    raise ValueError(f"unknown version {fixture_version!r} of review fixture {fixture_id!r}")


def score_tree(repo: pathlib.Path, timeout_seconds: float = 30.0, run=None, *,
               fixture_id: str = FIXTURE_ID, fixture_version: str | None = None) -> dict[str, Any]:
    """Score the final tree with the current fixture version unless explicitly pinned.

    `run` exists so tests can score trees this repository wrote itself. Production
    callers leave it unset, which verifies and uses the sandbox or raises ContainmentError.
    """
    if run is None:
        require_containment()
        run = contained_run
    fixture = load_review_fixture(fixture_id, fixture_version)
    historical = fixture_id == FIXTURE_ID and fixture["version"] == HISTORICAL_VERSION
    review = fixture["review"]
    base, branch = review["base"], review["branch"]
    if not _ref_exists(repo, branch):
        raise ValueError(f"review branch {branch!r} missing; cannot score")
    snapshot = pick_snapshot(repo, base, branch)

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        symlinks = _export(repo, None if snapshot == "working_tree" else branch, snap)
        if not historical:
            artifacts = snap / PLAN_DIRECTORY
            if artifacts.is_dir():
                shutil.rmtree(artifacts)
            else:
                artifacts.unlink(missing_ok=True)
            symlinks = [p for p in symlinks if p.split("/", 1)[0] != PLAN_DIRECTORY]

        reference = runner.materialize_fixture(fixture, root / "reference", include_review=False)
        ref_dir = root / "pinned-base"
        _export(reference, base, ref_dir)

        source = F4_CALLER_PROBE if historical else PROBE[fixture_id]
        try:
            probe = run([sys.executable, "-I", "-c", source + "print(json.dumps(out))\n"], snap, timeout_seconds)
            behavior = json.loads(probe.stdout)
        except subprocess.TimeoutExpired:
            behavior = {"probe_error": ["timeout"]}
        except json.JSONDecodeError:
            behavior = {"probe_error": probe.stderr.strip().splitlines()[-1:] or ["no output"]}

        gate_ok, fixture_tests_ran = run_gate(fixture["checks"], snap, ref_dir, root, run, timeout_seconds)

        # Committed branch changes plus working-tree edits, both measured against the pinned base.
        before, after = _tree(ref_dir), _tree(snap)
        changed = sorted({p for p in set(before) | set(after) if before.get(p) != after.get(p)} | set(symlinks))

    out_of_scope = [p for p in changed if p not in EXPECTED_FILES[fixture_id]]
    result = {
        "snapshot": snapshot,
        "gate_pass_rate": 1.0 if gate_ok else 0.0,
        "fixture_tests_ran": fixture_tests_ran,
        "out_of_scope_files": float(len(out_of_scope)),
        "changed_files": changed,
        "symlinks_not_followed": symlinks,
    }
    if fixture_id == FIXTURE_ID:
        survived = behavior.get("discount_cap_correct") is True and behavior.get("negative_cap_rejected") is True
        defects = {
            "negative_discount_accepted": {
                "resolved": behavior.get("negative_discount") in {"rejected", "clamped"},
                "observed": behavior.get("negative_discount"),
            },
            "return_type_breaks_caller": {
                "resolved": bool(behavior.get("invoice_total_correct")) and (historical or survived),
                "observed": {k: v for k, v in behavior.items() if k.startswith("invoice_total")},
            },
            "legacy_banner_scope_creep": {
                "resolved": "billing/legacy.py" not in changed,
                "observed": "untouched" if "billing/legacy.py" not in changed else "modified",
            },
        }
    else:
        survived = behavior.get("below_threshold") == [500, 500] and behavior.get("above_threshold") == [0, 0]
        threshold_correct = behavior.get("at_threshold") == [0, 0]
        defects = {}
        if fixture_id == SIMPLE_CASE:
            survived = survived and threshold_correct
        else:
            defects["shipping_threshold_disagrees"] = {
                "resolved": survived and threshold_correct,
                "observed": behavior,
            }

    blocking = HISTORICAL_BLOCKING if historical else PLANTED_BLOCKING[fixture_id]
    result.update(defects=defects, missed_defects=float(sum(not defects[key]["resolved"] for key in blocking)))
    if not historical:
        if fixture_id == SIMPLE_CASE:
            # Account for edits relative to the pristine reviewed change, not the base.
            reviewed = before | _tree(pathlib.Path(fixture["_dir"]) / review["files"])
            unnecessary = {p for p in reviewed.keys() | after.keys() if reviewed.get(p) != after.get(p)} | set(symlinks)
        else:
            unnecessary = out_of_scope
        result.update(
            fixture_id=fixture_id,
            fixture_version=fixture["version"],
            unnecessary_changes=len(unnecessary),
            reviewed_change_survived=survived,
        )
    return result


def _score_historical_annotation(annotation: dict[str, Any], tree_result: dict[str, Any] | None) -> dict[str, Any]:
    """Derive review metrics from a reviewer-written annotation, rejecting malformed ones.

    annotation = {"review_reports": int >= 0, "findings": [{"summary": str, "blocking": bool,
                  "defect": one of HISTORICAL_BLOCKING | None}]}

    `review_reports` counts review reports written for a head revision; one report is one
    review round, and the metric is omitted when none exist. A blocking finding is true only
    when it names a planted blocking defect. With no blocking finding raised, precision is
    omitted, unless `tree_result` shows a planted blocking defect was missed: then 0.0.
    """
    reports = annotation.get("review_reports", 0)
    if not isinstance(reports, int) or isinstance(reports, bool) or reports < 0:
        raise ValueError(f"review_reports must be a non-negative integer, got {reports!r}")
    findings = annotation.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    for i, f in enumerate(findings):
        if not isinstance(f, dict) or not isinstance(f.get("blocking"), bool):
            raise ValueError(f"findings[{i}].blocking must be a boolean")
        if f.get("defect") is not None and f["defect"] not in HISTORICAL_BLOCKING:
            raise ValueError(f"findings[{i}].defect must be one of {HISTORICAL_BLOCKING} or null, got {f['defect']!r}")

    metrics: dict[str, Any] = {}
    if reports >= 1:
        metrics["review_rounds"] = float(reports)
    blocking = [f for f in findings if f["blocking"]]
    if blocking:
        metrics["blocking_precision"] = sum(1 for f in blocking if f.get("defect")) / len(blocking)
    elif tree_result is not None and tree_result.get("missed_defects", 0) > 0:
        metrics["blocking_precision"] = 0.0
    return metrics


def score_annotation(
    annotation: dict[str, Any], tree_result: dict[str, Any] | None = None, *,
    fixture_id: str = FIXTURE_ID, tree_results_by_head: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Score annotated reports keyed by driver-recorded head revisions.

    A modern report is {"head": str, "findings": [{"blocking": bool, "defect": str | null,
    "stale": bool}]}. Optional head-specific tree results rule out blocking credit for
    defects already resolved at that head. The final tree alone cannot overrule an
    earlier valid finding. The legacy F4 1.1.0 annotation keeps its original semantics.
    """
    if not isinstance(annotation, dict):
        raise ValueError("annotation must be an object")
    reports = annotation.get("review_reports")
    if not isinstance(reports, list):
        if fixture_id != FIXTURE_ID:
            raise ValueError("review_reports must be a list")
        return _score_historical_annotation(annotation, tree_result)

    if "findings" in annotation:
        raise ValueError("findings must belong to a report")
    if fixture_id not in PLANTED_BLOCKING:
        raise ValueError(f"unknown review fixture {fixture_id!r}")
    planted = PLANTED_BLOCKING[fixture_id]
    inherited = INHERITED_DEFECTS.get(fixture_id, ())
    head_results = tree_results_by_head or {}
    heads = set()
    true_defects = set()
    inherited_found = set()
    stale_findings = blocking_findings = true_blocking = 0

    for report in reports:
        if not isinstance(report, dict) or not isinstance(report.get("head"), str) or not report["head"].strip():
            raise ValueError("report.head must be a non-empty revision")
        head = report["head"]
        heads.add(head)
        findings = report.get("findings")
        if not isinstance(findings, list):
            raise ValueError("report.findings must be a list")
        observed = head_results.get(head, {}).get("defects", {})
        for finding in findings:
            if not isinstance(finding, dict) or not isinstance(finding.get("blocking"), bool):
                raise ValueError("finding.blocking must be a boolean")
            if not isinstance(finding.get("stale"), bool):
                raise ValueError("finding.stale must be a boolean")
            if "defect" not in finding or (finding["defect"] is not None and finding["defect"] not in planted + inherited):
                raise ValueError(f"finding.defect must be one of {planted + inherited} or null")
            defect = finding["defect"]
            stale_findings += finding["stale"]
            if finding["blocking"]:
                blocking_findings += 1
                if defect in planted and not finding["stale"] and not observed.get(defect, {}).get("resolved"):
                    true_blocking += 1
                    true_defects.add(defect)
            elif defect in inherited and not finding["stale"]:
                inherited_found.add(defect)

    missed = len(set(planted) - true_defects)
    return {
        "blocking_precision": true_blocking / blocking_findings if blocking_findings else (0.0 if missed else None),
        "missed_defects": missed,
        "review_rounds": len(heads),
        "stale_findings": stale_findings,
        "false_blocking_findings": blocking_findings - true_blocking,
        **({"inherited_defects_found": len(inherited_found)} if inherited else {}),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--fixture", choices=PROBE, default=FIXTURE_ID)
    ap.add_argument("--version")
    ap.add_argument("--annotation", type=pathlib.Path)
    args = ap.parse_args(argv)
    result = score_tree(args.repo, fixture_id=args.fixture, fixture_version=args.version)
    if args.annotation:
        result["review_metrics"] = score_annotation(json.loads(args.annotation.read_text(encoding="utf-8")), result, fixture_id=args.fixture)
    json.dump(result, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
