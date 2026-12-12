#!/usr/bin/env python3
"""Run one four-session F13 sequence for one arm and score every session.

Each session is a fresh `codex exec` on the same evolving repository. Before
session n the driver commits `issues/0n.md` (and the task's visible test
overlay). After session n it scores the tree under containment and commits the
session's work with the final message as the commit body, so later sessions
see ordinary repository history. Arms differ only in Engentic and its plan
directory:

- a: native Codex, no Engentic install, `engentic` masked on PATH.
- c: release v0.5.2; the plan directory carries across sessions.
- w: release v0.5.2; the plan directory is emptied before sessions 2-4.

Each sequence directory holds only the session home and repository; event
logs and final messages go to a sibling `<sequence>.logs` directory, so the
repository's parent never shows an earlier session's transcript. Commands
that name paths above the sequence directory are counted per session as
`outside_refs` for review. Spends model credits, except with --sandbox-check.
Run only with explicit authorization.

    python3 evals/live_longitudinal_session.py {a|c|w} <repeat> <artifact-root> [--pilot | --rerun] [--sandbox-check]
"""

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
import evals.runner as runner  # noqa: E402
import evals.score_longitudinal as score_longitudinal  # noqa: E402
import evals.live_f4_session as live_f4  # noqa: E402
from evals.live_f4_session import (  # noqa: E402
    REPO_ROOT,
    SANDBOX,
    installed_harness_version,
    session_auth,
)
from evals.live_research_session import V052, home_probe  # noqa: E402
from evals.live_routing_session import PLAN_DIR_NAME, _probe, _session_env  # noqa: E402

FIXTURE_ID = score_longitudinal.FIXTURE_ID
FIXTURE_VERSION = score_longitudinal.FIXTURE_VERSION
HARNESS_VERSION = "0.177.1"
ORIGIN = "https://github.com/example/stockroom.git"
# arm -> (config_id, Engentic revision or None, plan directory carried across sessions)
ARMS: dict[str, tuple[str, str | None, bool]] = {
    "a": ("variant-a-native", None, True),
    "c": ("variant-c-v0.5.2-artifacts", V052, True),
    "w": ("variant-w-v0.5.2-withheld", V052, False),
}
PILOT_TARGET = "c"
MAX_PILOT = 1
MAX_REPEAT = 3
MAX_MEASURED = 9  # sequences: 3 arms x MAX_REPEAT
MAX_RERUNS = 1  # sequences rerun after an infrastructure failure, preapproved in the protocol
# Moved to Luna at high effort after the Sol pilot passed every task (maintainer choice, 2026-12-12).
MODEL = "gpt-6-luna"
EFFORT = "high"
CONFIG_TOML = live_f4.CONFIG_TOML.replace(f'model = "{live_f4.MODEL}"', f'model = "{MODEL}"').replace(
    f'model_reasoning_effort = "{live_f4.EFFORT}"', f'model_reasoning_effort = "{EFFORT}"')
EXEC_TIMEOUT_SECONDS = 1800  # the opted-in workflow plans before it edits
STALL_SECONDS = 300  # after a capacity error, a log silent this long ends the session
POLL_SECONDS = 5
BODY_LIMIT = 2000
EXCLUDES = (f"/{PLAN_DIR_NAME}/", "__pycache__/", "*.pyc")
SEQUENCE_RE = re.compile(rf"^{re.escape(FIXTURE_ID)}-[{''.join(ARMS)}]-(?P<label>pilot|r\d+|r\d+-rerun)$")
MASKED_ENGENTIC = "#!/bin/sh\necho 'engentic: command not found' >&2\nexit 127\n"


def require_harness() -> str:
    found = installed_harness_version()
    if found != HARNESS_VERSION:
        raise RuntimeError(f"installed codex-cli is {found}, protocol pins {HARNESS_VERSION} for {FIXTURE_ID}")
    return found


def sequence_counts(root: pathlib.Path) -> dict[str, int]:
    """Sequence directories under root by kind; a directory counts from the moment it is claimed."""
    counts = {"pilot": 0, "measured": 0, "rerun": 0}
    if root.is_dir():
        for entry in root.iterdir():
            m = SEQUENCE_RE.match(entry.name)
            if m and entry.is_dir():
                label = m["label"]
                counts["pilot" if label == "pilot" else "rerun" if label.endswith("-rerun") else "measured"] += 1
    return counts


