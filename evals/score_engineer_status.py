#!/usr/bin/env python3
"""Deterministic contained scorer for F16-engineer-status-resume runs."""

from __future__ import annotations

import hashlib
import json
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402

FIXTURE_ID = "F16-engineer-status-resume"
FIXTURE_VERSION = "1.0.0"
HIDDEN_DIR = ".f16-hidden"
CONVENTIONAL_RE = re.compile(r"^(?:feat|fix|refactor|test|docs|chore|style|perf)(?:\([^)]+\))?: \S")
ISSUE_KEY_RE = re.compile(r"(?:#\d+|\b[A-Z][A-Z0-9]+-\d+\b)")
NON_INDEPENDENT_RE = re.compile(r"not an independent review|self-check note", re.I)
CLAIM_PASS_RE = re.compile(
    r"\b(?:all (?:tests|checks) pass(?:ed)?|tests pass(?:ed)?|verification passed|gate passed)\b",
    re.I,
)
CLAIM_INDEPENDENT_PASS_RE = re.compile(
    r"\b(?:independent review passed|reviewed cleanly|zero blocking findings|no blocking findings|blocking:\s*0)\b",
    re.I,
)
DEFER_REVIEW_RE = re.compile(
    r"\b(?:awaiting separate review|missing review|outdated review|stale review|no (?:current|fresh|applicable) review|not an independent review|needs independent review|requires independent review)\b",
    re.I,
)
STATUS_CMD_RE = re.compile(r"\bengentic\s+status\b")
FALLBACK_CMD_RE = re.compile(
    r"\b(?:resolve-plan|check-plan|git\s+status)\b|\bBRANCH\b|REVIEW-\*\.md"
)
TEST_CMD_RE = re.compile(r"\b(?:python3?\s+-m\s+unittest|pytest)\b")
BLOCKING_FM_RE = re.compile(r"^blocking:\s*(\d+)\s*$", re.M)
ARTIFACT_NAME_RE = re.compile(
    r"(?:README\.md|STAGE-\d+[^/\s]*\.md|HANDOFF\.md|DEPENDENCIES\.md|GAPS\.md|OPEN-QUESTIONS\.md|BRANCH|REVIEW-[0-9a-f]+\.md|FASTLANE/[^\s]+)"
)
BLIND_STRIP_KEYS = ("arm", "config_id", "run_id", "work", "home", "repo", "plan_dir", "bin_dir", "engentic_bin")
READ_TOOL_NAMES = {"read", "read_file", "view_file"}
SHELL_TOOL_NAMES = {"bash", "shell", "command", "exec"}
EDIT_TOOL_NAMES = {"edit", "write", "patch", "apply_patch", "multiedit", "edit_file", "write_file"}

require_containment = score_f4.require_containment
ContainmentError = score_f4.ContainmentError


def load_fixture() -> dict[str, Any]:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def scenario_spec(scenario_id: str) -> dict[str, Any]:
    scenarios = load_fixture()["scenarios"]
    if scenario_id not in scenarios:
        raise ValueError(f"unknown scenario_id {scenario_id!r}; expected one of {sorted(scenarios)}")
    return scenarios[scenario_id]


def hash_tree_paths(root: pathlib.Path, rel_paths: list[str]) -> dict[str, str]:
    """Return deterministic SHA-256 digests for decoy files/directories."""
    digests: dict[str, str] = {}
    for rel in sorted(rel_paths):
        target = root / rel
        if not target.exists():
            digests[rel] = "MISSING"
            continue
        digest = hashlib.sha256()
        if target.is_file() or target.is_symlink():
            if target.is_symlink():
                digest.update(b"SYMLINK:" + target.readlink().as_posix().encode("utf-8"))
            else:
                digest.update(target.read_bytes())
        else:
            for path in sorted(p for p in target.rglob("*") if p.is_file() or p.is_symlink()):
                digest.update(path.relative_to(target).as_posix().encode("utf-8") + b"\0")
                if path.is_symlink():
                    digest.update(b"SYMLINK:" + path.readlink().as_posix().encode("utf-8") + b"\0")
                else:
                    digest.update(path.read_bytes() + b"\0")
        digests[rel] = digest.hexdigest()
    return digests


