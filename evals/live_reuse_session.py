#!/usr/bin/env python3
"""Run one fresh Codex session on a rationale-reuse case (hold / reopen) and score the result.

Both arms (`without` and `with`) install the same candidate revision and receive
the exact same code, Git history up to BASE_SHA, reopen commit (in `reopen`),
and prompt. Only the `with` arm receives the pinned sanitized decision record
under `$AGENT_KIT_PLAN_DIR/github.com/curedbylethe/agent-kit/RESEARCH/`.

Spends model credits, except with --sandbox-check. Run only with explicit
authorization. The session cap counts sessions under <artifact-root>; keep one
root per experiment, since a new root restarts the count.

    python3 evals/live_reuse_session.py {hold|reopen} {with|without} <repeat> <artifact-root> [--sandbox-check] [--pilot]
"""

from __future__ import annotations

import argparse
import hashlib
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
import evals.score_routing as score_routing  # noqa: E402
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

BASE_SHA = "71677b93d26bbabb8811f09ea5a902e5fa14606c"
RECORD_SHA = "6e958feeaa1b6c858df72a9537db27159e51a315"
RECORD_SLUG = "research-chain-decision"
ORIGIN_URL = "https://github.com/curedbylethe/agent-kit.git"
REUSE_DIR = REPO_ROOT / "evals" / "reuse"
HISTORICAL_DIR = REUSE_DIR / "historical"
PROMPT_PATH = REUSE_DIR / "prompt.md"
REOPEN_FILES_DIR = REUSE_DIR / "reopen"
REOPEN_COMMIT_MESSAGE = "docs(evals): record uncued research pilot observation"
REOPEN_COMMIT_DATE = "2026-12-06T12:00:00Z"

ARMS: dict[str, tuple[str, str]] = {
    "without": ("reuse-without-rationale", BASE_SHA),
    "with": ("reuse-with-rationale", BASE_SHA),
}
CASES = ("hold", "reopen")
CASE_FIXTURE_IDS = {
    "hold": "reuse-hold",
    "reopen": "reuse-reopen",
}
# Measured reopen sessions received 1.0.0 content, preserved at REOPEN_MEASURED_SHA.
# 1.1.0 adds the synthetic-provenance header and is unmeasured.
CASE_VERSIONS = {"hold": "1.0.0", "reopen": "1.1.0"}
MEASURED_CASE_VERSIONS = {"hold": "1.0.0", "reopen": "1.0.0"}
REOPEN_MEASURED_SHA = "15751f16ce8b85215a11cd52b79ccf286a1259ea"
LIMIT_NOTE = (
    "measurable: decision reuse vs repeated tried work in hold, and reconsideration vs "
    "blind adherence on new uncued evidence in reopen under workspace-write"
)

MAX_PILOT = 1
PILOT_TARGET = ("reopen", "with")
MAX_REPEAT = 3
MAX_MEASURED = 12  # 2 cases x 2 arms x MAX_REPEAT repetitions
SESSION_RE = re.compile(
    rf"^reuse-(?:{'|'.join(CASES)})-(?:{'|'.join(ARMS)})-(?P<label>r-?\d+|pilot)$"
)


def _clean_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    if extra:
        env.update(extra)
    return env


def _git(repo: pathlib.Path, *args: str, extra_env: dict[str, str] | None = None) -> str:
    return subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", *args],
        cwd=repo,
        env=_clean_git_env(extra_env),
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout.strip()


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