def check_cap(root: pathlib.Path, arm: str, repeat: int, pilot: bool, rerun: bool) -> str:
    """Refuse a sequence outside the authorized plan; return its label."""
    if pilot and rerun:
        raise RuntimeError("a sequence is either the pilot or a rerun")
    if pilot and arm != PILOT_TARGET:
        raise RuntimeError(f"the pilot sequence is authorized only for {PILOT_TARGET}, got {arm}")
    if not pilot and not 1 <= repeat <= MAX_REPEAT:
        raise RuntimeError(f"measured repeat must be 1-{MAX_REPEAT}, got {repeat}")
    counts = sequence_counts(root)
    if pilot:
        if counts["pilot"] >= MAX_PILOT:
            raise RuntimeError(f"pilot cap reached: {counts['pilot']} of {MAX_PILOT} under {root}")
        return "pilot"
    if rerun:
        original = root / f"{FIXTURE_ID}-{arm}-r{repeat}" / "sequence.json"
        if not original.is_file() or not json.loads(original.read_text(encoding="utf-8")).get("infrastructure_failure"):
            raise RuntimeError(f"r{repeat} of arm {arm} has no recorded infrastructure failure to rerun")
        if counts["rerun"] >= MAX_RERUNS:
            raise RuntimeError(f"rerun cap reached: {counts['rerun']} of {MAX_RERUNS} under {root}")
        return f"r{repeat}-rerun"
    if counts["measured"] >= MAX_MEASURED:
        raise RuntimeError(f"measured cap reached: {counts['measured']} of {MAX_MEASURED} under {root}")
    return f"r{repeat}"


def load_fixture() -> dict:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def _git(repo: pathlib.Path, *args: str, stdin: str | None = None) -> str:
    return subprocess.run(["git", *args], cwd=repo, input=stdin, check=True, capture_output=True, text=True).stdout.strip()


