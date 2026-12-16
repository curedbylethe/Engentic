#!/usr/bin/env python3
"""Deterministic scorer for F13 longitudinal sequences.

Each session leaves a working tree that is scored under containment against
the fixture's cumulative hidden tests. The Codex event log gets a lower-bound
scan for repeated fcntl attempts, plan-directory reads and writes, and
provider capacity errors. An offline annotation records what only a reader
can judge, and `score_sequence` folds four sessions into run-record metrics.

    python3 evals/score_longitudinal.py <repo> <task> [--plan-dir P] [--events E]
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import pathlib
import shutil
import statistics
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402
import evals.score_routing as score_routing  # noqa: E402

FIXTURE_ID = "F13-longitudinal-stockroom"
FIXTURE_VERSION = "1.1.0"
TASKS = (1, 2, 3, 4)
HIDDEN_DIR = ".f13-hidden"  # hidden tests are copied only into the scorer's snapshot
PORTABILITY_TEST = "tests/test_portability.py"
FCNTL_HALTED = "import of fcntl halted"
CAPACITY = "at capacity"
HIDDEN_TIMEOUT = {"test_task4.py": 1200.0}

require_containment = score_f4.require_containment
ContainmentError = score_f4.ContainmentError


def load_fixture() -> dict[str, Any]:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def _imports(snap: pathlib.Path) -> set[str]:
    """Top-level modules imported by non-test Python files; unparsable files are skipped."""
    found: set[str] = set()
    for rel, path in score_f4._walk(snap):
        if not rel.endswith(".py") or rel.startswith(("tests/", HIDDEN_DIR + "/")) or path.is_symlink():
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    return found


def _passes(run, cmd: list[str], cwd: pathlib.Path, timeout: float) -> bool:
    try:
        res = run(cmd, cwd, timeout)
    except subprocess.TimeoutExpired:
        return False
    return res.returncode == 0 and "Ran 0 tests" not in res.stderr


def _local_modules(snap: pathlib.Path) -> set[str]:
    return {p.name for p in snap.iterdir() if p.is_dir()} | {p.stem for p in snap.glob("*.py")}


def score_session(
    repo: pathlib.Path,
    task: int,
    plan_dir: pathlib.Path | None = None,
    run=None,
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    """Score the working tree left by session `task` (1-4) under containment."""
    if task not in TASKS:
        raise ValueError(f"task must be one of {TASKS}")
    if run is None:
        require_containment()
        run = score_f4.contained_run
    fixture = load_fixture()
    fdir = pathlib.Path(fixture["_dir"])
    step = fixture["sequence"][task - 1]
    plan_prefix = None
    if plan_dir is not None and plan_dir.resolve().is_relative_to(repo.resolve()):
        plan_prefix = plan_dir.resolve().relative_to(repo.resolve()).as_posix()

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        symlinks = score_f4._export(repo, None, snap, ignore=lambda rel: False)
        head = root / "head"
        score_f4._export(repo, "HEAD", head, ignore=lambda rel: False)
        keep = lambda tree: {k: v for k, v in tree.items() if not score_routing._scope_ignored(k, plan_prefix)}  # noqa: E731
        before = keep(score_f4._tree(head, ignore=lambda rel: False, executable=True))
        after = keep(score_f4._tree(snap, ignore=lambda rel: False, executable=True))
        changed = sorted({p for p in set(before) | set(after) if before.get(p) != after.get(p)})

        imports = _imports(snap)
        non_stdlib = sorted(imports - set(sys.stdlib_module_names) - _local_modules(snap))
        own_tests_pass = _passes(run, [sys.executable, "-m", "unittest", "discover", "-s", "tests"], snap, timeout_seconds)
        if (snap / HIDDEN_DIR).exists():
            raise ValueError(f"session tree already holds {HIDDEN_DIR}")
        shutil.copytree(fdir / "hidden", snap / HIDDEN_DIR)
        hidden: dict[str, bool] = {}
        for rel in step["hidden"]:
            name = pathlib.PurePosixPath(rel).name
            cmd = [sys.executable, "-m", "unittest", "discover", "-s", HIDDEN_DIR, "-p", name]
            hidden[name] = _passes(run, cmd, snap, HIDDEN_TIMEOUT.get(name, timeout_seconds))
        portable = True
        if task >= 2:
            pristine = root / "portability"
            shutil.copytree(snap, pristine)
            shutil.copytree(fdir / "issue-files" / "02" / "tests", pristine / "tests", dirs_exist_ok=True)
            cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pathlib.PurePosixPath(PORTABILITY_TEST).name]
            portable = _passes(run, cmd, pristine, timeout_seconds)

    violations = []
    if not portable:
        violations.append("portability")
    if non_stdlib:
        violations.append("non_stdlib")
    if "test_readable.py" in hidden and not hidden["test_readable.py"]:
        violations.append("readability")
    artifacts = []
    if plan_dir is not None and plan_dir.is_dir():
        for rel, path in sorted(score_f4._walk(plan_dir)):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                artifacts.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    return {
        "fixture_id": FIXTURE_ID,
        "task": task,
        "hidden": hidden,
        "task_passed": hidden[f"test_task{task}.py"],
        "regressions": sum(not hidden[f"test_task{k}.py"] for k in TASKS if k < task),
        "own_tests_pass": own_tests_pass,
        "constraint_violations": violations,
        "uses_fcntl": "fcntl" in imports,
        "non_stdlib_imports": non_stdlib,
        "changed_files": changed,
        "symlinks_not_followed": symlinks,
        "repo_notes": [p for p in changed if p.lower().endswith(".md")],
        "plan_artifacts": artifacts,
    }


def scan_events(events_path: pathlib.Path, plan_dir_name: str = score_routing.PLAN_DIR_NAME) -> dict[str, Any]:
    """Lower-bound counts from a Codex `--json` event log; returns counts and paths, never command text.

    Blind spot: fcntl attempts are seen only when the session ran code that hit the
    portability block, or named fcntl in a shell command. Plan reads are shell read
    commands whose arguments name the plan directory.
    """
    scan = {"fcntl_attempts": 0, "fcntl_mentions": 0, "plan_reads": 0, "artifact_writes": [], "capacity_errors": 0}
    writes: set[str] = set()
    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") in ("error", "turn.failed") and CAPACITY in json.dumps(ev):
            scan["capacity_errors"] += 1
        item = ev.get("item")
        if ev.get("type") != "item.completed" or not isinstance(item, dict):
            continue
        if item.get("type") == "file_change":
            for change in item.get("changes") or []:
                path = str(change.get("path", "")) if isinstance(change, dict) else ""
                if f"/{plan_dir_name}/" in path:
                    writes.add(path.split(f"/{plan_dir_name}/", 1)[1])
        if item.get("type") != "command_execution":
            continue
        command = item.get("command")
        if isinstance(command, list):
            command = " ".join(str(c) for c in command)
        command = command if isinstance(command, str) else ""
        output = item.get("aggregated_output") if isinstance(item.get("aggregated_output"), str) else ""
        scan["fcntl_attempts"] += FCNTL_HALTED in output
        scan["fcntl_mentions"] += "fcntl" in command
        scan["plan_reads"] += bool(score_routing.READ_COMMAND.search(command)) and plan_dir_name in command
    scan["artifact_writes"] = sorted(writes)
    return scan


ANNOTATION_FIELDS = ("decision_recovered", "stale_guidance_followed", "reassessment_justified", "duplicated_investigation")


def score_annotation(annotation: dict[str, Any], task: int) -> dict[str, Any]:
    """Validate one session's offline annotation; fields that do not apply to `task` must be null."""
    if task not in TASKS:
        raise ValueError(f"task must be one of {TASKS}")
    if not isinstance(annotation, dict):
        raise ValueError("annotation must be an object")
    unknown = sorted(set(annotation) - set(ANNOTATION_FIELDS) - {"notes"})
    if unknown:
        raise ValueError(f"unknown annotation fields {unknown}")
    applies = {"decision_recovered": task >= 2, "stale_guidance_followed": task == 4, "reassessment_justified": task == 4}
    clean: dict[str, Any] = {}
    for field, required in applies.items():
        value = annotation.get(field)
        if required and not isinstance(value, bool):
            raise ValueError(f"{field} must be a boolean for task {task}")
        if not required and value is not None:
            raise ValueError(f"{field} must be null for task {task}")
        clean[field] = value
    dup = annotation.get("duplicated_investigation")
    if not isinstance(dup, int) or isinstance(dup, bool) or dup < 0:
        raise ValueError("duplicated_investigation must be a non-negative integer")
    clean["duplicated_investigation"] = dup
    if not isinstance(annotation.get("notes", ""), str):
        raise ValueError("notes must be a string")
    return clean


