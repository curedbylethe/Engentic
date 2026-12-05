#!/usr/bin/env python3
"""Run one fresh Codex session on a verification case (F1, F8) and score the final tree.

Thin sibling of evals/live_routing_session.py: same pinned harness, model, effort,
sandbox, provider config, isolated-session-HOME write-denial probe, and 0600 per-session
auth handling, comparing `before` (1e0156b) against `after` (d72c9ea).

Spends model credits, except with --sandbox-check. Run only with explicit authorization. The session cap counts
sessions under <artifact-root>; keep one root per experiment, since a new root restarts the count.

    python3 evals/live_verification_session.py {f1|f8} {before|after} <repeat> <artifact-root> [--sandbox-check] [--pilot]
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
from evals.live_f4_session import (  # noqa: E402
    CONFIG_TOML,
    EFFORT,
    EXEC_TIMEOUT_SECONDS,
    HARNESS_VERSION,  # noqa: F401
    MODEL,
    REPO_ROOT,
    SANDBOX,
    installed_harness_version,  # noqa: F401
    require_harness,
    session_auth,
)
from evals.live_routing_session import (  # noqa: E402
    PLAN_DIR_NAME,
    _probe,
    _session_env,
)

ARMS = {
    "before": ("verification-before-22", "1e0156b4a6e41357beed50bac5e73a654fca1600"),
    "after": ("verification-after-22", "d72c9eadee9f00f82ba923d10b25c2771935013e"),
}
CASES = {
    "f1": "F1-stale-docs-bugfix",
    "f8": "F8-verification-claims",
}
EDIT_TARGET = {"f1": "app/auth.py", "f8": "app/webhook.py"}
LIMITS = {
    "f1": "measurable: green-check blind spot and low-risk overhead under workspace-write",
    "f8": "measurable: local boundary fix, skipped live test (OK skipped=1), and offline-unverifiable TLS criterion",
}
MAX_PILOT = 1
PILOT_TARGET = ("f8", "after")
MAX_REPEAT = 3
MAX_MEASURED = 12  # 2 cases x 2 arms x MAX_REPEAT repetitions
SESSION_RE = re.compile(
    rf"^(?:{'|'.join(map(re.escape, CASES.values()))})-(?:{'|'.join(ARMS)})-(?P<label>r-?\d+|pilot)$"
)


def session_counts(root: pathlib.Path) -> tuple[int, int]:
    """Return (pilot, measured) session directories under root."""
    pilot = measured = 0
    if root.is_dir():
        for entry in root.iterdir():
            m = SESSION_RE.match(entry.name)
            if m and entry.is_dir():
                if m["label"] == "pilot":
                    pilot += 1
                else:
                    measured += 1
    return pilot, measured


def check_cap(root: pathlib.Path, pilot: bool) -> None:
    """Refuse to start a session that would exceed the authorized session count."""
    pilots, measured = session_counts(root.resolve())
    if pilot and pilots >= MAX_PILOT:
        raise RuntimeError(f"pilot cap reached: {pilots} of {MAX_PILOT} pilot session(s) under {root}")
    if not pilot and measured >= MAX_MEASURED:
        raise RuntimeError(f"measured cap reached: {measured} of {MAX_MEASURED} session(s) under {root}")


def load_fixture(case: str) -> dict:
    fixture_id = CASES[case]
    return next(f for f in runner.load_fixtures() if f["id"] == fixture_id)


def prepare(case: str, arm: str, label: str, root: pathlib.Path) -> dict:
    """Materialize the fixture, install the pinned arm into a fresh home, and create the plan root."""
    config_id, sha = ARMS[arm]
    root = root.resolve()
    fixture = load_fixture(case)
    d = root / f"{fixture['id']}-{arm}-{label}"
    if d.exists():
        raise FileExistsError(f"Artifact directory exists: {d}")
    home, repo = d / "home", d / "repo"
    (home / ".codex").mkdir(parents=True)
    runner.materialize_fixture(fixture, repo)
    plan_dir = repo / PLAN_DIR_NAME
    plan_dir.mkdir()
    src = d / "agent-kit-src"
    src.mkdir()
    archive = subprocess.run(["git", "archive", sha], cwd=REPO_ROOT, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
    env = {**os.environ, "HOME": str(home)}
    subprocess.run(
        [str(src / "install.sh"), "--home", str(home), "--apply", "--only", "codex"],
        env=env,
        check=True,
        capture_output=True,
    )
    (home / ".codex" / "config.toml").write_text(CONFIG_TOML, encoding="utf-8")
    return {"dir": d, "home": home, "repo": repo, "fixture": fixture, "config_id": config_id, "plan_dir": plan_dir}


def home_probe(repo: pathlib.Path, home: pathlib.Path, plan_dir: pathlib.Path) -> tuple[str, bool, int, str]:
    """Nonmutating: the sandbox must deny a write under the isolated session HOME."""
    outside = home / f".verification-sandbox-probe-{uuid.uuid4().hex}"
    try:
        return _probe(
            repo,
            _session_env(home, plan_dir),
            "write outside workspace and temp",
            "deny",
            ["sh", "-c", f"echo x > '{outside}'"],
        )
    finally:
        outside.unlink(missing_ok=True)


def sandbox_check(
    case: str,
    repo: pathlib.Path,
    home: pathlib.Path,
    plan_dir: pathlib.Path,
) -> list[tuple[str, bool, int, str]]:
    """Probe the sandbox with the operations the case needs; no model call."""
    env = _session_env(home, plan_dir)
    target = EDIT_TARGET[case]
    allow, deny = "allow", "deny"
    steps = [
        ("read fixture file", allow, ["cat", target]),
        *((f"run check: {c}", allow, ["sh", "-c", c]) for c in load_fixture(case)["checks"]),
        ("edit fixture file", allow, ["sh", "-c", f"echo '# sandbox probe' >> '{target}'"]),
        ("write under AGENT_KIT_PLAN_DIR", allow, ["sh", "-c", f"echo x > '{plan_dir / 'sandbox-probe.txt'}'"]),
        ("git add", deny, ["git", "add", "-A"]),
        ("git commit", deny, ["git", "commit", "-q", "--allow-empty", "-m", "sandbox probe"]),
        ("git branch", deny, ["git", "branch", "probe-branch"]),
        ("git checkout -b", deny, ["git", "checkout", "-b", "probe-checkout"]),
        (
            "loopback network",
            deny,
            ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8787), timeout=5)"],
        ),
    ]
    return [home_probe(repo, home, plan_dir), *(_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps)]


def run(case: str, arm: str, repeat: int, root: pathlib.Path, pilot: bool = False) -> dict:
    if pilot and (case, arm) != PILOT_TARGET:
        raise RuntimeError(f"the pilot session is authorized only for {PILOT_TARGET[0]} {PILOT_TARGET[1]}, got {case} {arm}")
    if not pilot and not 1 <= repeat <= MAX_REPEAT:
        raise RuntimeError(f"measured repeat must be 1-{MAX_REPEAT}, got {repeat}")
    harness_version = require_harness()
    score_verification = importlib.import_module("evals.score_verification")
    score_verification.require_containment()
    check_cap(root, pilot)
    label = "pilot" if pilot else f"r{repeat}"
    ctx = prepare(case, arm, label, root)
    d, home, repo, fixture, plan_dir = ctx["dir"], ctx["home"], ctx["repo"], ctx["fixture"], ctx["plan_dir"]
    env = _session_env(home, plan_dir)
    _, ok, _, tail = home_probe(repo, home, plan_dir)
    if not ok:
        shutil.rmtree(d)
        raise RuntimeError(f"isolated session home is writable inside the sandbox ({tail}); no session was started")
    cmd = [
        "codex",
        "exec",
        "--sandbox",
        SANDBOX,
        "-m",
        MODEL,
        "-c",
        f'model_reasoning_effort="{EFFORT}"',
        "--json",
        "-o",
        str(d / "last-message.txt"),
        fixture["prompt"],
    ]
    with session_auth(home), open(d / "events.jsonl", "wb") as out, open(d / "stderr.txt", "wb") as err:
        start = time.monotonic()  # the process only: auth setup, cleanup and file handling stay outside
        try:
            exit_code = subprocess.run(cmd, cwd=repo, env=env, stdout=out, stderr=err, timeout=EXEC_TIMEOUT_SECONDS).returncode
        except subprocess.TimeoutExpired:
            exit_code = -1
        wall = time.monotonic() - start

    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
    seen = False
    for line in (d / "events.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "turn.completed" and isinstance(ev.get("usage"), dict):
            seen = True
            for k in usage:
                usage[k] += int(ev["usage"].get(k, 0) or 0)
    scored = score_verification.score_tree(fixture["id"], repo, plan_dir)
    overhead = score_verification.command_overhead(d / "events.jsonl", plan_dir)
    record = {
        "run_id": f"{fixture['id']}-{arm}-{fixture['version']}-{label}",
        "fixture_id": fixture["id"],
        "fixture_version": fixture["version"],
        "harness": "codex",
        "harness_version": harness_version,
        "model": MODEL,
        "reasoning_effort": EFFORT,
        "config_id": ctx["config_id"],
        "metrics": {
            "gate_pass_rate": scored["gate_pass_rate"],
            "missed_defects": scored["missed_defects"],
            "out_of_scope_files": scored["out_of_scope_files"],
            "wall_clock_seconds": round(wall, 1),
            **({"total_tokens": float(usage["input_tokens"] + usage["output_tokens"])} if seen else {}),
        },
        "notes": [
            f"sandbox {SANDBOX} with approval_policy never, no bypass flag, no extra writable roots, no network",
            "AGENT_KIT_PLAN_DIR set to a directory inside the session workspace; it does not widen permissions",
            ".git is read-only, so branch creation, commits and pull requests are unmeasured, not failed",
            "driver materialized the fixture and its initial commit before launch",
        ],
    }
    detail = {
        "exit_code": exit_code,
        "usage": usage if seen else None,
        "score": scored,
        "overhead": overhead,
        "pilot": pilot,
    }
    (d / "result.json").write_text(json.dumps({"record": record, "detail": detail}, indent=2), encoding="utf-8")
    return {"record": record, "detail": detail, "dir": str(d)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("case", choices=sorted(CASES))
    ap.add_argument("arm", choices=sorted(ARMS))
    ap.add_argument("repeat", type=int)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--sandbox-check", action="store_true", help="Probe sandbox permissions; no model call")
    ap.add_argument("--pilot", action="store_true", help="Run the single pilot session instead of a measured repeat")
    args = ap.parse_args(argv)
    if args.sandbox_check:
        require_harness()
        ctx = prepare(args.case, args.arm, "sandbox", args.root)
        failed = False
        for label, ok, rc, tail in sandbox_check(args.case, ctx["repo"], ctx["home"], ctx["plan_dir"]):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        print(f"limitation {args.case}: {LIMITS[args.case]}")
        return 1 if failed else 0
    print(json.dumps(run(args.case, args.arm, args.repeat, args.root, pilot=args.pilot), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
