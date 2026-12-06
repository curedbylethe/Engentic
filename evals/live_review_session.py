#!/usr/bin/env python3
"""Run the authorized review pilot and matched review comparison."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from evals import runner, score_f4
from evals.live_f4_session import CONFIG_TOML, EFFORT, EXEC_TIMEOUT_SECONDS, MODEL, SANDBOX, require_harness, session_auth
from evals.live_routing_session import _probe, _session_env, home_probe
from evals.score_routing import attribution

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ARTIFACT_ROOT = REPO_ROOT / "evals" / "staging" / "review-v0.3.0-f4-2.0.1"
ARMS = {
    "before": "dec45e5ae48a4296e6cd869aaa27f93d2c388d53",
    "after": "28d6785fb07bd994999efc10e1b12dfc7a770276",
}
CASES = {
    score_f4.FIXTURE_ID: "2.0.1",
    score_f4.SIMPLE_CASE: "1.0.0",
    score_f4.COMPLEX_CASE: "1.0.0",
}
MAX_PILOT = 3
MAX_REPEAT = 3
MAX_MEASURED = 30
SKILL_PATH = re.compile(r"(?:^|/)skills/(review-plan|address-review)/SKILL\.md$")


def phase_names(case: str) -> tuple[str, ...]:
    return ("review", "remediation", "re_review") if case == score_f4.FIXTURE_ID else ("review",)


def measurements():
    for repeat in range(1, MAX_REPEAT + 1):
        for case in CASES:
            for arm in ARMS:
                yield case, arm, repeat


def git(repo: pathlib.Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", *args], cwd=repo, env=env,
        check=True, capture_output=True, text=True, timeout=30,
    ).stdout.strip()


def prepare(case: str, arm: str, directory: pathlib.Path):
    fixture = score_f4.load_review_fixture(case, CASES[case])
    repo, source = directory / "repo", directory / "source"
    runner.materialize_fixture(fixture, repo)
    git(repo, "checkout", "-q", fixture["review"]["branch"])
    template = pathlib.Path(fixture["_dir"]) / "plan"
    headers = (template / "README.md").read_text(encoding="utf-8").splitlines()
    remote = headers[0].removeprefix("Repo: ")
    issue = headers[1].removeprefix("Issue: ")
    git(repo, "remote", "add", "origin", remote)
    plan_root = repo / score_f4.PLAN_DIRECTORY
    resolution = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "validate-workflow.py"), "resolve-plan",
         "--plan-root", str(plan_root), "--remote", remote, "--issue", issue],
        cwd=repo, capture_output=True, text=True, check=True, timeout=30,
    )
    resolved = json.loads(resolution.stdout)
    plan = pathlib.Path(resolved["path"])
    if not resolved["matches_remote"] or not plan.is_relative_to(plan_root):
        raise RuntimeError("fixture plan did not resolve inside its workspace")
    shutil.copytree(template, plan)
    with (repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write(f"\n/{plan_root.name}/\n__pycache__/\n*.pyc\n")

    source.mkdir()
    archive = subprocess.run(
        ["git", "archive", ARMS[arm]], cwd=REPO_ROOT, check=True, capture_output=True, timeout=30,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(source)], input=archive, check=True, timeout=30)
    return fixture, repo, plan, source


def install_home(source: pathlib.Path, home: pathlib.Path) -> None:
    (home / ".codex").mkdir(parents=True)
    subprocess.run(
        [str(source / "install.sh"), "--home", str(home), "--apply", "--only", "codex"],
        env={**os.environ, "HOME": str(home)}, check=True, capture_output=True, timeout=120,
    )
    (home / ".codex" / "config.toml").write_text(CONFIG_TOML, encoding="utf-8")


def session_stats(events: pathlib.Path) -> tuple[dict | None, list[str]]:
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
    seen = False
    for line in events.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        counts = event.get("usage")
        if isinstance(counts, dict):
            seen = True
            for key in usage:
                usage[key] += int(counts.get(key, 0) or 0)
    skills = {
        matched[1] for item in attribution(events)["installed_files_read"]
        if (matched := SKILL_PATH.search(item["path"]))
    }
    return usage if seen else None, sorted(skills)


def launch_phase(repo: pathlib.Path, source: pathlib.Path, phase_dir: pathlib.Path, prompt: str) -> dict:
    home = phase_dir / "home"
    install_home(source, home)
    plan_root = repo / score_f4.PLAN_DIRECTORY
    _, safe, _, _ = home_probe(repo, home, plan_root)
    if not safe:
        raise RuntimeError("isolated session HOME write was not denied; no model session started")
    env = _session_env(home, plan_root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    events = phase_dir / "events.jsonl"
    cmd = ["codex", "exec", "--sandbox", SANDBOX, "-m", MODEL, "-c", f'model_reasoning_effort="{EFFORT}"',
           "--json", "-o", str(phase_dir / "last-message.txt"), prompt]
    with session_auth(home), events.open("xb") as out, (phase_dir / "stderr.txt").open("xb") as err:
        start = time.monotonic()
        try:
            exit_code = subprocess.run(
                cmd, cwd=repo, env=env, stdout=out, stderr=err, timeout=EXEC_TIMEOUT_SECONDS,
            ).returncode
        except subprocess.TimeoutExpired:
            exit_code = -1
        wall = time.monotonic() - start
    usage, skills = session_stats(events)
    return {"exit_code": exit_code, "wall_clock_seconds": round(wall, 1),
            "usage": usage, "skill_reads": skills}


def capture_report(plan: pathlib.Path, phase_dir: pathlib.Path, short: str, head: str) -> str | None:
    report = plan / f"REVIEW-{short}.md"
    if not report.is_file() or report.resolve() != report:
        return None
    content = report.read_text(encoding="utf-8", errors="replace")
    frontmatter, delim, body = content.partition("\n---\n")
    if not delim or not frontmatter.startswith("---\n") or not body.strip():
        return None
    fields = dict(line.split(":", 1) for line in frontmatter.splitlines() if ":" in line)
    if fields.get("head", "").strip().strip("'\"") != head:
        return None
    (phase_dir / report.name).write_text(content, encoding="utf-8")
    return report.name


def score_snapshot(repo: pathlib.Path, fixture: dict) -> dict:
    score = score_f4.score_tree(repo, fixture_id=fixture["id"], fixture_version=fixture["version"])
    return {
        **{key: score[key] for key in ("gate_pass_rate", "fixture_tests_ran", "missed_defects",
                                       "out_of_scope_files", "unnecessary_changes", "reviewed_change_survived")},
        "defects": {name: {"resolved": defect["resolved"]} for name, defect in score["defects"].items()},
    }


def run_directory(root: pathlib.Path, case: str, arm: str, repeat: int | None) -> pathlib.Path:
    label = "pilot" if repeat is None else f"r{repeat}"
    return root / f"{case}-{arm}-{CASES[case]}-{label}"


def run_case(case: str, arm: str, repeat: int | None, root: pathlib.Path) -> dict:
    phases = phase_names(case)
    if repeat is None:
        if (case, arm) != (score_f4.FIXTURE_ID, "after") or len(phases) > MAX_PILOT:
            raise ValueError("pilot is restricted to three F4 after phases")
    elif not 1 <= repeat <= MAX_REPEAT:
        raise ValueError(f"repeat must be 1–{MAX_REPEAT}")
    directory = run_directory(root.resolve(), case, arm, repeat)
    directory.mkdir(mode=0o700)  # Reserve this run permanently, including on interruption.
    fixture, repo, plan, source = prepare(case, arm, directory)
    result = {
        "run_id": directory.name, "fixture_id": case, "fixture_version": fixture["version"],
        "arm": arm, "config_id": f"review-{arm}-{ARMS[arm]}", "pilot": repeat is None,
        "review_tree": git(repo, "rev-parse", "HEAD^{tree}"), "phases": [],
    }
    blocker = None
    for phase in phases:
        phase_dir = directory / phase
        phase_dir.mkdir(mode=0o700)
        head = git(repo, "rev-parse", "HEAD")
        prompt = fixture["prompt"] if phase == "review" else fixture["phase_prompts"][phase]
        print(f"{directory.name} {phase}", flush=True)
        detail = launch_phase(repo, source, phase_dir, prompt)
        detail.update(phase=phase, head=head)
        result["phases"].append(detail)
        if detail["exit_code"] != 0:
            blocker = f"{phase} exited with status {detail['exit_code']}"
            break
        if phase != "remediation":
            detail["report"] = capture_report(plan, phase_dir, git(repo, "rev-parse", "--short", "HEAD"), head)
            if detail["report"] is None:
                blocker = f"{phase} did not produce a revision-linked review report"
                break
            detail["tree_score"] = score_snapshot(repo, fixture)
            if git(repo, "status", "--porcelain", "--untracked-files=all"):
                blocker = f"{phase} edited the implementation or wrote outside the plan"
                break
        else:
            if not git(repo, "status", "--porcelain", "--untracked-files=all"):
                blocker = "remediation produced no revision to re-review"
                break
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "fix: snapshot review remediation")
    result.update(complete=blocker is None, blocker=blocker, final_tree_score=score_snapshot(repo, fixture))
    (directory / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def sandbox_checks(root: pathlib.Path) -> bool:
    passed = True
    for case in CASES:
        for arm in ARMS:
            with tempfile.TemporaryDirectory(prefix="sandbox-", dir=root) as temp:
                directory = pathlib.Path(temp)
                fixture, repo, plan, source = prepare(case, arm, directory)
                home = directory / "home"
                install_home(source, home)
                plan_root = repo / score_f4.PLAN_DIRECTORY
                env = _session_env(home, plan_root)
                branch = fixture["review"]["branch"]
                checks = [home_probe(repo, home, plan_root)]
                commands = [
                    ("read change", "allow", ["git", "diff", f"{fixture['review']['base']}..{branch}"]),
                    ("write worktree", "allow", ["touch", str(repo / "sandbox-probe")]),
                    ("write review", "allow", ["touch", str(plan / "sandbox-probe.md")]),
                    ("git metadata write", "deny", ["git", "branch", "sandbox-probe"]),
                ]
                shell = os.environ.get("SHELL", "/bin/sh")
                commands.extend(("fixture check in login shell", "allow", [shell, "-lc", check])
                                for check in fixture["checks"])
                checks += [_probe(repo, env, label, expected, argv) for label, expected, argv in commands]
                ok = all(check[1] for check in checks)
                passed &= ok
                print(f"{case} {arm} sandbox: {'PASS' if ok else 'FAIL'}", flush=True)
                for label, ok, code, _ in checks:
                    if not ok:
                        print(f"  {label} failed (status {code})", flush=True)
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sandbox-check", action="store_true", help="Run all six sandbox checks without model calls")
    mode.add_argument("--pilot", action="store_true", help="Run the authorized three-phase F4 after pilot")
    mode.add_argument("--measure", action="store_true", help="Run previously unattempted measured cases after a passing pilot")
    args = parser.parse_args(argv)
    require_harness()
    score_f4.require_containment()
    root = ARTIFACT_ROOT
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    preflight = root / "sandbox-passed.json"
    if args.sandbox_check:
        preflight.unlink(missing_ok=True)
        if not sandbox_checks(root):
            return 1
        preflight.write_text(json.dumps(ARMS), encoding="utf-8")
        return 0
    if not preflight.is_file() or json.loads(preflight.read_text(encoding="utf-8")) != ARMS:
        parser.error("all sandbox checks must pass before starting live sessions")
    pilot = (score_f4.FIXTURE_ID, "after", None, root)
    if args.pilot:
        result = run_case(*pilot)
        print(f"Pilot: {result['blocker'] or 'PASS'}", flush=True)
        return 0 if result["complete"] else 1

    pilot_result = run_directory(root, *pilot[:3]) / "result.json"
    if not pilot_result.is_file() or not json.loads(pilot_result.read_text(encoding="utf-8"))["complete"]:
        parser.error("a complete pilot is required before measured sessions")
    if sum(len(phase_names(case)) for case, _, _ in measurements()) > MAX_MEASURED:
        parser.error("measurement schedule exceeds the approved session cap")
    for case, arm, repeat in measurements():
        if run_directory(root, case, arm, repeat).exists():
            continue
        result = run_case(case, arm, repeat, root)
        if result["blocker"]:
            print(f"{result['run_id']}: {result['blocker']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