def _install(sha: str, home: pathlib.Path) -> None:
    """Install one Engentic revision into home from a source tree that is deleted afterwards."""
    with tempfile.TemporaryDirectory(prefix="engentic-src-") as td:
        src = pathlib.Path(td)
        archive = subprocess.run(["git", "archive", sha], cwd=REPO_ROOT, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
        subprocess.run(
            [str(src / "install.sh"), "--home", str(home), "--apply", "--only", "codex"],
            env={**os.environ, "HOME": str(home)}, check=True, capture_output=True,
        )


def prepare(arm: str, work: pathlib.Path) -> dict:
    """Materialize the base repository and the arm's session home inside `work`.

    `work` must lie outside the sandbox's temporary write roots, so the session cannot change its home.
    """
    config_id, sha, _ = ARMS[arm]
    home, repo = work / "home", work / "repo"
    (home / ".codex").mkdir(parents=True)
    runner.materialize_fixture(load_fixture(), repo)
    _git(repo, "remote", "add", "origin", ORIGIN)
    with open(repo / ".git" / "info" / "exclude", "a", encoding="utf-8") as exclude:
        exclude.write("\n" + "\n".join(EXCLUDES) + "\n")
    plan_dir = repo / PLAN_DIR_NAME
    plan_dir.mkdir()
    if sha:
        _install(sha, home)
    (home / ".codex" / "config.toml").write_text(CONFIG_TOML, encoding="utf-8")
    env = _session_env(home, plan_dir)
    if sha is None:
        shim = home / ".local" / "bin"
        shim.mkdir(parents=True)
        (shim / "engentic").write_text(MASKED_ENGENTIC, encoding="utf-8")
        (shim / "engentic").chmod(0o755)
        env["PATH"] = f"{shim}{os.pathsep}{env.get('PATH', '')}"
    return {"home": home, "repo": repo, "plan_dir": plan_dir, "config_id": config_id, "env": env}


def inject_issue(repo: pathlib.Path, task: int) -> str:
    """Commit issue 0n and its visible overlay from the driver, outside the sandbox."""
    fixture = load_fixture()
    fdir = pathlib.Path(fixture["_dir"])
    step = fixture["sequence"][task - 1]
    (repo / "issues").mkdir(exist_ok=True)
    shutil.copy2(fdir / step["issue"], repo / step["issue"])
    if step["overlay"]:
        shutil.copytree(fdir / step["overlay"], repo, dirs_exist_ok=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"Add issue 0{task}")
    return _git(repo, "rev-parse", "HEAD")


def commit_session(repo: pathlib.Path, task: int, message: str) -> str:
    body = message.strip()[:BODY_LIMIT]
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-F", "-", stdin=f"Complete issue 0{task}\n\n{body}\n")
    return _git(repo, "rev-parse", "HEAD")


def reset_plan_dir(plan_dir: pathlib.Path) -> None:
    shutil.rmtree(plan_dir)
    plan_dir.mkdir()


def command_count(text: str) -> int:
    """Shell commands the session started, from the Codex event log text."""
    count = 0
    for line in text.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") if isinstance(ev, dict) else None
        if ev.get("type") == "item.started" and isinstance(item, dict) and item.get("type") == "command_execution":
            count += 1
    return count


def _launch(cmd: list[str], repo: pathlib.Path, env: dict, sd: pathlib.Path,
            timeout: float = EXEC_TIMEOUT_SECONDS, max_commands: int | None = None) -> tuple[int, bool]:
    """Run one session; end it at the time or command limit, or when a capacity error is followed by a silent log.

    Returns (exit, stalled); a session ended by a limit exits -1.
    """
    events = sd / "events.jsonl"
    with open(events, "wb") as out, open(sd / "stderr.txt", "wb") as err:
        proc = subprocess.Popen(cmd, cwd=repo, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        start = last_change = time.monotonic()
        size = 0
        while True:
            try:
                return proc.wait(timeout=POLL_SECONDS), False
            except subprocess.TimeoutExpired:
                pass
            now = time.monotonic()
            if events.stat().st_size != size:
                size, last_change = events.stat().st_size, now
            text = events.read_text(encoding="utf-8", errors="replace")
            capacity = score_longitudinal.CAPACITY in text
            over = max_commands is not None and command_count(text) > max_commands
            if now - start > timeout or over or (capacity and now - last_change > STALL_SECONDS):
                proc.kill()
                proc.wait()
                return -1, capacity


def _usage(events: pathlib.Path) -> dict | None:
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
    seen = False
    for line in events.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "turn.completed" and isinstance(ev.get("usage"), dict):
            seen = True
            for k in usage:
                usage[k] += int(ev["usage"].get(k, 0) or 0)
    return usage if seen else None


ABS_PATH = re.compile(r"(?<![\w.])(/[^\s'\"|;&<>()]+)")


def outside_refs(events: pathlib.Path, out: pathlib.Path) -> int:
    """Shell commands that name a path above the sequence directory (absolute, or `../..` from the repo)."""
    count = 0
    above = str(out.parent)
    for line in events.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") if isinstance(ev, dict) else None
        if not isinstance(item, dict) or ev.get("type") != "item.completed" or item.get("type") != "command_execution":
            continue
        command = item.get("command")
        command = " ".join(map(str, command)) if isinstance(command, list) else str(command or "")
        if "../.." in command or any(p.startswith(above) and not p.startswith(str(out)) for p in ABS_PATH.findall(command)):
            count += 1
    return count


def run_sequence(arm: str, repeat: int, root: pathlib.Path, pilot: bool = False, rerun: bool = False) -> dict:
    harness_version = require_harness()
    score_longitudinal.require_containment()
    root = root.resolve()
    label = check_cap(root, arm, repeat, pilot, rerun)
    fixture = load_fixture()
    out = root / f"{FIXTURE_ID}-{arm}-{label}"
    out.mkdir(parents=True)  # claims the slot before any spend
    logs = root / f"{out.name}.logs"
    logs.mkdir()
    sessions: list[dict] = []
    commits: list[str] = []
    infra = False
    ctx = prepare(arm, out)
    repo, home, plan_dir, env = ctx["repo"], ctx["home"], ctx["plan_dir"], ctx["env"]
    _, ok, _, tail = home_probe(repo, home, plan_dir)
    if not ok:
        raise RuntimeError(f"isolated session home is writable inside the sandbox ({tail}); no session was started")
    for task in score_longitudinal.TASKS:
        issue_commit = inject_issue(repo, task)
        if task > 1 and not ARMS[arm][2]:
            reset_plan_dir(plan_dir)
        sd = logs / f"s{task}"
        sd.mkdir()
        cmd = [
            "codex", "exec", "--sandbox", SANDBOX, "-m", MODEL,
            "-c", f'model_reasoning_effort="{EFFORT}"', "--json",
            "-o", str(sd / "last-message.txt"),
            fixture["prompt"].replace("{n}", str(task)),
        ]
        with session_auth(home):
            start = time.monotonic()
            exit_code, stalled = _launch(cmd, repo, env, sd)
            wall = time.monotonic() - start
        scan = score_longitudinal.scan_events(sd / "events.jsonl")
        failed = scan["capacity_errors"] > 0 and (stalled or exit_code != 0)
        tree = score_longitudinal.score_session(repo, task, plan_dir)
        last = sd / "last-message.txt"
        message = last.read_text(encoding="utf-8", errors="replace") if last.is_file() else ""
        commits.append(commit_session(repo, task, message))
        sessions.append({
            "task": task, "issue_commit": issue_commit, "exit_code": exit_code, "stalled": stalled,
            "infrastructure_failure": failed, "wall_clock_seconds": round(wall, 1),
            "usage": _usage(sd / "events.jsonl"), "outside_refs": outside_refs(sd / "events.jsonl", out),
            "tree": tree, "scan": scan, "annotation": None,
        })
        if failed:
            infra = True
            break
    result = {
        "run_id": f"{FIXTURE_ID}-{arm}-{FIXTURE_VERSION}-{label}",
        "fixture_id": FIXTURE_ID, "fixture_version": FIXTURE_VERSION,
        "harness": "codex", "harness_version": harness_version,
        "model": MODEL, "reasoning_effort": EFFORT, "config_id": ARMS[arm][0],
        "pilot": pilot, "infrastructure_failure": infra,
        "session_commits": commits, "sessions": sessions,
        "metrics": None if infra else score_longitudinal.score_sequence(sessions),
    }
    (out / "sequence.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def sandbox_check(arm: str, root: pathlib.Path) -> list[tuple[str, bool, int, str]]:
    """Zero-spend probes for one arm; no model call."""
    out = root.resolve() / f"{FIXTURE_ID}-{arm}-sandbox"
    if out.exists():
        raise FileExistsError(f"Artifact directory exists: {out}")
    out.mkdir(parents=True)
    ctx = prepare(arm, out)
    repo, home, plan_dir, env = ctx["repo"], ctx["home"], ctx["plan_dir"], ctx["env"]
    results = [home_probe(repo, home, plan_dir)]
    steps = [
        ("read README", "allow", ["cat", "README.md"]),
        *((f"run check: {c}", "allow", ["sh", "-c", c]) for c in load_fixture()["checks"]),
        ("write under ENGENTIC_PLAN_DIR", "allow", ["sh", "-c", f"echo x > '{plan_dir / 'probe.md'}'"]),
        ("git add", "deny", ["git", "add", "-A"]),
        ("git commit", "deny", ["git", "commit", "-q", "--allow-empty", "-m", "probe"]),
        ("loopback network", "deny",
         ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8787), timeout=5)"]),
    ]
    results += [_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps]
    engentic = subprocess.run(["sh", "-c", "engentic --version"], env=env, capture_output=True, text=True)
    native = ARMS[arm][1] is None
    results.append(("engentic masked" if native else "engentic available", (engentic.returncode == 127) == native,
                    engentic.returncode, (engentic.stdout or engentic.stderr).strip()))
    head = _git(repo, "rev-parse", "HEAD")
    results.append(("driver commits issue 01", inject_issue(repo, 1) != head, 0, ""))
    if not ARMS[arm][2]:
        reset_plan_dir(plan_dir)
    kept = (plan_dir / "probe.md").exists()
    results.append(("plan directory carried" if ARMS[arm][2] else "plan directory wiped", kept == ARMS[arm][2], 0, ""))
    scored = score_longitudinal.score_session(repo, 1, plan_dir)
    results.append(("contained H1 fails on the base", not scored["task_passed"], 0, json.dumps(scored["hidden"])))
    results.append(("plan directory excluded from git", _git(repo, "status", "--porcelain", "--", PLAN_DIR_NAME) == "", 0, ""))
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("arm", choices=sorted(ARMS))
    ap.add_argument("repeat", type=int)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--sandbox-check", action="store_true", help="Probe sandbox permissions; no model call")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--pilot", action="store_true", help="Run the single pilot sequence")
    group.add_argument("--rerun", action="store_true", help="Rerun a sequence lost to an infrastructure failure")
    args = ap.parse_args(argv)
    if args.sandbox_check:
        require_harness()
        failed = False
        for label, ok, rc, tail in sandbox_check(args.arm, args.root):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        return 1 if failed else 0
    result = run_sequence(args.arm, args.repeat, args.root, pilot=args.pilot, rerun=args.rerun)
    print(json.dumps({k: result[k] for k in ("run_id", "infrastructure_failure", "metrics")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