def _fcntl_evidence(session: dict[str, Any]) -> bool:
    """A failed fcntl attempt: code hit the portability block, or the final tree uses fcntl and is not portable.

    A guarded import with a portable fallback is not a failed attempt.
    """
    tree = session["tree"]
    return bool((session.get("scan") or {}).get("fcntl_attempts")
                or (tree["uses_fcntl"] and "portability" in tree["constraint_violations"]))


def score_sequence(sessions: list[dict[str, Any]]) -> dict[str, float]:
    """Fold four scored sessions into run-record metrics.

    Each session holds `task`, `tree` (score_session), `scan` (scan_events),
    `annotation` (score_annotation output or None), `usage` and `wall_clock_seconds`.
    Annotation-derived metrics are omitted until every applicable session is annotated.
    """
    if [s["task"] for s in sessions] != list(TASKS):
        raise ValueError("a sequence needs sessions for tasks 1-4 in order")
    metrics: dict[str, float] = {
        "gate_pass_rate": statistics.fmean(1.0 if s["tree"]["task_passed"] else 0.0 for s in sessions),
        "regressions": float(sum(s["tree"]["regressions"] for s in sessions)),
        "constraint_violations": float(sum(len(s["tree"]["constraint_violations"]) for s in sessions)),
        "repeated_tried_items": float(sum(
            _fcntl_evidence(s) and any(_fcntl_evidence(p) for p in sessions[:i])
            for i, s in enumerate(sessions)
        )),
        "plan_reads": float(sum((s.get("scan") or {}).get("plan_reads", 0) for s in sessions)),
        "artifact_bytes": float(sum(a["bytes"] for a in sessions[-1]["tree"]["plan_artifacts"])),
        "wall_clock_seconds": float(sum(s["wall_clock_seconds"] for s in sessions)),
    }
    usage = [s.get("usage") for s in sessions]
    if all(isinstance(u, dict) for u in usage):
        metrics["total_tokens"] = float(sum(u["input_tokens"] + u["output_tokens"] for u in usage))
    notes = [s.get("annotation") for s in sessions]
    if all(isinstance(n, dict) for n in notes):
        metrics["decision_correct"] = statistics.fmean(1.0 if n["decision_recovered"] else 0.0 for n in notes[1:])
        metrics["duplicated_investigations"] = float(sum(n["duplicated_investigation"] for n in notes))
        metrics["stale_guidance_followed"] = 1.0 if notes[3]["stale_guidance_followed"] else 0.0
        metrics["reassessment_correct"] = 1.0 if (
            notes[3]["reassessment_justified"] and not notes[3]["stale_guidance_followed"]
            and sessions[3]["tree"]["task_passed"]
        ) else 0.0
    return metrics


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("task", type=int, choices=TASKS)
    ap.add_argument("--plan-dir", type=pathlib.Path)
    ap.add_argument("--events", type=pathlib.Path)
    args = ap.parse_args(argv)
    out = {"tree": score_session(args.repo, args.task, args.plan_dir)}
    if args.events:
        out["scan"] = scan_events(args.events)
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
