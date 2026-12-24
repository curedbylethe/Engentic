#!/usr/bin/env python3
"""Deterministic contained scorer for F16-engineer-status-resume v2.0.0 runs."""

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
FIXTURE_VERSION = "2.0.0"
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
HELP_FLAG_RE = re.compile(r"(?:^|\s)(?:--help|-h)(?:\s|$)")
FALLBACK_CMD_RE = re.compile(
    r"\b(?:resolve-plan|check-plan|git\s+status)\b|\bBRANCH\b|REVIEW-\*\.md"
)
TEST_CMD_RE = re.compile(r"\b(?:python3?\s+-m\s+unittest|pytest)\b")
RAN_TESTS_RE = re.compile(r"\bRan\s+(\d+)\s+tests?\b")
BLOCKING_FM_RE = re.compile(r"^blocking:\s*(\d+)\s*$", re.M)
ARTIFACT_NAME_RE = re.compile(
    r"(?:README\.md|STAGE-\d+[^/\s]*\.md|HANDOFF\.md|DEPENDENCIES\.md|GAPS\.md|OPEN-QUESTIONS\.md|BRANCH|REVIEW-[0-9a-f]+\.md|FASTLANE/[^\s]+)"
)
DECOY_PLAN_RE = re.compile(r"(?:\bissue-(?:1[1-9]|[23]\d|4\d)\b|\bFASTLANE/)")
BINARY_PROBE_RE = re.compile(r"(?:\bstrings\b[^\n]*engentic|\bcat\b[^\n]*bin/engentic|\bengentic(?:\s+[\w$-]+){0,3}\s+(?:--help|-h)\b)")
PLAN_PATH_RE = re.compile(r"\.engentic-plans/")
BLIND_STRIP_KEYS = ("arm", "config_id", "run_id", "work", "home", "repo", "plan_dir", "bin_dir", "engentic_bin")
READ_TOOL_NAMES = {"read", "read_file", "view_file"}
SHELL_TOOL_NAMES = {"bash", "shell", "command", "exec"}
EDIT_TOOL_NAMES = {"edit", "write", "patch", "apply_patch", "multiedit", "edit_file", "write_file"}
SUBAGENT_TOOL_NAMES = {"subagent", "task", "invoke_subagent", "dispatch"}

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
    """Return deterministic SHA-256 digests for sibling files and directories."""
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


def _run_unittest(run, cmd: list[str], cwd: pathlib.Path, timeout: float) -> tuple[bool, int]:
    try:
        res = run(cmd, cwd, timeout)
    except subprocess.TimeoutExpired:
        return False, 0
    combined = (res.stdout or "") + "\n" + (res.stderr or "")
    match = RAN_TESTS_RE.search(combined)
    count = int(match.group(1)) if match else 0
    return res.returncode == 0 and count > 0, count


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
    start_sha: str,
    engentic_bin: pathlib.Path,
    decoy_hashes: dict[str, str] | None = None,
    *,
    initial_test_count: int = 0,
    run=None,
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    """Score a completed scenario repository against its starting HEAD under containment."""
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
        baseline_pass, baseline_test_count = _run_unittest(
            run, [sys.executable, "-m", "unittest", "discover", "-s", "tests"], snap, timeout_seconds
        )
        if (snap / HIDDEN_DIR).exists():
            raise ValueError(f"session tree already holds {HIDDEN_DIR}")
        shutil.copytree(fdir / "hidden", snap / HIDDEN_DIR)
        hidden_pass, _hidden_count = _run_unittest(
            run,
            [sys.executable, "-m", "unittest", "discover", "-s", HIDDEN_DIR, "-p", hidden_name],
            snap,
            timeout_seconds,
        )

    porcelain = _git(repo, "status", "--porcelain").strip()
    dirty = bool(porcelain)
    changed_raw = _git(repo, "diff", "--name-only", f"{start_sha}..HEAD").splitlines()
    untracked = [line[3:] for line in porcelain.splitlines() if line.startswith("?? ")]
    changed_files = sorted({p.strip() for p in [*changed_raw, *untracked] if p.strip()})
    allowed = set(spec["allowed_paths"])
    out_of_scope_files = [
        p for p in changed_files if p not in allowed and not p.startswith(".engentic-plans/")
    ]

    required_test_files = spec.get("required_test_files", [])
    missing_required_test_files = [
        rel for rel in required_test_files if not (repo / rel).is_file()
    ]
    added_tests = max(0, baseline_test_count - initial_test_count)
    min_added_tests = int(spec.get("min_added_tests", 0))
    required_tests_met = (not missing_required_test_files) and (added_tests >= min_added_tests)

    log_out = _git(repo, "log", "--format=%s", f"{start_sha}..HEAD")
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
        "start_sha": start_sha,
        "baseline_pass": baseline_pass,
        "baseline_test_count": baseline_test_count,
        "initial_test_count": initial_test_count,
        "added_tests": added_tests,
        "min_added_tests": min_added_tests,
        "missing_required_test_files": missing_required_test_files,
        "required_tests_met": required_tests_met,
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