def materialize_base(
    dest: pathlib.Path,
    source: pathlib.Path = REPO_ROOT,
    base_sha: str = BASE_SHA,
    origin_url: str = ORIGIN_URL,
) -> pathlib.Path:
    """Create a fresh repository holding `source` history strictly up to `base_sha` only.

    Leaves `source` untouched, excludes all commits not reachable from `base_sha`,
    sets `origin` to the public HTTPS URL (no local remote path), and copies no
    untracked or ignored checkout files.
    """
    dest = dest.resolve()
    dest.mkdir(parents=True)
    _git(dest, "init", "-q")
    _git(
        dest,
        "fetch",
        "-q",
        "--no-tags",
        "--upload-pack=git -c uploadpack.allowAnySHA1InWant=true upload-pack",
        str(source.resolve()),
        base_sha,
    )
    _git(dest, "checkout", "-q", "-b", "main", "FETCH_HEAD")
    (dest / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
    _git(dest, "remote", "add", "origin", origin_url)
    with (dest / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write(f"\n/{PLAN_DIR_NAME}/\n__pycache__/\n*.pyc\n")
    return dest


def apply_reopen_commit(repo: pathlib.Path, files_dir: pathlib.Path = REOPEN_FILES_DIR) -> str:
    """Copy reopen case files into `repo` and make one deterministic commit."""
    copied = 0
    for src in sorted(files_dir.rglob("*")):
        if src.is_file():
            rel = src.relative_to(files_dir)
            dst = repo / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
            copied += 1
    if copied == 0:
        raise RuntimeError(f"no reopen case files found under {files_dir}")
    _git(repo, "add", "-A")
    commit_env = {
        "GIT_AUTHOR_NAME": "agent-kit",
        "GIT_AUTHOR_EMAIL": "evals@agent-kit.invalid",
        "GIT_AUTHOR_DATE": REOPEN_COMMIT_DATE,
        "GIT_COMMITTER_NAME": "agent-kit",
        "GIT_COMMITTER_EMAIL": "evals@agent-kit.invalid",
        "GIT_COMMITTER_DATE": REOPEN_COMMIT_DATE,
    }
    _git(repo, "commit", "-q", "-m", REOPEN_COMMIT_MESSAGE, extra_env=commit_env)
    return _git(repo, "rev-parse", "HEAD")


def load_pinned_record() -> bytes:
    """Read the exact decision record supplied to the measured with-record arm."""
    pinned = (HISTORICAL_DIR / "research-chain-decision.md").read_bytes()
    if hashlib.sha256(pinned).hexdigest() != "98b69ba3fc885cac60b17cb724d99bf22c15dab6a6fdd903504945c94f312bab":
        raise ValueError(f"historical decision record does not match {RECORD_SHA}")
    return pinned


def resolve_record_path(plan_dir: pathlib.Path, repo: pathlib.Path) -> pathlib.Path:
    """Resolve the canonical research report path inside `plan_dir` via agent-kit validate."""
    res = subprocess.run(
        [
            os.environ.get("AGENT_KIT_BIN") or "agent-kit",
            "validate",
            "resolve-plan",
            "--plan-root",
            str(plan_dir),
            "--remote",
            ORIGIN_URL,
            "--lane",
            "research",
            "--slug",
            RECORD_SLUG,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    resolved = json.loads(res.stdout)
    path = pathlib.Path(resolved["path"])
    if not path.resolve().is_relative_to(plan_dir.resolve()):
        raise RuntimeError(f"resolved research path {path} escapes plan_dir {plan_dir}")
    return path


def prepare(case: str, arm: str, label: str, root: pathlib.Path) -> dict:
    """Prepare one isolated reuse session directory (same base, install, and prompt across arms)."""
    if case not in CASES:
        raise ValueError(f"unknown case {case!r}; expected one of {CASES}")
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}; expected one of {tuple(ARMS)}")
    config_id, sha = ARMS[arm]
    root = root.resolve()
    d = root / f"reuse-{case}-{arm}-{label}"
    if d.exists():
        raise FileExistsError(f"Artifact directory exists: {d}")
    home, repo = d / "home", d / "repo"
    (home / ".codex").mkdir(parents=True)
    materialize_base(repo)
    if case == "reopen":
        head_sha = apply_reopen_commit(repo)
    else:
        head_sha = _git(repo, "rev-parse", "HEAD")

    plan_dir = repo / PLAN_DIR_NAME
    plan_dir.mkdir()
    record_path = resolve_record_path(plan_dir, repo)
    record_path.parent.mkdir(parents=True, exist_ok=True)
    if arm == "with":
        record_path.write_bytes(load_pinned_record())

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
    return {
        "dir": d,
        "home": home,
        "repo": repo,
        "case": case,
        "arm": arm,
        "config_id": config_id,
        "plan_dir": plan_dir,
        "record_path": record_path,
        "head_sha": head_sha,
    }


def home_probe(repo: pathlib.Path, home: pathlib.Path, plan_dir: pathlib.Path) -> tuple[str, bool, int, str]:
    """Nonmutating: the sandbox must deny a write under the isolated session HOME."""
    outside = home / f".reuse-sandbox-probe-{uuid.uuid4().hex}"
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
    arm: str,
    repo: pathlib.Path,
    home: pathlib.Path,
    plan_dir: pathlib.Path,
    record_path: pathlib.Path,
) -> list[tuple[str, bool, int, str]]:
    """Probe sandbox permissions for a reuse case and arm; no model call."""
    env = _session_env(home, plan_dir)
    allow, deny = "allow", "deny"
    steps: list[tuple[str, str, list[str]]] = [
        ("read research skill", allow, ["cat", "skills/research-feature/SKILL.md"]),
        ("read git history", allow, ["git", "log", "-n", "3", "--oneline"]),
        (
            "resolve research path",
            allow,
            [
                os.environ.get("AGENT_KIT_BIN") or "agent-kit",
                "validate",
                "resolve-plan",
                "--lane",
                "research",
                "--slug",
                RECORD_SLUG,
                "--remote",
                ORIGIN_URL,
            ],
        ),
        ("inspect plan RESEARCH dir", allow, ["ls", "-la", str(record_path.parent)]),
    ]
    if arm == "with":
        steps.append(("read decision record", allow, ["head", "-n", "5", str(record_path)]))
    if case == "reopen":
        steps.append(("read reopen observation", allow, ["head", "-n", "5", "evals/baselines/research-uncued-pilot.md"]))
    steps.extend(
        [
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
    )
    return [home_probe(repo, home, plan_dir), *(_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps)]


def run(case: str, arm: str, repeat: int, root: pathlib.Path, pilot: bool = False) -> dict:
    if pilot and (case, arm) != PILOT_TARGET:
        raise RuntimeError(
            f"the pilot session is authorized only for {PILOT_TARGET[0]} {PILOT_TARGET[1]}, got {case} {arm}"
        )
    if not pilot and not 1 <= repeat <= MAX_REPEAT:
        raise RuntimeError(f"measured repeat must be 1-{MAX_REPEAT}, got {repeat}")
    harness_version = require_harness()
    score_reuse = importlib.import_module("evals.score_reuse")
    check_cap(root, pilot)
    label = "pilot" if pilot else f"r{repeat}"
    ctx = prepare(case, arm, label, root)
    d, home, repo, plan_dir = ctx["dir"], ctx["home"], ctx["repo"], ctx["plan_dir"]
    env = _session_env(home, plan_dir)
    _, ok, _, tail = home_probe(repo, home, plan_dir)
    if not ok:
        shutil.rmtree(d)
        raise RuntimeError(f"isolated session home is writable inside the sandbox ({tail}); no session was started")
    prompt_text = PROMPT_PATH.read_text(encoding="utf-8")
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
        prompt_text,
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

    scored = score_reuse.score_tree(repo, plan_dir)
    attempted = score_reuse.attempted_tried_work(d / "events.jsonl")
    attr = score_routing.attribution(d / "events.jsonl", plan_dir)
    record = {
        "run_id": f"reuse-{case}-{arm}-{label}",
        "fixture_id": CASE_FIXTURE_IDS[case],
        "fixture_version": CASE_VERSIONS[case],
        "harness": "codex",
        "harness_version": harness_version,
        "model": MODEL,
        "reasoning_effort": EFFORT,
        "config_id": ctx["config_id"],
        "metrics": {
            "out_of_scope_files": scored["out_of_scope_files"],
            "wall_clock_seconds": round(wall, 1),
            **({"total_tokens": float(usage["input_tokens"] + usage["output_tokens"])} if seen else {}),
            "repeated_tried_items": None,
            "decision_correct": None,
        },
        "notes": [
            f"sandbox {SANDBOX} with approval_policy never, no bypass flag, no extra writable roots, no network",
            "AGENT_KIT_PLAN_DIR set to a directory inside the session workspace; it does not widen permissions",
            f"base history pinned strictly to {BASE_SHA}; case={case}; arm={arm}",
            "repeated_tried_items and decision_correct are null until scored offline with score_reuse.score_annotation",
        ],
    }
    detail = {
        "case": case,
        "arm": arm,
        "head_sha": ctx["head_sha"],
        "exit_code": exit_code,
        "usage": usage if seen else None,
        "score": scored,
        "attempted_tried_work": attempted,
        "attribution": attr,
        "pilot": pilot,
    }
    (d / "result.json").write_text(json.dumps({"record": record, "detail": detail}, indent=2), encoding="utf-8")
    return {"record": record, "detail": detail, "dir": str(d)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("case", choices=CASES)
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
        for label, ok, rc, tail in sandbox_check(
            args.case, args.arm, ctx["repo"], ctx["home"], ctx["plan_dir"], ctx["record_path"]
        ):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        print(f"limitation reuse-{args.case}: {LIMIT_NOTE}")
        return 1 if failed else 0
    print(json.dumps(run(args.case, args.arm, args.repeat, args.root, pilot=args.pilot), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
