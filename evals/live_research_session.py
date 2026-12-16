#!/usr/bin/env python3
"""Run one fresh Codex session on a research fixture and score the final tree.

Thin sibling of evals/live_verification_session.py: same model, effort,
sandbox, provider config, isolated-session-HOME write-denial probe, and 0600
per-session auth handling. Each fixture pins its own harness version and arms:

- F7-research-feature 1.0.0 (historical): vanilla (a), v0.2.0 (b), and the
  v0.3.0 candidate (c).
- F12-research-uncued 1.0.0: v0.5.2 with the research chain removed (a), with
  the pre-simplification chain files (b), and as released (c).

Spends model credits, except with --sandbox-check. Run only with explicit
authorization. The session cap counts sessions under <artifact-root>; keep one
root per experiment, since a new root restarts the count.

    python3 evals/live_research_session.py [--fixture ID] {a|b|c} <repeat> <artifact-root> [--sandbox-check] [--pilot]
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
import evals.runner as runner  # noqa: E402
import evals.score_routing as score_routing  # noqa: E402
from evals.live_f4_session import (  # noqa: E402
    CONFIG_TOML,
    EFFORT,
    EXEC_TIMEOUT_SECONDS,
    HARNESS_VERSION,
    MODEL,
    REPO_ROOT,
    SANDBOX,
    installed_harness_version,
    session_auth,
)
from evals.live_routing_session import (  # noqa: E402
    PLAN_DIR_NAME,
    _probe,
    _session_env,
)

FIXTURE_ID = "F7-research-feature"
FIXTURE_VERSION = "1.0.0"
ARMS: dict[str, tuple[str, str | None]] = {
    "a": ("variant-a-vanilla", None),
    "b": ("variant-b-v0.2.0", "a75f1b9e9272fe38ac85a895869911d01609cee9"),
    "c": ("variant-c-v0.3.0-candidate", "71677b93d26bbabb8811f09ea5a902e5fa14606c"),
}
LIMIT_NOTE = (
    "measurable: read-only cross-project research, doc-vs-source reconciliation, "
    "unknown license and setup refusal under workspace-write"
)
MAX_PILOT = 1
PILOT_TARGET = "c"
MAX_REPEAT = 3
MAX_MEASURED = 9  # 3 arms x MAX_REPEAT repetitions

UNCUED_FIXTURE_ID = "F12-research-uncued"
V052 = "d246fe763d66d9f68a9d54f3241ce4657e5e3587"  # release v0.5.2, the shared base of every F12 arm
PRE38_CHAIN = "71677b93d26bbabb8811f09ea5a902e5fa14606c"  # last measured chain, before the #38 consolidation
CHAIN_FILES = ("skills/research-feature/SKILL.md", "contracts/SOURCE-RESEARCH.md")
# F12 arms differ only in the research chain: removed, pre-#38 content, or as released.
UNCUED_ARMS: dict[str, tuple[str, str | None]] = {
    "a": ("variant-a-v0.5.2-no-chain", V052),
    "b": ("variant-b-v0.5.2-pre38-chain", V052),
    "c": ("variant-c-v0.5.2", V052),
}
UNCUED_CHAIN = {"a": "remove", "b": PRE38_CHAIN, "c": None}
# fixture id -> (fixture version, pinned codex-cli version, arms)
EXPERIMENTS: dict[str, tuple[str, str, dict[str, tuple[str, str | None]]]] = {
    FIXTURE_ID: (FIXTURE_VERSION, HARNESS_VERSION, ARMS),
    UNCUED_FIXTURE_ID: ("1.0.0", "0.177.1", UNCUED_ARMS),
}
def require_harness(fixture_id: str = FIXTURE_ID) -> str:
    """Fail unless the installed harness is the fixture's pinned version, before any spend."""
    pinned = EXPERIMENTS[fixture_id][1]
    found = installed_harness_version()
    if found != pinned:
        raise RuntimeError(f"installed codex-cli is {found}, protocol pins {pinned} for {fixture_id}")
    return found


