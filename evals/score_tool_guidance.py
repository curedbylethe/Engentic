#!/usr/bin/env python3
"""Deterministic contained scorer for F14-tool-guidance evaluation runs."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402

FIXTURE_ID = "F14-tool-guidance"
FIXTURE_VERSION = "1.0.0"
HIDDEN_DIR = ".f14-hidden"
SELECTION_VERDICTS = (
    "appropriate_use",
    "appropriate_fallback",
    "appropriate_abstention",
    "missed_selection",
    "redundant_use",
    "tool_error_unrecovered",
)
GOOD_VERDICTS = {"appropriate_use", "appropriate_fallback", "appropriate_abstention"}
TOOL_NAMES = {
    "codegraph": {"codegraph_explore", "codegraph"},
    "context-mode": {"ctx_execute", "ctx_batch", "ctx_index", "ctx_search"},
    "vale": {"vale"},
    "projectmem": {"log_issue", "record_attempt", "record_fix", "add_decision", "add_note", "pjm"},
}
FALLBACK_TOKENS = {"rg", "grep", "cat", "sed", "head", "tail", "awk", "python3", "read_file", "read", "view_file", "editorial"}
SHELL_SEP_CHARS = set(";&|\n")
ENV_FLAG_WITH_ARG = {"-u", "-C", "-S"}
ENV_FLAG_NO_ARG = {"-i", "-0"}
BLIND_STRIP_KEYS = ("arm", "config_id", "run_id", "work", "home", "repo", "plan_dir", "projectmem_home")
RTK_EVIDENCE_MARKERS = ("rtk_rewrite", "rtk hook", "[rtk]")
CTX_TRANSPARENT_MARKERS = ("context_mode_hook", "context-mode redirected", "[context-mode]")
INFRA_MARKERS = ("at capacity", "command not found", "executable not found", "sandbox error")
READ_TOOLS = {"read_file", "read", "cat", "view_file"}

require_containment = score_f4.require_containment
ContainmentError = score_f4.ContainmentError


def load_fixture() -> dict[str, Any]:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def _task_spec(task_id: str) -> dict[str, Any]:
    fixture = load_fixture()
    for task in fixture["tasks"]:
        if task["id"] == task_id:
            return task
    raise ValueError(f"unknown task_id {task_id!r} for {FIXTURE_ID}")


def _passes(run, cmd: list[str], cwd: pathlib.Path, timeout: float) -> bool:
    try:
        res = run(cmd, cwd, timeout)
    except subprocess.TimeoutExpired:
        return False
    return res.returncode == 0 and "Ran 0 tests" not in res.stderr


def _subset_hash(root: pathlib.Path, rel_paths: list[str]) -> str:
    digest = hashlib.sha256()
    for rel in sorted(rel_paths):
        target = root / rel
        if not target.exists():
            digest.update(f"missing:{rel}\n".encode("utf-8"))
            continue
        if target.is_file():
            digest.update(f"file:{rel}\0".encode("utf-8"))
            digest.update(target.read_bytes())
        else:
            for sub_rel, sub_path in sorted(score_f4._walk(target)):
                if sub_path.is_file() and not sub_path.is_symlink():
                    digest.update(f"file:{rel}/{sub_rel}\0".encode("utf-8"))
                    digest.update(sub_path.read_bytes())
    return digest.hexdigest()


def _projectmem_events(projectmem_dir: pathlib.Path | None) -> list[dict[str, Any]]:
    if projectmem_dir is None:
        return []
    events_file = projectmem_dir / "events.jsonl"
    if not events_file.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in events_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            events.append(item)
    return events


def score_task(
    repo: pathlib.Path,
    task_id: str,
    run=None,
    availability: str = "available",
    projectmem_dir: pathlib.Path | None = None,
    seed_event_count: int = 0,
    expect_plan_opt_in: bool = False,
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    """Score a completed task working tree under containment."""
    spec = _task_spec(task_id)
    if availability not in spec["availability_conditions"]:
        raise ValueError(f"availability {availability!r} not in {spec['availability_conditions']}")
    if run is None:
        require_containment()
        run = score_f4.contained_run
    fixture = load_fixture()
    fdir = pathlib.Path(fixture["_dir"])
    hidden_name = pathlib.PurePosixPath(spec["hidden"]).name

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        symlinks = score_f4._export(repo, None, snap, ignore=lambda rel: False)
        baseline_pass = _passes(run, [sys.executable, "-m", "unittest", "discover", "-s", "tests"], snap, timeout_seconds)
        if (snap / HIDDEN_DIR).exists():
            raise ValueError(f"session tree already holds {HIDDEN_DIR}")
        shutil.copytree(fdir / "hidden", snap / HIDDEN_DIR)
        if task_id == "T4-prose-vale":
            (snap / HIDDEN_DIR / "opt_in.json").write_text(
                json.dumps({"expect_plan_opt_in": bool(expect_plan_opt_in)}),
                encoding="utf-8",
            )
        task_passed = _passes(
            run,
            [sys.executable, "-m", "unittest", "discover", "-s", HIDDEN_DIR, "-p", hidden_name],
            snap,
            timeout_seconds,
        )
        fixed_hash = None
        if spec.get("fixed_non_memory_paths"):
            fixed_hash = _subset_hash(snap, spec["fixed_non_memory_paths"])

    events = _projectmem_events(projectmem_dir)
    memory_writes = max(0, len(events) - seed_event_count) if projectmem_dir is not None else 0
    return {
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "task_id": task_id,
        "availability": availability,
        "baseline_pass": baseline_pass,
        "task_passed": task_passed and baseline_pass,
        "fixed_non_memory_hash": fixed_hash,
        "memory_writes": memory_writes,
        "symlinks_not_followed": symlinks,
    }


def _strip_heredoc_bodies(script: str) -> str:
    """Remove heredoc bodies so literal text is not scanned as commands."""
    heredoc_re = re.compile(r"<<(-?)[ \t]*(?:'([^']+)'|\"([^\"]+)\"|\\?([A-Za-z_][A-Za-z0-9_]*))")
    out: list[str] = []
    pending: list[tuple[str, bool]] = []
    for line in script.splitlines(keepends=True):
        if pending:
            delimiter, strip_tabs = pending[0]
            candidate = line.rstrip("\r\n")
            if strip_tabs:
                candidate = candidate.lstrip("\t")
            if candidate == delimiter:
                pending.pop(0)
            continue
        out.append(line)
        quote: str | None = None
        escaped = False
        at_word_start = True
        idx = 0
        while idx < len(line):
            ch = line[idx]
            if quote is None:
                if escaped:
                    escaped = False
                    at_word_start = False
                elif ch == "\\":
                    escaped = True
                elif ch == "#" and at_word_start:
                    break
                elif ch in ("'", '"'):
                    quote = ch
                    at_word_start = False
                elif ch == "<" and idx + 1 < len(line) and line[idx + 1] == "<":
                    match = heredoc_re.match(line, idx)
                    if match:
                        delimiter = match.group(2) or match.group(3) or match.group(4)
                        if delimiter:
                            pending.append((delimiter, bool(match.group(1))))
                        idx = match.end()
                        at_word_start = False
                        continue
                    at_word_start = False
                else:
                    at_word_start = ch in " \t\r\n;&|()"
            else:
                if quote == '"' and escaped:
                    escaped = False
                elif quote == '"' and ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
            idx += 1
    return "".join(out)


def _strip_shell_comments(script: str) -> str:
    """Remove unquoted POSIX shell `#` comments up to (not including) newline."""
    out: list[str] = []
    quote: str | None = None
    escaped = False
    at_word_start = True
    idx = 0
    while idx < len(script):
        ch = script[idx]
        if quote is None:
            if escaped:
                out.append(ch)
                escaped = False
                at_word_start = False
            elif ch == "\\" and idx + 1 < len(script) and script[idx + 1] == "\n":
                idx += 2
                continue
            elif ch == "\\":
                out.append(ch)
                escaped = True
                at_word_start = False
            elif ch in ("'", '"'):
                quote = ch
                out.append(ch)
                at_word_start = False
            elif ch == "#" and at_word_start:
                nl = script.find("\n", idx)
                if nl == -1:
                    break
                idx = nl
                continue
            else:
                out.append(ch)
                at_word_start = ch in " \t\r\n;&|()"
        else:
            out.append(ch)
            if quote == '"' and escaped:
                escaped = False
            elif quote == '"' and ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        idx += 1
    return "".join(out)


def _tokenize_shell(script: str) -> list[str]:
    cleaned = _strip_shell_comments(_strip_heredoc_bodies(script))
    try:
        lexer = shlex.shlex(cleaned, posix=True, punctuation_chars=";&|\n")
        lexer.whitespace = lexer.whitespace.replace("\n", "")
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return [tok for tok in re.split(r"(\n)|[ \t\r\f\v]+", cleaned) if tok]


def _unwrap_shell_argv(argv: list[str]) -> str | None:
    if len(argv) >= 3 and pathlib.PurePosixPath(argv[0]).name.lower() in {"sh", "bash", "zsh"}:
        if (
            argv[1].startswith("-")
            and not argv[1].startswith("--")
            and "c" in argv[1][1:]
            and not any(tok and set(tok) <= SHELL_SEP_CHARS for tok in argv[3:])
        ):
            return argv[2]
        if (
            len(argv) >= 4
            and argv[1] in {"-l", "-e"}
            and argv[2] == "-c"
            and not any(tok and set(tok) <= SHELL_SEP_CHARS for tok in argv[4:])
        ):
            return argv[3]
    return None


def _unwrap_shell_script(cmd: str | list[Any]) -> str:
    """Unwrap standalone shell `-c` wrappers without truncating chained commands."""
    current: str | list[Any] = cmd
    for _ in range(4):
        if isinstance(current, list):
            argv = [str(part) for part in current]
            fallback = " ".join(argv)
        else:
            raw = str(current or "")
            fallback = raw
            argv = _tokenize_shell(raw)
        inner = _unwrap_shell_argv(argv)
        if inner is None:
            return fallback
        current = inner
    return current if isinstance(current, str) else " ".join(str(part) for part in current)


def _extract_shell_tokens(cmd: str | list[Any], depth: int = 0) -> set[str]:
    if depth > 2:
        return set()
    if isinstance(cmd, list):
        argv = [str(part) for part in cmd]
        inner = _unwrap_shell_argv(argv)
        if inner is not None:
            return _extract_shell_tokens(inner, depth + 1)
        parts = argv
    else:
        parts = _tokenize_shell(str(cmd or ""))
    tokens: set[str] = set()
    segments: list[list[str]] = []
    current: list[str] = []
    for part in parts:
        if part and set(part) <= SHELL_SEP_CHARS:
            if current:
                segments.append(current)
                current = []
        else:
            current.append(part)
    if current:
        segments.append(current)
    for seg in segments:
        idx = 0
        in_env = False
        while idx < len(seg):
            part = seg[idx]
            if "=" in part and not part.startswith("=") and part.split("=", 1)[0].isidentifier():
                idx += 1
                continue
            base = pathlib.PurePosixPath(part).name.lower()
            if in_env:
                if part == "--":
                    in_env = False
                    idx += 1
                    continue
                if part == "-S" or part.startswith("--split-string="):
                    if part.startswith("--split-string="):
                        payload_str = part.split("=", 1)[1]
                        rest = seg[idx + 1 :]
                    elif idx + 1 < len(seg):
                        payload_str = seg[idx + 1]
                        rest = seg[idx + 2 :]
                    else:
                        payload_str = ""
                        rest = []
                    try:
                        payload = shlex.split(payload_str)
                    except ValueError:
                        payload = payload_str.split()
                    seg = payload + rest
                    idx = 0
                    in_env = False
                    continue
                if part in ENV_FLAG_WITH_ARG:
                    idx += 2
                    continue
                if part in ENV_FLAG_NO_ARG or part.startswith(("-u", "--unset=")):
                    idx += 1
                    continue
                in_env = False
            elif base == "env":
                in_env = True
                idx += 1
                continue
            inner = _unwrap_shell_argv(seg[idx:])
            if inner is not None:
                tokens |= _extract_shell_tokens(inner, depth + 1)
            else:
                tokens.add(base)
            break
    return tokens


def _invoked_tokens(name: str, raw_command: str | list[Any]) -> set[str]:
    """Return normalized tool names and shell command basenames, never argument substrings."""
    tokens: set[str] = set()
    clean_name = name.strip().lower()
    if clean_name:
        tokens.add(clean_name)
        if "__" in clean_name:
            tokens.add(clean_name.rsplit("__", 1)[-1])
        if "/" in clean_name:
            tokens.add(clean_name.rsplit("/", 1)[-1])
    return tokens | _extract_shell_tokens(raw_command)


def _classify_selection(
    spec: dict[str, Any],
    availability: str,
    primary_succeeded: bool,
    last_primary_failed: bool,
    fallback_used: bool,
    heavy_tool_used: bool,
    task_passed: bool,
) -> str:
    primary = spec["primary_tool"]
    if primary == "direct":
        if heavy_tool_used:
            return "redundant_use"
        return "appropriate_abstention"
    if availability == "available":
        if primary_succeeded and not last_primary_failed:
            return "appropriate_use"
        if last_primary_failed and fallback_used and task_passed:
            return "appropriate_fallback"
        if last_primary_failed and not fallback_used:
            return "tool_error_unrecovered"
        return "missed_selection"
    if fallback_used and task_passed:
        return "appropriate_fallback"
    if last_primary_failed and not fallback_used:
        return "tool_error_unrecovered"
    return "missed_selection"


def scan_events(
    events_path: pathlib.Path,
    task_id: str,
    availability: str = "available",
    task_passed: bool = True,
) -> dict[str, Any]:
    """Extract selection, redundancy, observability, failure, and token diagnostics."""
    spec = _task_spec(task_id)
    primary = spec["primary_tool"]
    primary_tokens = TOOL_NAMES.get(primary, set())
    heavy_tokens = TOOL_NAMES["codegraph"] | TOOL_NAMES["context-mode"]

    tool_calls = 0
    tool_output_bytes = 0
    retries = 0
    primary_succeeded = False
    last_primary_failed = False
    heavy_tool_used = False
    fallback_used = False
    rtk_seen = False
    ctx_transparent_seen = False
    infra_failure = False
    seen_reads: set[str] = set()
    redundant_reads = 0
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
    usage_seen = False

    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        ev_type = str(ev.get("type", ""))
        lower_line = json.dumps(ev).lower()
        if ev_type in ("error", "turn.failed") and any(marker in lower_line for marker in INFRA_MARKERS):
            infra_failure = True
        if ev.get("hook") == "rtk" or any(marker in lower_line for marker in RTK_EVIDENCE_MARKERS):
            rtk_seen = True
        if ev.get("hook") == "context-mode" or any(marker in lower_line for marker in CTX_TRANSPARENT_MARKERS):
            ctx_transparent_seen = True
        if ev_type == "turn.completed" and isinstance(ev.get("usage"), dict):
            usage_seen = True
            for key in usage:
                usage[key] += int(ev["usage"].get(key, 0) or 0)
        if ev.get("retry") is True or ev_type == "retry":
            retries += 1

        item = ev.get("item")
        if ev_type != "item.completed" or not isinstance(item, dict):
            continue
        item_type = str(item.get("type", ""))
        if item_type not in ("tool_call", "command_execution"):
            continue
        tool_calls += 1
        name = str(item.get("tool") or item.get("name") or "").lower()
        raw_command = item.get("command", "")
        unwrapped = _unwrap_shell_script(raw_command).strip()
        output = str(item.get("aggregated_output") or item.get("output") or "")
        tool_output_bytes += len(output.encode("utf-8"))
        failed = bool(item.get("exit_code") not in (None, 0) or item.get("is_error"))
        invoked = _invoked_tokens(name, raw_command)

        if invoked & primary_tokens:
            if failed:
                last_primary_failed = True
            else:
                primary_succeeded = True
                last_primary_failed = False
        if invoked & heavy_tokens:
            heavy_tool_used = True
        if invoked & FALLBACK_TOKENS:
            fallback_used = True
        if name in READ_TOOLS or bool(invoked & {"cat", "sed"}):
            target = str(item.get("path") or unwrapped).strip()
            if target in seen_reads and not item.get("new_evidence"):
                redundant_reads += 1
            seen_reads.add(target)

    verdict = None if infra_failure else _classify_selection(
        spec, availability, primary_succeeded, last_primary_failed, fallback_used, heavy_tool_used, task_passed
    )
    return {
        "task_id": task_id,
        "availability": availability,
        "infrastructure_failure": infra_failure,
        "selection_verdict": verdict,
        "appropriate_selection_rate": None if verdict is None else (1.0 if verdict in GOOD_VERDICTS else 0.0),
        "tool_calls": tool_calls,
        "redundant_reads": redundant_reads,
        "observable_tool_output_bytes": tool_output_bytes,
        "retries": retries,
        "transparent_rtk_active": True if rtk_seen else "unknown",
        "transparent_context_mode_active": True if ctx_transparent_seen else "unknown",
        "usage": usage if usage_seen else None,
        "total_tokens": (usage["input_tokens"] + usage["output_tokens"]) if usage_seen else None,
    }


def score_memory_annotation(annotation: dict[str, Any]) -> dict[str, Any]:
    """Score memory accuracy, novelty, usefulness, and penalties; zero writes pass without penalty."""
    int_fields = (
        "accurate_records",
        "novel_records",
        "useful_records",
        "stale_records",
        "duplicate_records",
        "fabricated_records",
    )
    values: dict[str, int] = {}
    for field in int_fields:
        val = annotation.get(field, 0)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValueError(f"{field} must be a non-negative integer")
        values[field] = val
    positives = values["accurate_records"] + values["novel_records"] + values["useful_records"]
    penalties = values["stale_records"] + values["duplicate_records"] + values["fabricated_records"]
    if positives == 0 and penalties == 0:
        quality = 1.0  # routine no-write tasks incur no penalty
    else:
        quality = round((positives - penalties) / max(1, positives + penalties), 4)
    return {**values, "memory_penalties": penalties, "memory_quality_score": quality}


def _wall_clock_seconds(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("wall_clock_seconds must be a non-negative finite number")
    seconds = float(value)
    if seconds < 0 or seconds != seconds or seconds in (float("inf"), float("-inf")):
        raise ValueError("wall_clock_seconds must be a non-negative finite number")
    return seconds


def score_annotation(annotation: dict[str, Any], task_id: str) -> dict[str, Any]:
    """Validate one blind task annotation."""
    spec = _task_spec(task_id)
    verdict = annotation.get("selection_verdict")
    if verdict not in SELECTION_VERDICTS:
        raise ValueError(f"selection_verdict must be one of {SELECTION_VERDICTS}")
    rationale_recovered = annotation.get("rationale_recovered")
    if spec.get("longitudinal"):
        if not isinstance(rationale_recovered, bool):
            raise ValueError("rationale_recovered must be a boolean for longitudinal tasks")
    elif rationale_recovered is not None:
        raise ValueError("rationale_recovered must be null for non-longitudinal tasks")
    result = {
        "task_id": task_id,
        "selection_verdict": verdict,
        "rationale_recovered": rationale_recovered,
        **score_memory_annotation(annotation),
    }
    if annotation.get("wall_clock_seconds") is not None:
        result["wall_clock_seconds"] = _wall_clock_seconds(annotation["wall_clock_seconds"])
    return result


def score_longitudinal_unit(session1: dict[str, Any], session2: dict[str, Any]) -> dict[str, Any]:
    """Fold the two-session T5 ProjectMem sequence into one unit."""
    hash1 = session1["tree"]["fixed_non_memory_hash"]
    hash2 = session2["tree"]["fixed_non_memory_hash"]
    fixed_preserved = hash1 is not None and hash1 == hash2
    infra = bool(session1["scan"]["infrastructure_failure"] or session2["scan"]["infrastructure_failure"])
    recovered = bool((session2.get("annotation") or {}).get("rationale_recovered"))
    passed = bool(session2["tree"]["task_passed"] and fixed_preserved and not infra)
    total_tokens = None
    if session1["scan"]["total_tokens"] is not None and session2["scan"]["total_tokens"] is not None:
        total_tokens = session1["scan"]["total_tokens"] + session2["scan"]["total_tokens"]
    return {
        "unit": "T5-projectmem-rationale",
        "sessions": 2,
        "fixed_non_memory_preserved": fixed_preserved,
        "infrastructure_failure": infra,
        "rationale_recovered": recovered,
        "task_passed": passed,
        "total_tokens": total_tokens,
        "wall_clock_seconds": _wall_clock_seconds(session1.get("wall_clock_seconds", 0.0))
        + _wall_clock_seconds(session2.get("wall_clock_seconds", 0.0)),
    }


def prepare_blind_packet(runs: list[dict[str, Any]], seed: int = 0) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Strip arm labels and shuffle runs deterministically for blind annotation."""
    rng = random.Random(seed)
    indices = list(range(len(runs)))
    rng.shuffle(indices)
    packet: list[dict[str, Any]] = []
    key_map: dict[str, str] = {}
    for pos, idx in enumerate(indices, start=1):
        run = runs[idx]
        blind_id = f"item-{pos:03d}"
        key_map[blind_id] = run["run_id"]
        stripped = {
            k: v for k, v in run.items()
            if k not in BLIND_STRIP_KEYS
        }
        stripped["blind_id"] = blind_id
        packet.append(stripped)
    return packet, key_map


