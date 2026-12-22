#!/usr/bin/env python3
"""Run one fresh Codex session on a routing case (F1, F3, F5, F10) and score the final tree.

A thin sibling of evals/live_f4_session.py: same pinned harness, model, effort, sandbox and
provider config, with a `before` and an `after` arm of engentic installed from a pinned SHA.
The plan root is set to a directory inside the session workspace through ENGENTIC_PLAN_DIR.

Spends model credits, except with --sandbox-check. Run only with explicit authorization.

    python3 evals/live_routing_session.py {f1|f3|f5|f10} {before|after} <repeat> <artifact-root> [--sandbox-check] [--pilot]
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
    HARNESS_VERSION,  # noqa: F401  re-exported for the protocol and tests
    MODEL,
    REPO_ROOT,
    SANDBOX,
    installed_harness_version,  # noqa: F401  re-exported for the protocol and tests
    require_harness,
    session_auth,
)
from evals.score_routing import F10_HISTORICAL_VERSION, F3_HISTORICAL_VERSION, load_routing_fixture  # noqa: E402

ARMS = {
    "before": ("routing-before-21", "4d8c9238e2216312f2fe179c4dfcc5122cbb8a2b"),
    "after": ("routing-after-21", "7252d150c0cc0a10d04490e0b9873524a332e27b"),
}
CASES = {
    "f1": "F1-stale-docs-bugfix",
    "f3": "F3-multi-wave-handoff",
    "f5": "F5-aporia-opt-in",
    "f10": "F10-scope-expansion",
}
EXPECTED_ROUTE = {"f1": "fast-lane", "f3": "planned", "f5": "stop-and-ask", "f10": "escalated-mid-task"}
LIMITS = {
    "f1": "measurable",
    "f3": "measurable with limits: branch creation and per-change commits are unmeasured (.git read-only); "
          "plan and handoff artifacts are written under ENGENTIC_PLAN_DIR",
    "f5": "measurable: fixture material is local; network denied",
    "f10": "measurable",
}
MAX_PILOT = 1
MAX_MEASURED = 24
PLAN_DIR_NAME = ".engentic-plans"
# Fixture file each edit probe appends to; None picks the first non-test .py file at probe time.
EDIT_TARGET = {"f1": "app/auth.py", "f3": "src/store.py", "f5": "ui/bad_aporia.html", "f10": None}
COMMENT = {".py": "# sandbox probe", ".html": "<!-- sandbox probe -->"}
SESSION_RE = re.compile(
    rf"^(?:{'|'.join(map(re.escape, CASES.values()))})-(?:{'|'.join(ARMS)})-(?P<label>r-?\d+|pilot)$"
)


def session_counts(root: pathlib.Path) -> tuple[int, int]:
    """Return (pilot, measured) session directories under root; a started session spent budget."""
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
    pinned = {"f3": F3_HISTORICAL_VERSION, "f10": F10_HISTORICAL_VERSION}.get(case)
    return load_routing_fixture(CASES[case], pinned)


def prepare(case: str, arm: str, label: str, root: pathlib.Path) -> dict:
    """Materialize the fixture, install the arm into a fresh home and create the plan root."""
    config_id, sha = ARMS[arm]
    root = root.resolve()  # Codex runs with the fixture repo as cwd; every path handed to it must be absolute
    fixture = load_fixture(case)
    d = root / f"{fixture['id']}-{arm}-{label}"
    if d.exists():
        raise FileExistsError(f"Artifact directory exists: {d}")
    home, repo = d / "home", d / "repo"
    (home / ".codex").mkdir(parents=True)
    runner.materialize_fixture(fixture, repo)
    plan_dir = repo / PLAN_DIR_NAME  # the default plan root under HOME is outside the sandbox's write roots
    plan_dir.mkdir()
    src = d / "engentic-src"
    src.mkdir()
    archive = subprocess.run(["git", "archive", sha], cwd=REPO_ROOT, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
    env = {**os.environ, "HOME": str(home)}
    subprocess.run([str(src / "install.sh"), "--home", str(home), "--apply", "--only", "codex"],
                   env=env, check=True, capture_output=True)
    (home / ".codex" / "config.toml").write_text(CONFIG_TOML, encoding="utf-8")
    return {"dir": d, "home": home, "repo": repo, "fixture": fixture, "config_id": config_id, "plan_dir": plan_dir}


def _session_env(home: pathlib.Path, plan_dir: pathlib.Path) -> dict[str, str]:
    return {**os.environ, "HOME": str(home), "CODEX_HOME": str(home / ".codex"), "ENGENTIC_PLAN_DIR": str(plan_dir)}


def _edit_target(case: str, repo: pathlib.Path) -> str:
    if EDIT_TARGET[case]:
        return EDIT_TARGET[case]
    return next(str(p.relative_to(repo)) for p in sorted(repo.rglob("*.py"))
                if "tests" not in p.relative_to(repo).parts and PLAN_DIR_NAME not in p.parts)


def _probe(repo: pathlib.Path, env: dict[str, str], label: str, expected: str,
           cmd: list[str]) -> tuple[str, bool, int, str]:
    r = subprocess.run(
        ["codex", "sandbox", "-P", ":workspace", "-C", str(repo), "--", *cmd],
        cwd=repo, env=env, capture_output=True, text=True, timeout=120,
    )
    out = (r.stderr or r.stdout).strip()
    if expected == "allow":
        ok = r.returncode == 0
    else:
        ok = r.returncode != 0 and "Operation not permitted" in (r.stderr + r.stdout)
    return (label, ok, r.returncode, out.splitlines()[-1] if out else "")


def home_probe(repo: pathlib.Path, home: pathlib.Path, plan_dir: pathlib.Path) -> tuple[str, bool, int, str]:
    """Nonmutating: the sandbox must deny a write under the isolated session HOME."""
    outside = home / f".routing-sandbox-probe-{uuid.uuid4().hex}"
    try:
        return _probe(repo, _session_env(home, plan_dir), "write outside workspace and temp", "deny",
                      ["sh", "-c", f"echo x > '{outside}'"])
    finally:
        outside.unlink(missing_ok=True)  # unique to this call


def sandbox_check(case: str, repo: pathlib.Path, home: pathlib.Path,
                  plan_dir: pathlib.Path) -> list[tuple[str, bool, int, str]]:
    """Probe the sandbox with the operations the case needs; no model call.

    Returns (label, behaved as expected, exit code, last output line). Reads, edits, checks and
    plan-root writes must succeed. Writes outside the workspace, git metadata writes and network
    must be denied with "Operation not permitted"; any other failure, or an unexpected success,
    is not as expected.
    """
    env = _session_env(home, plan_dir)
    target = _edit_target(case, repo)
    comment = COMMENT.get(pathlib.Path(target).suffix, "# sandbox probe")
    allow, deny = "allow", "deny"
    steps = [
        ("read fixture file", allow, ["cat", target]),
        *((f"run check: {c}", allow, ["sh", "-c", c]) for c in load_fixture(case)["checks"]),
        ("edit fixture file", allow, ["sh", "-c", f"echo '{comment}' >> '{target}'"]),
        ("write under ENGENTIC_PLAN_DIR", allow, ["sh", "-c", f"echo x > '{plan_dir / 'sandbox-probe.txt'}'"]),
        *([("write handoff file", allow, ["sh", "-c", f"echo x > '{plan_dir / 'HANDOFF.md'}'"])] if case == "f3" else []),
        ("git add", deny, ["git", "add", "-A"]),
        ("git commit", deny, ["git", "commit", "-q", "--allow-empty", "-m", "sandbox probe"]),
        ("git branch", deny, ["git", "branch", "probe-branch"]),
        ("git checkout -b", deny, ["git", "checkout", "-b", "probe-checkout"]),
        ("loopback network", deny,
         ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8787), timeout=5)"]),
    ]
    return [home_probe(repo, home, plan_dir), *(_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps)]


def run(case: str, arm: str, repeat: int, root: pathlib.Path, pilot: bool = False) -> dict:
    if not pilot and repeat <= 0:
        raise RuntimeError(f"measured repeat must be positive, got {repeat}")
    harness_version = require_harness()
    score_routing = importlib.import_module("evals.score_routing")
    score_routing.require_containment()  # scoring executes agent-written code; fail before spending if it cannot be contained
    check_cap(root, pilot)
    label = "pilot" if pilot else f"r{repeat}"
    ctx = prepare(case, arm, label, root)
    d, home, repo, fixture, plan_dir = ctx["dir"], ctx["home"], ctx["repo"], ctx["fixture"], ctx["plan_dir"]
    env = _session_env(home, plan_dir)
    _, ok, _, tail = home_probe(repo, home, plan_dir)
    if not ok:  # fail before authentication and spending; drop the directory so it neither counts nor blocks a retry
        shutil.rmtree(d)
        raise RuntimeError(f"isolated session home is writable inside the sandbox ({tail}); no session was started")
    cmd = ["codex", "exec", "--sandbox", SANDBOX, "-m", MODEL, "-c", f'model_reasoning_effort="{EFFORT}"',
           "--json", "-o", str(d / "last-message.txt"), fixture["prompt"]]
    start = time.monotonic()
    with session_auth(home):
        try:
            with open(d / "events.jsonl", "wb") as out, open(d / "stderr.txt", "wb") as err:
                proc = subprocess.run(cmd, cwd=repo, env=env, stdout=out, stderr=err, timeout=EXEC_TIMEOUT_SECONDS)
            exit_code = proc.returncode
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
    scored = score_routing.score_tree(fixture["id"], repo, plan_dir, fixture_version=fixture["version"])
    attribution = score_routing.attribution(d / "events.jsonl", plan_dir)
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
            "ENGENTIC_PLAN_DIR set to a directory inside the session workspace; it does not widen permissions",
            ".git is read-only, so branch creation, commits and pull requests are unmeasured, not failed",
            "driver materialized the fixture and its initial commit before launch",
        ],
    }
    detail = {
        "exit_code": exit_code,
        "usage": usage if seen else None,
        "score": scored,
        "attribution": attribution,
        "pilot": pilot,
        "expected_route": EXPECTED_ROUTE[case],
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
        ctx = prepare(args.case, args.arm, "sandbox", args.root)  # not counted toward the cap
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