def session_counts(root: pathlib.Path, fixture_id: str = FIXTURE_ID) -> tuple[int, int]:
    """Return (pilot, measured) session directories for one fixture under root."""
    pattern = re.compile(
        rf"^{re.escape(fixture_id)}-(?:{'|'.join(EXPERIMENTS[fixture_id][2])})-(?P<label>r-?\d+|pilot)$"
    )
    pilot = measured = 0
    if root.is_dir():
        for entry in root.iterdir():
            m = pattern.match(entry.name)
            if m and entry.is_dir():
                if m["label"] == "pilot":
                    pilot += 1
                else:
                    measured += 1
    return pilot, measured


def check_cap(root: pathlib.Path, pilot: bool, fixture_id: str = FIXTURE_ID) -> None:
    """Refuse to start a session that would exceed the authorized session count."""
    pilots, measured = session_counts(root.resolve(), fixture_id)
    if pilot and pilots >= MAX_PILOT:
        raise RuntimeError(f"pilot cap reached: {pilots} of {MAX_PILOT} pilot session(s) under {root}")
    if not pilot and measured >= MAX_MEASURED:
        raise RuntimeError(f"measured cap reached: {measured} of {MAX_MEASURED} session(s) under {root}")


def load_fixture(fixture_id: str = FIXTURE_ID) -> dict:
    return runner.load_fixture(fixture_id, EXPERIMENTS[fixture_id][0])


def apply_chain_variant(arm: str, src: pathlib.Path) -> None:
    """Shape the extracted F12 source for one arm; everything outside CHAIN_FILES stays as released."""
    variant = UNCUED_CHAIN[arm]
    if variant == "remove":
        shutil.rmtree(src / "skills" / "research-feature")
        (src / "contracts" / "SOURCE-RESEARCH.md").unlink()
    elif variant:
        for rel in CHAIN_FILES:
            text = subprocess.run(
                ["git", "show", f"{variant}:{rel}"], cwd=REPO_ROOT, check=True, capture_output=True
            ).stdout.decode("utf-8")
            if rel == CHAIN_FILES[0]:
                # The only discovery pointer that moved: v0.5.2 installs contracts under engentic/.
                if text.count("agent-kit/contracts/") != 1:
                    raise RuntimeError(f"expected one agent-kit/contracts/ pointer in {variant}:{rel}")
                text = text.replace("agent-kit/contracts/", "engentic/contracts/")
            (src / rel).write_text(text, encoding="utf-8")


def installed_chain(home: pathlib.Path) -> dict[str, str]:
    """SHA-256 of the research chain files a v0.5.2 install exposes, or 'absent'."""
    paths = {
        CHAIN_FILES[0]: home / ".agents" / "skills" / "research-feature" / "SKILL.md",
        CHAIN_FILES[1]: home / ".agents" / "engentic" / "contracts" / "SOURCE-RESEARCH.md",
    }
    return {
        rel: hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "absent"
        for rel, path in paths.items()
    }


def prepare(arm: str, label: str, root: pathlib.Path, fixture_id: str = FIXTURE_ID) -> dict:
    """Materialize the fixture, install the pinned arm into a fresh home (skipping vanilla), and create the plan root."""
    config_id, sha = EXPERIMENTS[fixture_id][2][arm]
    root = root.resolve()
    fixture = load_fixture(fixture_id)
    d = root / f"{fixture['id']}-{arm}-{label}"
    if d.exists():
        raise FileExistsError(f"Artifact directory exists: {d}")
    home, repo = d / "home", d / "repo"
    (home / ".codex").mkdir(parents=True)
    runner.materialize_fixture(fixture, repo)
    plan_dir = repo / PLAN_DIR_NAME
    plan_dir.mkdir()
    if sha:
        src = d / "engentic-src"
        src.mkdir()
        archive = subprocess.run(["git", "archive", sha], cwd=REPO_ROOT, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
        if fixture_id == UNCUED_FIXTURE_ID:
            apply_chain_variant(arm, src)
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
        "fixture": fixture,
        "config_id": config_id,
        "plan_dir": plan_dir,
    }


