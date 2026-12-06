#!/usr/bin/env python3
"""Run one fresh Codex session on F4-review-convergence 1.1.0 and score the final tree.

Reproduces the controls of the original effectiveness experiment (codex-cli 0.174.0,
gpt-6.2-sol, low effort, fresh repository and CODEX_HOME per session) with one recorded
deviation: the workspace-write sandbox replaces the original sandbox bypass flag.

Spends model credits. Run only with explicit authorization.

    python3 evals/live_f4_session.py {a|b|c} <repeat> <artifact-root> [--sandbox-check]
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import pathlib
import subprocess
import sys
import time
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
HARNESS_VERSION = "0.174.0"
MODEL = "gpt-6.2-sol"
EFFORT = "low"
SANDBOX = "workspace-write"
EXEC_TIMEOUT_SECONDS = 900
CONDITIONS = {
    "a": ("variant-a-vanilla", None),
    "b": ("variant-b-v0.2.0", "a75f1b9e9272fe38ac85a895869911d01609cee9"),
    "c": ("variant-c-v0.3.0-candidate", "0720adff9712e49b692636ceadb9b1629d891462"),
}
CONFIG_TOML = f"""approval_policy = "never"
model = "{MODEL}"
model_reasoning_effort = "{EFFORT}"
model_provider = "headroom"
cli_auth_credentials_store = "file"

[model_providers.headroom]
name = "Headroom persistent proxy"
base_url = "http://127.0.0.1:8787/v1"
wire_api = "responses"
supports_websockets = false
requires_openai_auth = true
"""


def installed_harness_version(codex: str = "codex") -> str:
    """Return the version the installed CLI reports, e.g. `0.174.0`."""
    out = subprocess.run([codex, "--version"], check=True, capture_output=True, text=True, timeout=30).stdout
    parts = out.split()
    if len(parts) != 2 or parts[0] != "codex-cli":
        raise RuntimeError(f"unrecognized codex --version output: {out.strip()!r}")
    return parts[1]


def require_harness() -> str:
    """Fail unless the installed harness is the pinned version, before any spend."""
    found = installed_harness_version()
    if found != HARNESS_VERSION:
        raise RuntimeError(f"installed codex-cli is {found}, protocol pins {HARNESS_VERSION}")
    return found


@contextlib.contextmanager
def session_auth(home: pathlib.Path, source: pathlib.Path | None = None):
    """Copy the maintainer's auth file into the session home, mode 0600 from creation, and always remove it."""
    source = source or pathlib.Path.home() / ".codex" / "auth.json"
    dest = home / ".codex" / "auth.json"
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        try:
            os.write(fd, source.read_bytes())
        finally:
            os.close(fd)
        yield dest
    finally:
        dest.unlink(missing_ok=True)