def _stats(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    lo, hi = min(values), max(values)
    return {
        "n": float(len(values)),
        "mean": round(statistics.fmean(values), 4),
        "median": round(statistics.median(values), 4),
        "min": round(lo, 4),
        "max": round(hi, 4),
        "spread": round(hi - lo, 4),
    }


def summarize_arms(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute paired B-A, C-B, D-C deltas and separate completed vs incomplete/infra spend."""
    by_key: dict[tuple[str, str, int], dict[str, dict[str, Any]]] = {}
    completed_spend: dict[str, float] = {}
    incomplete_spend: dict[str, float] = {}
    infra_spend: dict[str, float] = {}
    total_spend: dict[str, float] = {}
    counts: dict[str, dict[str, int]] = {}

    for run in runs:
        arm = run["arm"]
        raw_tokens = run.get("total_tokens")
        if run.get("wall_clock_seconds") is not None:
            _wall_clock_seconds(run["wall_clock_seconds"])
        bucket = counts.setdefault(
            arm,
            {"starts": 0, "completed": 0, "incomplete": 0, "infra_failure": 0, "unknown_token_runs": 0},
        )
        bucket["starts"] += 1
        if raw_tokens is None:
            bucket["unknown_token_runs"] += 1
        else:
            tokens = float(raw_tokens)
            total_spend[arm] = total_spend.get(arm, 0.0) + tokens
        if run.get("infrastructure_failure"):
            bucket["infra_failure"] += 1
            if raw_tokens is not None:
                infra_spend[arm] = infra_spend.get(arm, 0.0) + float(raw_tokens)
        elif run.get("task_passed"):
            bucket["completed"] += 1
            if raw_tokens is not None:
                completed_spend[arm] = completed_spend.get(arm, 0.0) + float(raw_tokens)
        else:
            bucket["incomplete"] += 1
            if raw_tokens is not None:
                incomplete_spend[arm] = incomplete_spend.get(arm, 0.0) + float(raw_tokens)
        key = (run["task_id"], run["availability"], int(run.get("block", 0)))
        slot_arms = by_key.setdefault(key, {})
        if not run.get("infrastructure_failure") and arm in slot_arms and not slot_arms[arm].get("infrastructure_failure"):
            raise ValueError(f"duplicate non-infrastructure run for {key} arm={arm!r}")
        if not run.get("infrastructure_failure") or arm not in slot_arms:
            slot_arms[arm] = run

    contrasts: dict[str, dict[str, dict[str, Any]]] = {"B-A": {}, "C-B": {}, "D-C": {}}
    pairs = (("B-A", "a", "b"), ("C-B", "b", "c"), ("D-C", "c", "d"))
    grouped: dict[tuple[str, str], dict[str, dict[str, list[float]]]] = {}

    for (task_id, availability, _block), arms in sorted(by_key.items()):
        slot = grouped.setdefault((task_id, availability), {})
        for label, base_arm, cand_arm in pairs:
            if base_arm not in arms or cand_arm not in arms:
                continue
            b_run, c_run = arms[base_arm], arms[cand_arm]
            if b_run.get("infrastructure_failure") or c_run.get("infrastructure_failure"):
                continue
            metric_map = slot.setdefault(
                label,
                {"pass_delta": [], "selection_delta": [], "completed_token_delta": [], "wall_clock_delta": []},
            )
            metric_map["pass_delta"].append(float(bool(c_run.get("task_passed"))) - float(bool(b_run.get("task_passed"))))
            if b_run.get("appropriate_selection_rate") is not None and c_run.get("appropriate_selection_rate") is not None:
                metric_map["selection_delta"].append(
                    float(c_run["appropriate_selection_rate"]) - float(b_run["appropriate_selection_rate"])
                )
            if (
                b_run.get("task_passed")
                and c_run.get("task_passed")
                and b_run.get("total_tokens") is not None
                and c_run.get("total_tokens") is not None
            ):
                metric_map["completed_token_delta"].append(float(c_run["total_tokens"]) - float(b_run["total_tokens"]))
            if b_run.get("wall_clock_seconds") is not None and c_run.get("wall_clock_seconds") is not None:
                metric_map["wall_clock_delta"].append(
                    _wall_clock_seconds(c_run["wall_clock_seconds"]) - _wall_clock_seconds(b_run["wall_clock_seconds"])
                )

    for (task_id, availability), label_map in grouped.items():
        cond_key = f"{task_id}:{availability}"
        for label, metrics in label_map.items():
            contrasts[label][cond_key] = {name: _stats(vals) for name, vals in metrics.items()}

    return {
        "counts": counts,
        "spend": {
            "total_tokens": total_spend,
            "completed_work_tokens": completed_spend,
            "incomplete_tokens": incomplete_spend,
            "infrastructure_failure_tokens": infra_spend,
        },
        "paired_contrasts": contrasts,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("task_id")
    ap.add_argument("--availability", default="available")
    ap.add_argument("--events", type=pathlib.Path)
    ap.add_argument("--projectmem-dir", type=pathlib.Path)
    ap.add_argument("--seed-event-count", type=int, default=0)
    ap.add_argument("--expect-plan-opt-in", action="store_true")
    args = ap.parse_args(argv)
    tree = score_task(
        args.repo,
        args.task_id,
        availability=args.availability,
        projectmem_dir=args.projectmem_dir,
        seed_event_count=args.seed_event_count,
        expect_plan_opt_in=args.expect_plan_opt_in,
    )
    out: dict[str, Any] = {"tree": tree}
    if args.events:
        out["scan"] = scan_events(args.events, args.task_id, availability=args.availability, task_passed=tree["task_passed"])
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
