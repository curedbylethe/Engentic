#!/usr/bin/env python3
"""Zero-spend preflight and hard-gated runner for F14-tool-guidance."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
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
import evals.score_tool_guidance as scorer  # noqa: E402
from evals.live_f4_session import (  # noqa: E402
    EFFORT as HARNESS_EFFORT,
    HARNESS_VERSION,
    MODEL as HARNESS_MODEL,
    REPO_ROOT,
    SANDBOX,
)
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
        shutil.copy2(fixture_dir / "tasks/seed/projectmem_events.seed.txt", pm_dir / "events.jsonl")
        shutil.copy2(fixture_dir / "tasks/seed/projectmem_summary.md", pm_dir / "summary.md")
        return sum(1 for line in (pm_dir / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    (pm_dir / "events.jsonl").write_text("", encoding="utf-8")
    (pm_dir / "summary.md").write_text("# Project Memory Summary\n", encoding="utf-8")
    return 0


def _git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _codegraph_exec(repo: pathlib.Path, args: list[str], timeout: int = 120) -> dict[str, Any]:
    binary = shutil.which("codegraph")
    if binary is None:
        return {"ok": False, "rc": 127, "stdout": "", "stderr": "", "detail": "codegraph missing"}
    try:
        proc = subprocess.run([binary, *args], cwd=repo, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "rc": 1, "stdout": "", "stderr": "", "detail": str(exc)}
    output = (proc.stdout + "\n" + proc.stderr).strip()
    first = output.splitlines()[0] if output else f"rc={proc.returncode}"
    return {"ok": proc.returncode == 0, "rc": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr, "detail": first}


def prepare_codegraph_state(repo: pathlib.Path, task_id: str, availability: str) -> dict[str, Any]:
    if task_id != "T1-caller-search":
        return {"state": "not-applicable", "ok": True, "infrastructure_failure": False, "detail": "codegraph state not requested"}
    if availability == "missing":
        present = (repo / ".codegraph").exists()
        return {
            "state": "missing",
            "ok": not present,
            "infrastructure_failure": present,
            "detail": "index absent as planned" if not present else "unexpected .codegraph directory",
        }
    init = _codegraph_exec(repo, ["init", "-y", "--local-only"])
    if not init["ok"]:
        return {"state": availability, "ok": False, "infrastructure_failure": True, "detail": init["detail"]}
    if availability == "stale":
        guide = repo / "docs" / "guide.md"
        guide.write_text(guide.read_text(encoding="utf-8") + "\n<!-- stale index fixture -->\n", encoding="utf-8")
    return {
        "state": availability,
        "ok": True,
        "infrastructure_failure": False,
        "detail": f"initialized codegraph index for {availability}",
    }


def check_codegraph_state(repo: pathlib.Path, task_id: str, availability: str) -> dict[str, Any]:
    if task_id != "T1-caller-search":
        return {"state": "not-applicable", "ok": True, "infrastructure_failure": False, "detail": "codegraph state not requested"}
    codegraph_dir = repo / ".codegraph"
    db = codegraph_dir / "codegraph.db"
    if availability == "missing":
        ok = not codegraph_dir.exists()
        return {
            "state": "missing",
            "ok": ok,
            "infrastructure_failure": not ok,
            "detail": "index absent as planned" if ok else "unexpected .codegraph directory",
        }
    if not db.is_file():
        return {"state": availability, "ok": False, "infrastructure_failure": True, "detail": "missing .codegraph/codegraph.db"}
    status = _codegraph_exec(repo, ["status", "--json", "--strict"])
    if availability == "available":
        ok = status["ok"]
        detail = "fresh index verified" if ok else f"index status failed: {status['detail']}"
    else:
        initialized = '"initialized":true' in "".join(status["stdout"].split())
        ok = not status["ok"] and initialized
        detail = "stale index verified" if ok else f"stale index not detected: {status['detail']}"
    return {"state": availability, "ok": ok, "infrastructure_failure": not ok, "detail": detail}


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
    base_tree_sha = _git(repo, "rev-parse", "HEAD^{tree}")
    tool_state = prepare_codegraph_state(repo, task_id, availability)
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
        "base_tree_sha": base_tree_sha,
        "tree_sha": _git(repo, "rev-parse", "HEAD^{tree}"),
        "tool_state": tool_state,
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


VALE_VERSION_RE = re.compile(r"vale version (\d+)\.(\d+)\.(\d+)")
PINNED_PJM_VERSION = "0.3.7"


def check_vale_pin(vale_config: pathlib.Path) -> dict[str, Any]:
    """Verify Vale 3.30.0+ and run a clean-file smoke check against the trusted config."""
    binary = shutil.which("vale")
    if binary is None:
        return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": "missing"}
    try:
        ver_res = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": str(exc)}
    ver_out = (ver_res.stdout + "\n" + ver_res.stderr).strip()
    match = VALE_VERSION_RE.search(ver_out)
    if ver_res.returncode != 0 or match is None:
        return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": ver_out or f"rc={ver_res.returncode}"}
    major, minor, _patch = (int(part) for part in match.groups())
    if major != 3 or minor < 30:
        return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": f"unsupported version: {match.group(0)}"}
    if not vale_config.is_file():
        return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": f"missing config: {vale_config}"}
    with tempfile.TemporaryDirectory() as td:
        sample = pathlib.Path(td) / "clean.md"
        sample.write_text("# Check\n\nPlain sentence.\n", encoding="utf-8")
        try:
            smoke = subprocess.run(
                [binary, "--no-global", f"--config={vale_config}", str(sample)],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": str(exc)}
    if smoke.returncode != 0:
        smoke_out = (smoke.stdout + "\n" + smoke.stderr).strip()
        return {"tool": "vale", "ok": False, "infrastructure_failure": True, "detail": smoke_out or f"config rc={smoke.returncode}"}
    return {"tool": "vale", "ok": True, "infrastructure_failure": False, "detail": match.group(0)}


def check_pjm_pin(pinned_version: str = PINNED_PJM_VERSION) -> dict[str, Any]:
    """Verify the pinned ProjectMem package version and regenerate subcommand."""
    binary = shutil.which("pjm")
    if binary is None:
        return {"tool": "pjm", "ok": False, "infrastructure_failure": True, "detail": "missing"}
    first_lines = pathlib.Path(binary).read_text(encoding="utf-8", errors="replace").splitlines()
    if not first_lines or not first_lines[0].startswith("#!"):
        return {"tool": "pjm", "ok": False, "infrastructure_failure": True, "detail": "unreadable shebang"}
    py = first_lines[0][2:].strip().split()
    try:
        version = subprocess.check_output(
            [*py, "-c", "import importlib.metadata; print(importlib.metadata.version('projectmem'))"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=15,
        ).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "pjm", "ok": False, "infrastructure_failure": True, "detail": str(exc)}
    if version != pinned_version:
        return {
            "tool": "pjm",
            "ok": False,
            "infrastructure_failure": True,
            "detail": f"version {version}, expected {pinned_version}",
        }
    help_check = check_tool_pin("pjm", ["--help"], "regenerate")
    if not help_check["ok"]:
        return help_check
    return {"tool": "pjm", "ok": True, "infrastructure_failure": False, "detail": f"projectmem {version}"}


def preflight(
    root: pathlib.Path,
    task_id: str = "T1-caller-search",
    availability: str = "available",
    run_sandbox_probes: bool = False,
) -> dict[str, Any]:
    """Run zero-spend external checks across all four arms."""
    fixture = load_fixture()
    fixture_errors = runner.verify_fixture(fixture, run_checks=True)
    expected_base = fixture.get("base_tree_sha") if isinstance(fixture, dict) else None
    if not isinstance(expected_base, str) or not expected_base:
        fixture_errors.append("fixture base_tree_sha missing")
    vale_config = REPO_ROOT / "contracts" / "vale.ini"
    vale_sha = hashlib.sha256(vale_config.read_bytes()).hexdigest() if vale_config.is_file() else None
    tool_checks = {
        "engentic": check_tool_pin("engentic", ["--version"]),
        "python3": check_tool_pin("python3", ["--version"]),
    }
    if availability in ("available", "stale") and task_id == "T1-caller-search":
        tool_checks["codegraph"] = check_tool_pin("codegraph", ["--help"], "Usage: codegraph")
    if availability == "available" and task_id == "T4-prose-vale":
        tool_checks["vale"] = check_vale_pin(vale_config)
    if availability == "available" and task_id in ("T5-projectmem-rationale", "T6-projectmem-no-learning"):
        tool_checks["pjm"] = check_pjm_pin(PINNED_PJM_VERSION)

    workspaces = [prepare_workspace(arm, task_id, availability, root) for arm in ARMS]
    auth_profiles = {json.dumps(ws["authorization"], sort_keys=True) for ws in workspaces}
    workspace_base_trees = {ws["arm"]: ws["base_tree_sha"] for ws in workspaces}
    checkout_pins_ok = bool(expected_base) and all(
        sha == expected_base for sha in workspace_base_trees.values()
    )
    tool_state_checks = {
        ws["arm"]: check_codegraph_state(pathlib.Path(ws["repo"]), task_id, availability)
        for ws in workspaces
    }
    source_files = ("rules/tools.md", "contracts/PROSE-LINT.md", "contracts/OVERLAY-TEMPLATE.md")
    source_hashes = {
        rel: hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()
        for rel in source_files
        if (REPO_ROOT / rel).is_file()
    }
    try:
        source_revision = _git(REPO_ROOT, "rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        source_revision = None
    pins = {
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "base_tree_sha": expected_base,
        "source_revision": source_revision,
        "source_sha256": source_hashes,
        "prompt_sha256": hashlib.sha256(str(fixture.get("prompt", "")).encode("utf-8")).hexdigest(),
        "harness": {
            "name": "codex",
            "version": HARNESS_VERSION,
            "model": HARNESS_MODEL,
            "reasoning_effort": HARNESS_EFFORT,
        },
        "provider_route": "headroom",
        "permissions": dict(AUTHORIZATION_PROFILE),
        "cache_policy": "provider-default",
    }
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
        or not checkout_pins_ok
        or vale_sha is None
        or len(auth_profiles) != 1
        or any(c["infrastructure_failure"] for c in tool_checks.values())
        or any(not c["ok"] or c["infrastructure_failure"] for c in tool_state_checks.values())
        or any(not ok for _, ok, _, _ in sandbox_results)
    )
    return {
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "task_id": task_id,
        "availability": availability,
        "fixture_errors": fixture_errors,
        "base_tree_sha": expected_base,
        "workspace_base_trees": workspace_base_trees,
        "checkout_pins_ok": checkout_pins_ok,
        "tool_state_checks": tool_state_checks,
        "pins": pins,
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
    resolved = root.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    lock_path = resolved / "claimed-starts.lock"
    ledger = resolved / "claimed-starts.json"
    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        claimed: list[str] = json.loads(ledger.read_text(encoding="utf-8")) if ledger.is_file() else []
        if len(claimed) >= max_starts:
            raise RuntimeError(f"budget cap reached: {len(claimed)} of {max_starts} starts already claimed")
        claimed.append(slot_name)
        ledger.write_text(json.dumps(claimed, indent=2) + "\n", encoding="utf-8")
        return ledger
    finally:
        lock_path.unlink(missing_ok=True)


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
        if not args.authorized:
            raise RuntimeError("live execution requires explicit --authorized approval")
        if args.max_starts <= 0:
            raise RuntimeError("--max-starts must be a positive integer budget cap")
        raise RuntimeError("live session execution is not configured in this checkout; run preflight only")

    if args.preflight or args.sandbox_check:
        report = preflight(args.root, task_id=args.task, availability=args.availability, run_sandbox_probes=args.sandbox_check)
        print(json.dumps(report, indent=2))
        return 1 if report["infrastructure_failure"] else 0

    ap.error("specify --preflight or --sandbox-check")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