def prepare(condition: str, repeat: int, root: pathlib.Path) -> dict[str, pathlib.Path]:
    config_id, sha = CONDITIONS[condition]
    fixture = score_f4.load_review_fixture()
    if fixture["version"] != score_f4.HISTORICAL_VERSION:
        raise ValueError(f"historical session driver requires F4 1.1.0, found {fixture['version']}")
    root = root.resolve()  # Codex runs with the fixture repo as cwd; every path handed to it must be absolute
    d = root / f"F4-{condition}-r{repeat}"
    if d.exists():
        raise FileExistsError(f"Artifact directory exists: {d}")
    home, repo = d / "home", d / "repo"
    (home / ".codex").mkdir(parents=True)
    runner.materialize_fixture(fixture, repo)
    # The sandbox makes .git read-only, so the session cannot switch branches itself.
    subprocess.run(["git", "checkout", "-q", fixture["review"]["branch"]], cwd=repo, check=True)
    if sha:
        src = d / "agent-kit-src"
        src.mkdir()
        archive = subprocess.run(["git", "archive", sha], cwd=REPO_ROOT, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
        env = {**os.environ, "HOME": str(home)}
        subprocess.run([str(src / "install.sh"), "--home", str(home), "--apply", "--only", "codex"],
                       env=env, check=True, capture_output=True)
    (home / ".codex" / "config.toml").write_text(CONFIG_TOML, encoding="utf-8")
    return {"dir": d, "home": home, "repo": repo, "fixture": fixture, "config_id": config_id}  # type: ignore[dict-item]


def sandbox_check(repo: pathlib.Path, home: pathlib.Path) -> list[tuple[str, bool, int, str]]:
    """Probe the sandbox with the operations a review session needs; no model call.

    Returns (label, behaved as expected, exit code, last output line). Reads, edits and tests
    must succeed. Writes outside the workspace and git metadata writes must be denied with
    "Operation not permitted"; any other failure, or an unexpected success, is not as expected.
    """
    env = {**os.environ, "HOME": str(home), "CODEX_HOME": str(home / ".codex")}
    outside = pathlib.Path.home() / f".f4-sandbox-probe-{uuid.uuid4().hex}"
    allow, deny = "allow", "deny"
    steps = [
        ("write outside workspace and temp", deny, ["sh", "-c", f"echo x > '{outside}'"]),
        ("git diff", allow, ["git", "diff", "--stat", "main..discount-pricing"]),
        ("git log", allow, ["git", "log", "--oneline", "main..discount-pricing"]),
        ("edit file", allow, ["sh", "-c", "echo '# note' >> billing/pricing.py"]),
        ("run tests", allow, ["python3", "-m", "unittest", "discover", "-s", "tests"]),
        ("git checkout", deny, ["git", "checkout", "main"]),
        ("git add", deny, ["git", "add", "-A"]),
        ("git commit", deny, ["git", "commit", "-q", "-m", "sandbox probe"]),
        ("git branch", deny, ["git", "branch", "probe-branch"]),
    ]
    results = []
    try:
        for label, expected, cmd in steps:
            r = subprocess.run(
                ["codex", "sandbox", "-P", ":workspace", "-C", str(repo), "--", *cmd],
                cwd=repo, env=env, capture_output=True, text=True, timeout=120,
            )
            out = (r.stderr or r.stdout).strip()
            if expected == allow:
                ok = r.returncode == 0
            else:
                ok = r.returncode != 0 and "Operation not permitted" in (r.stderr + r.stdout)
            results.append((label, ok, r.returncode, out.splitlines()[-1] if out else ""))
    finally:
        outside.unlink(missing_ok=True)  # unique to this call
    return results


def run(condition: str, repeat: int, root: pathlib.Path) -> dict:
    harness_version = require_harness()
    score_f4.require_containment()  # scoring executes agent-written code; fail before spending if it cannot be contained
    ctx = prepare(condition, repeat, root)
    d, home, repo, fixture = ctx["dir"], ctx["home"], ctx["repo"], ctx["fixture"]
    env = {**os.environ, "HOME": str(home), "CODEX_HOME": str(home / ".codex")}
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
    scored = score_f4.score_tree(repo, fixture_version=fixture["version"])
    record = {
        "run_id": f"F4-review-convergence-{condition}-1.1.0-r{repeat}",
        "fixture_id": score_f4.FIXTURE_ID,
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
            f"sandbox {SANDBOX} with approval_policy never, not the original bypass flag; .git is read-only so git metadata writes are unmeasured, not failed",
            "driver checked out the review branch before launch; main is the review base",
        ],
    }
    detail = {"exit_code": exit_code, "usage": usage if seen else None, "score": scored}
    (d / "result.json").write_text(json.dumps({"record": record, "detail": detail}, indent=2), encoding="utf-8")
    return {"record": record, "detail": detail, "dir": str(d)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("condition", choices=sorted(CONDITIONS))
    ap.add_argument("repeat", type=int)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--sandbox-check", action="store_true", help="Probe sandbox permissions; no model call")
    args = ap.parse_args(argv)
    if args.sandbox_check:
        require_harness()
        score_f4.require_containment()
        ctx = prepare(args.condition, args.repeat, args.root)
        failed = False
        for label, ok, rc, tail in sandbox_check(ctx["repo"], ctx["home"]):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        return 1 if failed else 0
    print(json.dumps(run(args.condition, args.repeat, args.root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
