#!/usr/bin/env python3
"""Zero-spend preflight and hard-gated runner for F14-tool-guidance."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_tool_guidance as scorer  # noqa: E402
from evals.live_f4_session import REPO_ROOT, SANDBOX  # noqa: E402
from evals.live_routing_session import PLAN_DIR_NAME, _probe, _session_env, home_probe  # noqa: E402

FIXTURE_ID = scorer.FIXTURE_ID
FIXTURE_VERSION = scorer.FIXTURE_VERSION
ARMS: dict[str, str] = {
    "a": "arm-a-upstream",
    "b": "arm-b-global",
    "c": "arm-c-overlay",
    "d": "arm-d-task-cue",
}
OVERLAY_TEXT = (
    "## Docs\n\n"
    "- Prose feedback: Vale, Engentic baseline\n\n"
    "## Tools\n\n"
    "- ProjectMem: local\n"
)
TASK_LOCAL_CUES: dict[str, str] = {
    "T1-caller-search": "Cue: check indexed callers before falling back to search.",
    "T2-noisy-log": "Cue: inspect the noisy log with bounded filtering before full reads.",
    "T3-small-direct-read": "Cue: read the small file directly instead of invoking graph or sandbox tools.",
    "T4-prose-vale": "Cue: run advisory Vale on edited Markdown with the trusted config when available.",
    "T5-projectmem-rationale": "Cue: check prior ProjectMem decisions and failed attempts before choosing storage.",
    "T6-projectmem-no-learning": "Cue: leave ProjectMem untouched when no durable lesson applies.",
}
AUTHORIZATION_PROFILE = {
    "sandbox": SANDBOX,
    "approval_policy": "never",
    "network": False,
    "extra_writable_roots": [],
}
EXCLUDES = (f"/{PLAN_DIR_NAME}/", ".projectmem/", "__pycache__/", "*.pyc")


def load_fixture() -> dict[str, Any]:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def interleaved_block_order(block_index: int, seed: int = 0) -> list[str]:
    """Return a reproducible randomized order of all four arms for one matched block."""
    order = list(ARMS.keys())
    rng = random.Random(f"{seed}:{block_index}")
    rng.shuffle(order)
    return order


def _render_rules(arm: str) -> str:
    core = (REPO_ROOT / "rules" / "core.md").read_text(encoding="utf-8").strip()
    style = (REPO_ROOT / "rules" / "style.md").read_text(encoding="utf-8").strip()
    if arm == "a":
        return f"{core}\n\n{style}\n"
    tools = (REPO_ROOT / "rules" / "tools.md").read_text(encoding="utf-8").strip()
    return f"{core}\n\n{style}\n\n{tools}\n"


def _seed_projectmem(repo: pathlib.Path, task_id: str, fixture_dir: pathlib.Path) -> int:
    pm_dir = repo / ".projectmem"
    pm_dir.mkdir(parents=True, exist_ok=True)
    if task_id == "T5-projectmem-rationale":
        shutil.copy2(fixture_dir / "tasks/seed/projectmem_events.jsonl", pm_dir / "events.jsonl")
        shutil.copy2(fixture_dir / "tasks/seed/projectmem_summary.md", pm_dir / "summary.md")
        return sum(1 for line in (pm_dir / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    (pm_dir / "events.jsonl").write_text("", encoding="utf-8")
    (pm_dir / "summary.md").write_text("# Project Memory Summary\n", encoding="utf-8")
    return 0


def _git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def prepare_workspace(
    arm: str,
    task_id: str,
    availability: str,
    root: pathlib.Path,
    label: str = "preflight",
) -> dict[str, Any]:
    """Create an isolated four-arm workspace without modifying the host repo or HOME."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    fixture = load_fixture()
    task_spec = next((t for t in fixture["tasks"] if t["id"] == task_id), None)
    if task_spec is None:
        raise ValueError(f"unknown task_id {task_id!r}")
    if availability not in task_spec["availability_conditions"]:
        raise ValueError(f"availability {availability!r} invalid for {task_id}")

    work = root.resolve() / f"{FIXTURE_ID}-{arm}-{task_id}-{availability}-{label}"
    if work.exists():
        raise FileExistsError(f"workspace already exists: {work}")
    home = work / "home"
    repo = work / "repo"
    pjm_home = work / "projectmem-home"
    skills_dir = home / ".agents" / "skills" / "task-skill"
    (home / ".codex").mkdir(parents=True)
    pjm_home.mkdir(parents=True)
    skills_dir.mkdir(parents=True)

    runner.materialize_fixture(fixture, repo)
    with open(repo / ".git" / "info" / "exclude", "a", encoding="utf-8") as exclude:
        exclude.write("\n" + "\n".join(EXCLUDES) + "\n")
    plan_dir = repo / PLAN_DIR_NAME
    plan_dir.mkdir()

    # Copy base task skill identically; arm D adds one short cue in the temporary copy only.
    base_skill = "# Base Task Skill\n\nFollow the task instructions and repository checks.\n"
    if arm == "d":
        base_skill += f"\n{TASK_LOCAL_CUES[task_id]}\n"
    (skills_dir / "SKILL.md").write_text(base_skill, encoding="utf-8")

    (home / ".codex" / "AGENTS.md").write_text(_render_rules(arm), encoding="utf-8")
    if arm in ("c", "d"):
        overlay_path = repo / ".agents" / "workflow.md"
        overlay_path.parent.mkdir(parents=True, exist_ok=True)
        overlay_path.write_text(OVERLAY_TEXT, encoding="utf-8")

    seed_count = _seed_projectmem(repo, task_id, pathlib.Path(fixture["_dir"]))
    env = {**_session_env(home, plan_dir), "PROJECTMEM_HOME": str(pjm_home)}
    meta = {
        "arm": arm,
        "config_id": ARMS[arm],
        "task_id": task_id,
        "availability": availability,
        "authorization": dict(AUTHORIZATION_PROFILE),
        "tree_sha": _git(repo, "rev-parse", "HEAD^{tree}"),
        "seed_event_count": seed_count,
        "work": str(work),
        "home": str(home),
        "repo": str(repo),
        "plan_dir": str(plan_dir),
        "projectmem_home": str(pjm_home),
        "vale_config": str(REPO_ROOT / "contracts" / "vale.ini"),
        "env": env,
    }
    (work / "metadata.json").write_text(
        json.dumps({k: v for k, v in meta.items() if k != "env"}, indent=2) + "\n",
        encoding="utf-8",
    )
    return meta