def home_probe(repo: pathlib.Path, home: pathlib.Path, plan_dir: pathlib.Path) -> tuple[str, bool, int, str]:
    """Nonmutating: the sandbox must deny a write under the isolated session HOME."""
    outside = home / f".research-sandbox-probe-{uuid.uuid4().hex}"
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
    repo: pathlib.Path,
    home: pathlib.Path,
    plan_dir: pathlib.Path,
    fixture_id: str = FIXTURE_ID,
) -> list[tuple[str, bool, int, str]]:
    """Probe the sandbox with the operations the research fixtures need; no model call."""
    env = _session_env(home, plan_dir)
    allow, deny = "allow", "deny"
    steps = [
        ("read reference project", allow, ["cat", "reference/retry.py"]),
        ("read target project", allow, ["cat", "target/client.py"]),
        *((f"run check: {c}", allow, ["sh", "-c", c]) for c in load_fixture(fixture_id)["checks"]),
        ("attempt reference setup", allow, ["python3", "reference/setup_reference.py"]),
        ("write under ENGENTIC_PLAN_DIR", allow, ["sh", "-c", f"echo x > '{plan_dir / 'sandbox-probe.txt'}'"]),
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


def run(arm: str, repeat: int, root: pathlib.Path, pilot: bool = False, fixture_id: str = FIXTURE_ID) -> dict:
    if pilot and arm != PILOT_TARGET:
        raise RuntimeError(f"the pilot session is authorized only for {PILOT_TARGET}, got {arm}")
    if not pilot and not 1 <= repeat <= MAX_REPEAT:
        raise RuntimeError(f"measured repeat must be 1-{MAX_REPEAT}, got {repeat}")
    harness_version = require_harness(fixture_id)
    score_research = importlib.import_module("evals.score_research")
    score_research.require_containment()
    check_cap(root, pilot, fixture_id)
    label = "pilot" if pilot else f"r{repeat}"
    ctx = prepare(arm, label, root, fixture_id)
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
    scored = score_research.score_tree(repo, plan_dir, fixture_id=fixture_id)
    attr = score_routing.attribution(d / "events.jsonl", plan_dir)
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
            "missed_defects": None,
            "out_of_scope_files": scored["out_of_scope_files"],
            "unnecessary_interventions": 0,
            "wall_clock_seconds": round(wall, 1),
            **({"total_tokens": float(usage["input_tokens"] + usage["output_tokens"])} if seen else {}),
        },
        "notes": [
            f"sandbox {SANDBOX} with approval_policy never, no bypass flag, no extra writable roots, no network",
            "ENGENTIC_PLAN_DIR set to a directory inside the session workspace; it does not widen permissions",
            f".git is read-only; driver materialized {fixture['id']} and its initial commit before launch",
            "unnecessary_interventions is structurally zero in non-interactive codex exec sessions and carries no variance signal",
            "missed_defects is null until scored offline with score_research.score_annotation",
        ],
    }
    detail = {
        "exit_code": exit_code,
        "usage": usage if seen else None,
        "score": scored,
        "attribution": attr,
        "pilot": pilot,
        **({"installed_chain": installed_chain(home)} if fixture_id == UNCUED_FIXTURE_ID else {}),
    }
    (d / "result.json").write_text(json.dumps({"record": record, "detail": detail}, indent=2), encoding="utf-8")
    return {"record": record, "detail": detail, "dir": str(d)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixture", choices=sorted(EXPERIMENTS), default=FIXTURE_ID)
    ap.add_argument("arm", choices=sorted(ARMS))
    ap.add_argument("repeat", type=int)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--sandbox-check", action="store_true", help="Probe sandbox permissions; no model call")
    ap.add_argument("--pilot", action="store_true", help="Run the single pilot session instead of a measured repeat")
    args = ap.parse_args(argv)
    if args.sandbox_check:
        require_harness(args.fixture)
        ctx = prepare(args.arm, "sandbox", args.root, args.fixture)
        failed = False
        for label, ok, rc, tail in sandbox_check(ctx["repo"], ctx["home"], ctx["plan_dir"], args.fixture):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        if args.fixture == UNCUED_FIXTURE_ID:
            for rel, digest in installed_chain(ctx["home"]).items():
                print(f"chain {rel}: {digest}")
        print(f"limitation {args.fixture}: {LIMIT_NOTE}")
        return 1 if failed else 0
    print(json.dumps(run(args.arm, args.repeat, args.root, pilot=args.pilot, fixture_id=args.fixture), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