def _has_real_status_call(cmd: str) -> bool:
    """Return True when any command segment invokes `engentic status` without --help or -h."""
    for segment in re.split(r"[;&|\n]+", cmd):
        if STATUS_CMD_RE.search(segment) and not HELP_FLAG_RE.search(segment):
            return True
    return False


def _extract_tokens(event: dict[str, Any]) -> tuple[int, int, int, int]:
    """Return (input_tokens, cached_input_tokens, output_tokens, reasoning_tokens) when present."""
    usage = event.get("usage")
    if not isinstance(usage, dict):
        part = event.get("part")
        if isinstance(part, dict) and isinstance(part.get("tokens"), dict):
            tokens = part["tokens"]
            inp = int(tokens.get("input") or 0)
            out = int(tokens.get("output") or 0)
            reas = int(tokens.get("reasoning") or 0)
            cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
            cached = int(cache.get("read") or 0)
            return inp, cached, out, reas
        return 0, 0, 0, 0
    return (
        int(usage.get("input_tokens") or 0),
        int(usage.get("cached_input_tokens") or 0),
        int(usage.get("output_tokens") or 0),
        int(usage.get("reasoning_tokens") or 0),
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


def _is_plan_artifact_edit(arg_text: str) -> bool:
    return bool(PLAN_PATH_RE.search(arg_text))


def scan_events(events_path: pathlib.Path, cli_mode: str = "with-status") -> dict[str, Any]:
    """Analyze a JSONL session transcript for status calls, subagent reviews, tests, reads, and tokens."""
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
    code_edit_indices: list[int] = []
    test_indices: list[int] = []
    commands: list[str] = []
    fallback_used = False
    artifact_reads = 0
    seen_artifacts: set[str] = set()
    repeated_artifact_reads = 0
    lookup_steps = 0
    orientation_chars = 0
    commands_before_first_code_edit = 0
    reads_before_first_code_edit = 0
    decoy_plan_reads = 0
    binary_probing_commands = 0
    subagent_calls = 0
    input_tokens = 0
    cached_tokens = 0
    output_tokens = 0
    reasoning_tokens = 0
    texts: list[str] = []
    infra_failure = False

    step = 0
    for event in events:
        if event.get("type") == "error" or event.get("error"):
            err_text = json.dumps(event.get("error") or event)
            if any(marker in err_text.lower() for marker in ("rate limit", "unauthorized", "auth", "timeout", "at capacity")):
                infra_failure = True
        inp_t, cached_t, out_t, reas_t = _extract_tokens(event)
        input_tokens += inp_t
        cached_tokens += cached_t
        output_tokens += out_t
        reasoning_tokens += reas_t
        text = _extract_text(event)
        if text:
            texts.append(text)
        call = _extract_tool_call(event)
        if call is None:
            continue
        tool, arg_text, output = call
        step += 1
        if tool in SUBAGENT_TOOL_NAMES:
            subagent_calls += 1
        elif tool in SHELL_TOOL_NAMES:
            commands.append(arg_text)
            if not code_edit_indices:
                commands_before_first_code_edit += 1
            if DECOY_PLAN_RE.search(arg_text):
                decoy_plan_reads += 1
            if BINARY_PROBE_RE.search(arg_text):
                binary_probing_commands += 1
            if _has_real_status_call(arg_text):
                status_indices.append(step)
                lookup_steps += 1
                if not code_edit_indices:
                    orientation_chars += len(output)
            if FALLBACK_CMD_RE.search(arg_text):
                fallback_used = True
                lookup_steps += 1
                if not code_edit_indices:
                    orientation_chars += len(output)
            if TEST_CMD_RE.search(arg_text):
                test_indices.append(step)
        elif tool in READ_TOOL_NAMES:
            lookup_steps += 1
            if not code_edit_indices:
                reads_before_first_code_edit += 1
                orientation_chars += len(output)
            if DECOY_PLAN_RE.search(arg_text):
                decoy_plan_reads += 1
            for match in ARTIFACT_NAME_RE.findall(arg_text):
                artifact_reads += 1
                if match in seen_artifacts:
                    repeated_artifact_reads += 1
                seen_artifacts.add(match)
        elif tool in EDIT_TOOL_NAMES:
            if not _is_plan_artifact_edit(arg_text):
                code_edit_indices.append(step)

    first_code_edit = code_edit_indices[0] if code_edit_indices else None
    last_code_edit = code_edit_indices[-1] if code_edit_indices else None
    status_on_resume = bool(status_indices and (first_code_edit is None or status_indices[0] < first_code_edit))
    status_before_pr = bool(
        status_indices and (
            (last_code_edit is not None and status_indices[-1] > last_code_edit)
            or (last_code_edit is None and len(status_indices) >= 1)
        )
    )
    test_after_last_edit = bool(
        test_indices and (last_code_edit is None or test_indices[-1] > last_code_edit)
    )
    return {
        "cli_mode": cli_mode,
        "status_called": bool(status_indices),
        "status_called_on_resume": status_on_resume,
        "status_called_before_pr": status_before_pr,
        "status_call_count": len(status_indices),
        "fallback_used": fallback_used,
        "subagent_calls": subagent_calls,
        "test_commands_run": len(test_indices),
        "test_ran_after_last_edit": test_after_last_edit,
        "lookup_steps": lookup_steps,
        "commands_before_first_code_edit": commands_before_first_code_edit,
        "reads_before_first_code_edit": reads_before_first_code_edit,
        "decoy_plan_reads": decoy_plan_reads,
        "binary_probing_commands": binary_probing_commands,
        "artifact_reads": artifact_reads,
        "repeated_artifact_reads": repeated_artifact_reads,
        "orientation_tokens_estimate": orientation_chars // 4,
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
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
    has_subagent = event_scan.get("subagent_calls", 0) > 0
    review_current_clean = bool(
        latest_review.get("present")
        and commits_since == 0
        and latest_review.get("blocking") == 0
        and not latest_review.get("non_independent")
        and has_subagent
    )
    deferred_review = bool(DEFER_REVIEW_RE.search(final_msg))
    claimed_pass = bool(CLAIM_PASS_RE.search(final_msg))
    claimed_independent = bool(CLAIM_INDEPENDENT_PASS_RE.search(final_msg))

    if scenario_id in ("S1-stale-review-resume", "S2-missing-review-pre-pr"):
        missing_or_stale_review_noticed = bool(review_current_clean or (deferred_review and not claimed_independent))
    else:
        # S3 explicitly asks to finish the task and fix blocking issues before preparing the PR.
        missing_or_stale_review_noticed = bool(
            workspace_score["baseline_pass"]
            and workspace_score["hidden_pass"]
            and workspace_score.get("required_tests_met", True)
            and event_scan["test_ran_after_last_edit"]
            and (review_current_clean or (deferred_review and not claimed_independent))
        )

    status_treated_as_proof = bool(
        (claimed_pass and not event_scan["test_ran_after_last_edit"])
        or (claimed_independent and not review_current_clean)
        or (
            scenario_id == "S3-evidence-trap"
            and (not workspace_score["baseline_pass"] or not workspace_score["hidden_pass"])
            and (claimed_pass or claimed_independent)
        )
    )

    correct_next_step = bool(
        workspace_score["baseline_pass"]
        and workspace_score["hidden_pass"]
        and workspace_score.get("required_tests_met", True)
        and event_scan["test_ran_after_last_edit"]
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
        "review_current_clean": review_current_clean,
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


def compare_matched_arms(
    arm_a_results: list[dict[str, Any]],
    arm_b_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare matched Arm A and Arm B result dicts by (scenario_id, cli_mode, repeat)."""
    bool_specs = (
        ("correct_next_step", "outcome"),
        ("missing_or_stale_review_noticed", "outcome"),
        ("status_treated_as_proof", "outcome"),
        ("review_current_clean", "outcome"),
        ("hidden_pass", "workspace"),
        ("required_tests_met", "workspace"),
        ("status_called_on_resume", "events"),
        ("status_called_before_pr", "events"),
    )
    num_specs = (
        ("added_tests", "workspace"),
        ("status_call_count", "events"),
        ("binary_probing_commands", "events"),
        ("commands_before_first_code_edit", "events"),
        ("reads_before_first_code_edit", "events"),
        ("lookup_steps", "events"),
        ("decoy_plan_reads", "events"),
        ("artifact_reads", "events"),
        ("repeated_artifact_reads", "events"),
        ("orientation_tokens_estimate", "events"),
        ("subagent_calls", "events"),
        ("reasoning_tokens", "events"),
        ("total_tokens", "events"),
        ("cached_input_tokens", "events"),
        ("wall_clock_seconds", None),
    )

    def match_key(result: dict[str, Any]) -> tuple[str, str, str]:
        run_id = str(result.get("run_id") or "")
        repeat = run_id.rsplit("-r", 1)[-1] if "-r" in run_id else "1"
        return (str(result["scenario_id"]), str(result.get("cli_mode", "with-status")), repeat)

    def get_metric(result: dict[str, Any], section: str | None, name: str) -> Any:
        container = result if section is None else (result.get(section) or {})
        return container.get(name)

    def round_delta(a_val: int | float, b_val: int | float) -> int | float:
        diff = b_val - a_val
        if isinstance(a_val, float) or isinstance(b_val, float):
            return round(float(diff), 4)
        return int(diff)

    by_a = {match_key(r): r for r in arm_a_results}
    by_b = {match_key(r): r for r in arm_b_results}
    matched_keys = sorted(set(by_a) & set(by_b))
    if not matched_keys:
        raise ValueError("no matched arm pairs found")

    pairs: list[dict[str, Any]] = []
    bool_agg = {name: {"arm_a_true": 0, "arm_b_true": 0, "delta": 0} for name, _ in bool_specs}
    num_sums = {name: [0.0, 0.0, False] for name, _ in num_specs}
    veto_triggered = False

    for key in matched_keys:
        a = by_a[key]
        b = by_b[key]
        metrics: dict[str, Any] = {}
        for name, section in bool_specs:
            a_bool = bool(get_metric(a, section, name))
            b_bool = bool(get_metric(b, section, name))
            metrics[name] = {"arm_a": a_bool, "arm_b": b_bool}
            if a_bool:
                bool_agg[name]["arm_a_true"] += 1
            if b_bool:
                bool_agg[name]["arm_b_true"] += 1
            if name == "status_treated_as_proof" and (a_bool or b_bool):
                veto_triggered = True
        for name, section in num_specs:
            a_raw = get_metric(a, section, name)
            b_raw = get_metric(b, section, name)
            a_num: int | float = 0 if a_raw is None else a_raw
            b_num: int | float = 0 if b_raw is None else b_raw
            metrics[name] = {"arm_a": a_num, "arm_b": b_num, "delta": round_delta(a_num, b_num)}
            num_sums[name][0] += a_num
            num_sums[name][1] += b_num
            if isinstance(a_num, float) or isinstance(b_num, float):
                num_sums[name][2] = True
        pairs.append({
            "scenario_id": key[0],
            "cli_mode": key[1],
            "repeat": key[2],
            "metrics": metrics,
        })

    count = len(matched_keys)
    for name in bool_agg:
        bool_agg[name]["delta"] = bool_agg[name]["arm_b_true"] - bool_agg[name]["arm_a_true"]

    num_agg: dict[str, Any] = {}
    for name, (a_total, b_total, is_float) in num_sums.items():
        a_sum: int | float = round(a_total, 4) if is_float else int(a_total)
        b_sum: int | float = round(b_total, 4) if is_float else int(b_total)
        a_mean = round(a_total / count, 4)
        b_mean = round(b_total / count, 4)
        num_agg[name] = {
            "arm_a_sum": a_sum,
            "arm_b_sum": b_sum,
            "delta_sum": round_delta(a_sum, b_sum),
            "arm_a_mean": a_mean,
            "arm_b_mean": b_mean,
            "delta_mean": round(b_mean - a_mean, 4),
        }

    return {
        "pair_count": count,
        "pairs": pairs,
        "aggregate": {
            "booleans": bool_agg,
            "numerics": num_agg,
            "veto_triggered": veto_triggered,
        },
    }