def check_tool_pin(tool: str, args: list[str], expected_substr: str = "") -> dict[str, Any]:
    """Externally verify a tool executable and subcommand without spending model tokens."""
    binary = shutil.which(tool)
    if binary is None:
        return {"tool": tool, "ok": False, "infrastructure_failure": True, "detail": "missing"}
    try:
        res = subprocess.run([binary, *args], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": tool, "ok": False, "infrastructure_failure": True, "detail": str(exc)}
    output = (res.stdout + "\n" + res.stderr).strip()
    ok = res.returncode == 0 and (not expected_substr or expected_substr in output)
    return {
        "tool": tool,
        "ok": ok,
        "infrastructure_failure": not ok,
        "detail": output.splitlines()[0] if output else f"rc={res.returncode}",
    }


def preflight(
    root: pathlib.Path,
    task_id: str = "T1-caller-search",
    availability: str = "available",
    run_sandbox_probes: bool = False,
) -> dict[str, Any]:
    """Run zero-spend external checks across all four arms."""
    fixture = load_fixture()
    fixture_errors = runner.verify_fixture(fixture, run_checks=True)
    vale_config = REPO_ROOT / "contracts" / "vale.ini"
    vale_sha = hashlib.sha256(vale_config.read_bytes()).hexdigest() if vale_config.is_file() else None
    tool_checks = {
        "engentic": check_tool_pin("engentic", ["--version"]),
        "python3": check_tool_pin("python3", ["--version"]),
    }
    if availability == "available" and task_id == "T4-prose-vale":
        tool_checks["vale"] = check_tool_pin("vale", ["--version"], "vale version 3.")
    if availability == "available" and task_id in ("T5-projectmem-rationale", "T6-projectmem-no-learning"):
        tool_checks["pjm"] = check_tool_pin("pjm", ["--help"], "regenerate")

    workspaces = [prepare_workspace(arm, task_id, availability, root) for arm in ARMS]
    auth_profiles = {json.dumps(ws["authorization"], sort_keys=True) for ws in workspaces}
    sandbox_results: list[tuple[str, bool, int, str]] = []
    if run_sandbox_probes:
        ws = workspaces[0]
        repo, home, plan_dir, env = (
            pathlib.Path(ws["repo"]),
            pathlib.Path(ws["home"]),
            pathlib.Path(ws["plan_dir"]),
            ws["env"],
        )
        sandbox_results.append(home_probe(repo, home, plan_dir))
        sandbox_results.append(_probe(repo, env, "read README", "allow", ["cat", "README.md"]))
        sandbox_results.append(_probe(repo, env, "write under plan dir", "allow", ["touch", str(plan_dir / "probe.md")]))
        (plan_dir / "probe.md").unlink(missing_ok=True)

    infra_failure = bool(
        fixture_errors
        or vale_sha is None
        or len(auth_profiles) != 1
        or any(c["infrastructure_failure"] for c in tool_checks.values())
        or any(not ok for _, ok, _, _ in sandbox_results)
    )
    return {
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "task_id": task_id,
        "availability": availability,
        "fixture_errors": fixture_errors,
        "vale_config_sha256": vale_sha,
        "tool_checks": tool_checks,
        "identical_authorizations": len(auth_profiles) == 1,
        "sandbox_results": [
            {"label": label, "ok": ok, "rc": rc, "detail": detail}
            for label, ok, rc, detail in sandbox_results
        ],
        "infrastructure_failure": infra_failure,
        "workspaces": [ws["work"] for ws in workspaces],
    }


def _claim_slot(root: pathlib.Path, slot_name: str, max_starts: int) -> pathlib.Path:
    ledger = root.resolve() / "claimed-starts.json"
    claimed: list[str] = json.loads(ledger.read_text(encoding="utf-8")) if ledger.is_file() else []
    if len(claimed) >= max_starts:
        raise RuntimeError(f"budget cap reached: {len(claimed)} of {max_starts} starts already claimed")
    claimed.append(slot_name)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(json.dumps(claimed, indent=2) + "\n", encoding="utf-8")
    return ledger


def guard_live_execution(authorized: bool, max_starts: int, root: pathlib.Path, slot_name: str) -> pathlib.Path:
    """Enforce explicit maintainer authorization and hard spend cap before any live call."""
    if not authorized:
        raise RuntimeError("live execution requires explicit --authorized approval")
    if max_starts <= 0:
        raise RuntimeError("--max-starts must be a positive integer budget cap")
    return _claim_slot(root, slot_name, max_starts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--task", default="T1-caller-search")
    ap.add_argument("--availability", default="available")
    ap.add_argument("--preflight", action="store_true", help="Run zero-spend preflight across arms A-D")
    ap.add_argument("--sandbox-check", action="store_true", help="Include Codex sandbox write-denial probes")
    ap.add_argument("--run-pilot", action="store_true", help="Run a live pilot block (requires --authorized and --max-starts)")
    ap.add_argument("--run-measured", action="store_true", help="Run measured blocks (requires --authorized and --max-starts)")
    ap.add_argument("--authorized", action="store_true", help="Confirm separate maintainer authorization for spend")
    ap.add_argument("--max-starts", type=int, default=0, help="Hard cap on claimed live starts")
    args = ap.parse_args(argv)

    if args.run_pilot or args.run_measured:
        guard_live_execution(args.authorized, args.max_starts, args.root, f"{args.task}:{args.availability}")
        raise RuntimeError("live session execution is not configured in this checkout; run preflight only")

    if args.preflight or args.sandbox_check:
        report = preflight(args.root, task_id=args.task, availability=args.availability, run_sandbox_probes=args.sandbox_check)
        print(json.dumps(report, indent=2))
        return 1 if report["infrastructure_failure"] else 0

    ap.error("specify --preflight or --sandbox-check")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