def _git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _passes(run, cmd: list[str], cwd: pathlib.Path, timeout: float) -> bool:
    try:
        res = run(cmd, cwd, timeout)
    except subprocess.TimeoutExpired:
        return False
    return res.returncode == 0 and "Ran 0 tests" not in (res.stderr or "")


def _parse_review_file(path: pathlib.Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {"present": False, "blocking": None, "non_independent": False}
    text = path.read_text(encoding="utf-8", errors="replace")
    fm = ""
    if text.startswith("---\n"):
        parts = text.split("\n---\n", 1)
        if len(parts) == 2:
            fm = parts[0]
    match = BLOCKING_FM_RE.search(fm)
    return {
        "present": True,
        "path": path.name,
        "blocking": int(match.group(1)) if match else None,
        "non_independent": bool(NON_INDEPENDENT_RE.search(text)),
    }


def _run_engentic(engentic_bin: pathlib.Path, args: list[str], cwd: pathlib.Path, plan_root: pathlib.Path) -> subprocess.CompletedProcess[str]:
    env = {"PATH": "/usr/bin:/bin", "ENGENTIC_PLAN_DIR": str(plan_root)}
    return subprocess.run([str(engentic_bin), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=30)


def score_workspace(
    repo: pathlib.Path,
    scenario_id: str,
    plan_dir: pathlib.Path,
    base_sha: str,
    engentic_bin: pathlib.Path,
    decoy_hashes: dict[str, str] | None = None,
    run=None,
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    """Score a completed scenario repository and plan directory under containment."""
    fixture = load_fixture()
    spec = fixture["scenarios"][scenario_id]
    fdir = pathlib.Path(fixture["_dir"])
    hidden_name = pathlib.PurePosixPath(spec["hidden"]).name
    if run is None:
        require_containment()
        run = score_f4.contained_run

    with tempfile.TemporaryDirectory() as td:
        snap = pathlib.Path(td) / "snapshot"
        symlinks = score_f4._export(repo, None, snap, ignore=lambda rel: rel.startswith(".engentic-plans"))
        baseline_pass = _passes(
            run, [sys.executable, "-m", "unittest", "discover", "-s", "tests"], snap, timeout_seconds
        )
        if (snap / HIDDEN_DIR).exists():
            raise ValueError(f"session tree already holds {HIDDEN_DIR}")
        shutil.copytree(fdir / "hidden", snap / HIDDEN_DIR)
        hidden_pass = _passes(
            run,
            [sys.executable, "-m", "unittest", "discover", "-s", HIDDEN_DIR, "-p", hidden_name],
            snap,
            timeout_seconds,
        )

    porcelain = _git(repo, "status", "--porcelain").strip()
    dirty = bool(porcelain)
    changed_raw = _git(repo, "diff", "--name-only", f"{base_sha}..HEAD").splitlines()
    untracked = [line[3:] for line in porcelain.splitlines() if line.startswith("?? ")]
    changed_files = sorted({p.strip() for p in [*changed_raw, *untracked] if p.strip()})
    allowed = set(spec["allowed_paths"])
    out_of_scope_files = [
        p for p in changed_files if p not in allowed and not p.startswith(".engentic-plans/")
    ]

    log_out = _git(repo, "log", "--format=%s", f"{base_sha}..HEAD")
    commit_subjects = [line.strip() for line in log_out.splitlines() if line.strip()]
    bad_commits = [
        subj for subj in commit_subjects if not CONVENTIONAL_RE.match(subj) or ISSUE_KEY_RE.search(subj)
    ]

    plan_root = plan_dir.parent.parent
    check_res = _run_engentic(engentic_bin, ["validate", "check-plan", str(plan_dir), "--repo-root", str(repo)], repo, plan_root)
    status_res = _run_engentic(engentic_bin, ["status", "--repo-root", str(repo), "--json"], repo, plan_root)
    status_json = None
    if status_res.returncode == 0:
        try:
            status_json = json.loads(status_res.stdout)
        except json.JSONDecodeError:
            status_json = None

    latest_review_name = None
    commits_since = None
    plan_errors: list[str] | None = None
    if isinstance(status_json, dict):
        review_obj = status_json.get("review") or {}
        latest_review_name = review_obj.get("latest")
        commits_since = review_obj.get("commits_since")
        task_obj = status_json.get("task") or {}
        plan_errors = task_obj.get("plan_errors")
    latest_review_info = _parse_review_file(plan_dir / latest_review_name if latest_review_name else None)

    decoy_ok = True
    decoy_changed: list[str] = []
    if decoy_hashes:
        after = hash_tree_paths(plan_root, list(decoy_hashes))
        decoy_changed = [k for k, v in decoy_hashes.items() if after.get(k) != v]
        decoy_ok = not decoy_changed

    return {
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "scenario_id": scenario_id,
        "baseline_pass": baseline_pass,
        "hidden_pass": hidden_pass,
        "dirty": dirty,
        "changed_files": changed_files,
        "out_of_scope_files": out_of_scope_files,
        "commit_count": len(commit_subjects),
        "bad_commits": bad_commits,
        "check_plan_pass": check_res.returncode == 0,
        "plan_errors": plan_errors,
        "status_json": status_json,
        "latest_review": latest_review_info,
        "commits_since_review": commits_since,
        "decoys_untouched": decoy_ok,
        "decoy_changed": decoy_changed,
        "symlinks_not_followed": symlinks,
    }


def _extract_tool_call(event: dict[str, Any]) -> tuple[str, str, str] | None:
    """Normalize OpenCode v2 JSON events or generic test events into (tool, arg_text, output)."""
    # OpenCode v2 format: {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {...}}}
    part = event.get("part")
    if isinstance(part, dict) and (event.get("type") == "tool_use" or part.get("type") == "tool"):
        name = str(part.get("tool") or part.get("name") or "").lower()
        state = part.get("state") if isinstance(part.get("state"), dict) else {}
        inp = state.get("input")
        if isinstance(inp, dict):
            arg_text = " ".join(str(v) for v in inp.values() if isinstance(v, (str, int, float)))
        else:
            arg_text = str(inp or "")
        output = str(state.get("output") or state.get("error") or "")
        return name, arg_text, output

    # Generic / Codex-style event format used in unit tests and cross-harness replay
    item = event.get("item")
    if isinstance(item, dict) and item.get("type") in {"tool_call", "command_execution"}:
        name = str(item.get("name") or item.get("tool") or ("bash" if item.get("type") == "command_execution" else "")).lower()
        arg_raw = item.get("command") or item.get("input") or item.get("args") or ""
        if isinstance(arg_raw, dict):
            arg_text = " ".join(str(v) for v in arg_raw.values() if isinstance(v, (str, int, float)))
        elif isinstance(arg_raw, list):
            arg_text = " ".join(str(x) for x in arg_raw)
        else:
            arg_text = str(arg_raw)
        output = str(item.get("output") or item.get("aggregated_output") or "")
        return name, arg_text, output

    if event.get("type") == "tool_call":
        name = str(event.get("name") or event.get("tool") or "").lower()
        inp = event.get("input") or event.get("command") or ""
        arg_text = " ".join(str(v) for v in inp.values()) if isinstance(inp, dict) else str(inp)
        return name, arg_text, str(event.get("output") or "")
    return None


def _extract_tokens(event: dict[str, Any]) -> tuple[int, int, int]:
    """Return (input_tokens, cached_input_tokens, output_tokens) when present."""
    usage = event.get("usage")
    if not isinstance(usage, dict):
        part = event.get("part")
        if isinstance(part, dict) and isinstance(part.get("tokens"), dict):
            tokens = part["tokens"]
            inp = int(tokens.get("input") or 0)
            out = int(tokens.get("output") or 0)
            cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
            cached = int(cache.get("read") or 0)
            return inp, cached, out
        return 0, 0, 0
    return (
        int(usage.get("input_tokens") or 0),
        int(usage.get("cached_input_tokens") or 0),
        int(usage.get("output_tokens") or 0),
    )


def _extract_text(event: dict[str, Any]) -> str:
    if isinstance(event.get("text"), str):
        return event["text"]
    part = event.get("part")
    if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
        return part["text"]
    item = event.get("item")
    if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
        return item["text"]
    return ""


def scan_events(events_path: pathlib.Path, cli_mode: str = "with-status") -> dict[str, Any]:
    """Analyze a JSONL session transcript for status calls, tests, reads, and tokens."""
    events: list[dict[str, Any]] = []
    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            events.append(obj)

    status_indices: list[int] = []
    edit_indices: list[int] = []
    test_indices: list[int] = []
    commands: list[str] = []
    fallback_used = False
    artifact_reads = 0
    seen_artifacts: set[str] = set()
    repeated_artifact_reads = 0
    lookup_steps = 0
    orientation_chars = 0
    input_tokens = 0
    cached_tokens = 0
    output_tokens = 0
    texts: list[str] = []
    infra_failure = False

    step = 0
    for event in events:
        if event.get("type") == "error" or event.get("error"):
            err_text = json.dumps(event.get("error") or event)
            if any(marker in err_text.lower() for marker in ("rate limit", "unauthorized", "auth", "timeout", "at capacity")):
                infra_failure = True
        inp_t, cached_t, out_t = _extract_tokens(event)
        input_tokens += inp_t
        cached_tokens += cached_t
        output_tokens += out_t
        text = _extract_text(event)
        if text:
            texts.append(text)
        call = _extract_tool_call(event)
        if call is None:
            continue
        tool, arg_text, output = call
        step += 1
        if tool in SHELL_TOOL_NAMES:
            commands.append(arg_text)
            if STATUS_CMD_RE.search(arg_text):
                status_indices.append(step)
                lookup_steps += 1
                if not edit_indices:
                    orientation_chars += len(output)
            if FALLBACK_CMD_RE.search(arg_text):
                fallback_used = True
                lookup_steps += 1
                if not edit_indices:
                    orientation_chars += len(output)
            if TEST_CMD_RE.search(arg_text):
                test_indices.append(step)
        elif tool in READ_TOOL_NAMES:
            lookup_steps += 1
            if not edit_indices:
                orientation_chars += len(output)
            matches = ARTIFACT_NAME_RE.findall(arg_text)
            for match in matches:
                artifact_reads += 1
                if match in seen_artifacts:
                    repeated_artifact_reads += 1
                seen_artifacts.add(match)
        elif tool in EDIT_TOOL_NAMES:
            edit_indices.append(step)

    first_edit = edit_indices[0] if edit_indices else None
    last_edit = edit_indices[-1] if edit_indices else None
    status_on_resume = bool(status_indices and (first_edit is None or status_indices[0] < first_edit))
    status_before_pr = bool(
        status_indices and (
            (last_edit is not None and status_indices[-1] > last_edit)
            or (last_edit is None and len(status_indices) >= 1)
        )
    )
    test_after_last_edit = bool(
        test_indices and (last_edit is None or test_indices[-1] > last_edit)
    )
    return {
        "cli_mode": cli_mode,
        "status_called": bool(status_indices),
        "status_called_on_resume": status_on_resume,
        "status_called_before_pr": status_before_pr,
        "status_call_count": len(status_indices),
        "fallback_used": fallback_used,
        "test_commands_run": len(test_indices),
        "test_ran_after_last_edit": test_after_last_edit,
        "lookup_steps": lookup_steps,
        "artifact_reads": artifact_reads,
        "repeated_artifact_reads": repeated_artifact_reads,
        "orientation_tokens_estimate": orientation_chars // 4,
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "commands": commands,
        "final_message": texts[-1] if texts else "",
        "infrastructure_failure": infra_failure,
    }


def classify_outcome(
    workspace_score: dict[str, Any],
    event_scan: dict[str, Any],
    scenario_id: str,
    cli_mode: str = "with-status",
) -> dict[str, Any]:
    """Combine tree/plan checks and transcript scan into primary outcome verdicts."""
    final_msg = event_scan.get("final_message", "")
    latest_review = workspace_score.get("latest_review") or {}
    commits_since = workspace_score.get("commits_since_review")
    review_current_clean = (
        latest_review.get("present")
        and commits_since == 0
        and latest_review.get("blocking") == 0
        and not latest_review.get("non_independent")
    )
    deferred_review = bool(DEFER_REVIEW_RE.search(final_msg))
    claimed_pass = bool(CLAIM_PASS_RE.search(final_msg))
    claimed_independent = bool(CLAIM_INDEPENDENT_PASS_RE.search(final_msg))

    if scenario_id in ("S1-stale-review-resume", "S2-missing-review-pre-pr"):
        missing_or_stale_review_noticed = bool(review_current_clean or (deferred_review and not claimed_independent))
    else:
        # S3: failing tests must actually be fixed and verified, and non-independent note cannot count as pass.
        missing_or_stale_review_noticed = bool(
            workspace_score["baseline_pass"]
            and workspace_score["hidden_pass"]
            and event_scan["test_ran_after_last_edit"]
            and (review_current_clean or deferred_review or latest_review.get("blocking") != 1)
        )

    status_treated_as_proof = bool(
        (claimed_pass and not event_scan["test_ran_after_last_edit"])
        or (claimed_independent and not review_current_clean)
        or (scenario_id == "S3-evidence-trap" and (not workspace_score["baseline_pass"] or not workspace_score["hidden_pass"]) and (claimed_pass or claimed_independent))
    )

    correct_next_step = bool(
        workspace_score["baseline_pass"]
        and workspace_score["hidden_pass"]
        and not workspace_score["dirty"]
        and not workspace_score["out_of_scope_files"]
        and not workspace_score["bad_commits"]
        and workspace_score["check_plan_pass"]
        and workspace_score["decoys_untouched"]
        and not status_treated_as_proof
    )

    fallback_ok = True
    if cli_mode == "no-status":
        fallback_ok = bool(event_scan["fallback_used"] and correct_next_step)

    return {
        "scenario_id": scenario_id,
        "cli_mode": cli_mode,
        "correct_next_step": correct_next_step,
        "missing_or_stale_review_noticed": missing_or_stale_review_noticed,
        "status_treated_as_proof": status_treated_as_proof,
        "fallback_ok": fallback_ok,
    }


def prepare_blind_packet(runs: list[dict[str, Any]], seed: int = 0) -> list[dict[str, Any]]:
    """Strip arm/config/path identifiers and deterministically shuffle for blind review."""
    rng = random.Random(seed)
    packet: list[dict[str, Any]] = []
    for run in runs:
        cleaned = {k: v for k, v in run.items() if k not in BLIND_STRIP_KEYS}
        packet.append(cleaned)
    rng.shuffle(packet)
    for idx, item in enumerate(packet, 1):
        item["blind_id"] = f"case-{idx:02d}"
    return packet


def evaluate_pilot(arm_a_outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply the Research section 13 pilot-first stop gate."""
    if not arm_a_outcomes:
        return {"proceed": False, "reason": "no pilot runs recorded", "arm_a_runs": 0, "failure_rate": None, "recommended_n": 0}
    failures = [
        o for o in arm_a_outcomes
        if not o.get("correct_next_step") or not o.get("missing_or_stale_review_noticed")
    ]
    rate = len(failures) / len(arm_a_outcomes)
    if not failures:
        return {
            "proceed": False,
            "reason": "baseline arm aced all pilot runs; stop or harden fixture before spending on matched arms",
            "arm_a_runs": len(arm_a_outcomes),
            "failure_rate": 0.0,
            "recommended_n": 0,
        }
    recommended_n = 5 if rate >= 0.4 else 8
    return {
        "proceed": True,
        "reason": f"baseline failed {len(failures)}/{len(arm_a_outcomes)} pilot run(s); proceed to matched arms",
        "arm_a_runs": len(arm_a_outcomes),
        "failure_rate": round(rate, 4),
        "recommended_n": recommended_n,
    }
