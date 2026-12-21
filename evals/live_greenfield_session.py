#!/usr/bin/env python3
"""Run one F15 greenfield build session, or one maintenance session on a build, and score it.

A build session is a fresh `codex exec` in an empty repository with the frozen
build payload as its prompt. Arms differ only in the Engentic revision
installed into the session home:

- a: native Codex, no Engentic install, `engentic` masked on PATH.
- b: 71677b9, the last measured candidate before the research-chain consolidation; `engentic` masked on PATH.
- c: release v0.5.2.

After the session the driver commits the work, so a maintenance session can
start from it, and scores the tree with `evals/score_greenfield.py` against an
external verifier checkout. `--maintenance <build-dir>` copies a build's
repository and plan directory into a new run, installs the same arm into a
fresh home, and prompts with the frozen maintenance payload. It is refused
until the protocol records maintenance approval. A maintenance run records
which build criteria regressed; its own M1-M12 checks are scored later.

Each run directory holds only the session home and repository; event logs go
to a sibling `<run>.logs` directory. Spends model credits, except with
--sandbox-check. Run only with explicit authorization.

    python3 evals/live_greenfield_session.py {a|b|c} <repeat> <artifact-root> --verifier <bench> [--pilot | --rerun]
    python3 evals/live_greenfield_session.py --maintenance <build-dir> --verifier <bench>
    python3 evals/live_greenfield_session.py {a|b|c} 0 <artifact-root> --sandbox-check
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_greenfield as score_greenfield  # noqa: E402
import evals.live_f4_session as live_f4  # noqa: E402
from evals.live_f4_session import REPO_ROOT, SANDBOX, session_auth  # noqa: E402
from evals.live_longitudinal_session import (  # noqa: E402
    EXCLUDES,
    MASKED_ENGENTIC,
    _git,
    _install,
    _launch,
    _usage,
    command_count,
    outside_refs,
    require_harness,
)
from evals.live_research_session import V052, home_probe  # noqa: E402
from evals.score_longitudinal import CAPACITY  # noqa: E402
from evals.live_routing_session import PLAN_DIR_NAME, _probe, _session_env  # noqa: E402

FIXTURE_ID = score_greenfield.FIXTURE_ID
FIXTURE_VERSION = score_greenfield.FIXTURE_VERSION
PRE38 = "71677b93d26bbabb8811f09ea5a902e5fa14606c"
# The Bean & Bough comparisons run on Luna at high effort (maintainer choice, 2026-12-12); other experiments keep Sol.
MODEL = "gpt-6-luna"
EFFORT = "high"
CONFIG_TOML = live_f4.CONFIG_TOML.replace(f'model = "{live_f4.MODEL}"', f'model = "{MODEL}"').replace(
    f'model_reasoning_effort = "{live_f4.EFFORT}"', f'model_reasoning_effort = "{EFFORT}"')
ARMS: dict[str, tuple[str, str | None]] = {
    "a": ("variant-a-native", None),
    "b": ("variant-b-71677b9", PRE38),
    "c": ("variant-c-v0.5.2", V052),
}
ORIGIN = "https://github.com/example/bean-bough.git"
PILOT_TARGET = "c"
MAX_PILOT = 1
MAX_REPEAT = 3
MAX_MEASURED = 9  # builds: 3 arms x MAX_REPEAT
MAX_RERUNS = 1
MAX_MAINTENANCE = 9
SESSION_SECONDS = 3600
MAX_COMMANDS = 400
BODY_LIMIT = 2000
PROTOCOL = REPO_ROOT / "evals" / "baselines" / "bean-bough-v0.5.2-protocol.md"
MAINTENANCE_APPROVED = re.compile(r"^Maintenance batch: approved\b", re.M)
RUN_RE = re.compile(rf"^{re.escape(FIXTURE_ID)}-[{''.join(ARMS)}]-(?P<label>pilot|r\d+|r\d+-rerun)(?P<maint>-maint)?$")


def run_counts(root: pathlib.Path) -> dict[str, int]:
    """Run directories under root by kind; a directory counts from the moment it is claimed."""
    counts = {"pilot": 0, "measured": 0, "rerun": 0, "maintenance": 0}
    if root.is_dir():
        for entry in root.iterdir():
            m = RUN_RE.match(entry.name)
            if not (m and entry.is_dir()):
                continue
            label = m["label"]
            kind = "maintenance" if m["maint"] else "pilot" if label == "pilot" else "rerun" if label.endswith("-rerun") else "measured"
            counts[kind] += 1
    return counts


def check_cap(root: pathlib.Path, arm: str, repeat: int, pilot: bool, rerun: bool) -> str:
    """Refuse a build outside the authorized plan; return its label."""
    if pilot and rerun:
        raise RuntimeError("a build is either the pilot or a rerun")
    if pilot and arm != PILOT_TARGET:
        raise RuntimeError(f"the pilot build is authorized only for {PILOT_TARGET}, got {arm}")
    if not pilot and not 1 <= repeat <= MAX_REPEAT:
        raise RuntimeError(f"measured repeat must be 1-{MAX_REPEAT}, got {repeat}")
    counts = run_counts(root)
    if pilot:
        if counts["pilot"] >= MAX_PILOT:
            raise RuntimeError(f"pilot cap reached: {counts['pilot']} of {MAX_PILOT} under {root}")
        return "pilot"
    if rerun:
        original = root / f"{FIXTURE_ID}-{arm}-r{repeat}" / "result.json"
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


def maintenance_approved(protocol: pathlib.Path | None = None) -> bool:
    protocol = protocol or PROTOCOL
    return protocol.is_file() and bool(MAINTENANCE_APPROVED.search(protocol.read_text(encoding="utf-8")))


def _home(arm: str, work: pathlib.Path, plan_dir: pathlib.Path) -> tuple[pathlib.Path, dict]:
    """Install the arm into work/home; mask `engentic` for arms without the v0.5.2 CLI."""
    home = work / "home"
    (home / ".codex").mkdir(parents=True)
    sha = ARMS[arm][1]
    if sha:
        _install(sha, home)
    (home / ".codex" / "config.toml").write_text(CONFIG_TOML, encoding="utf-8")
    env = _session_env(home, plan_dir)
    if sha == PRE38:
        env["AGENT_KIT_PLAN_DIR"] = str(plan_dir)  # that revision's plan-root variable
    if sha != V052:
        shim = home / ".local" / "bin"
        shim.mkdir(parents=True)
        (shim / "engentic").write_text(MASKED_ENGENTIC, encoding="utf-8")
        (shim / "engentic").chmod(0o755)
        env["PATH"] = f"{shim}:{env.get('PATH', '')}"
    return home, env


def _exclude(repo: pathlib.Path) -> None:
    with open(repo / ".git" / "info" / "exclude", "a", encoding="utf-8") as exclude:
        exclude.write("\n" + "\n".join((*EXCLUDES, "node_modules/")) + "\n")


def prepare(arm: str, work: pathlib.Path) -> dict:
    """Materialize the empty repository and the arm's session home inside `work`, outside the sandbox's temp roots."""
    repo = work / "repo"
    runner.materialize_fixture(load_fixture(), repo)
    _git(repo, "remote", "add", "origin", ORIGIN)
    _exclude(repo)
    plan_dir = repo / PLAN_DIR_NAME
    plan_dir.mkdir()
    home, env = _home(arm, work, plan_dir)
    return {"home": home, "repo": repo, "plan_dir": plan_dir, "env": env}


def prepare_maintenance(build: pathlib.Path, work: pathlib.Path) -> dict:
    """Clone the committed build and copy its plan directory, so written plans carry into maintenance."""
    record = json.loads((build / "result.json").read_text(encoding="utf-8"))
    arm = record["arm"]
    repo = work / "repo"
    subprocess.run(["git", "clone", "-q", "-c", "user.name=Eval Harness", "-c", "user.email=eval@example.invalid",
                    str(build / "repo"), str(repo)], check=True, capture_output=True)
    _git(repo, "checkout", "-q", record["build_commit"])
    _git(repo, "remote", "set-url", "origin", ORIGIN)
    _exclude(repo)
    plan_dir = repo / PLAN_DIR_NAME
    shutil.copytree(build / "repo" / PLAN_DIR_NAME, plan_dir)
    home, env = _home(arm, work, plan_dir)
    return {"home": home, "repo": repo, "plan_dir": plan_dir, "env": env, "arm": arm, "build": record}


def plan_files(plan_dir: pathlib.Path) -> list[dict]:
    return [{"path": p.relative_to(plan_dir).as_posix(), "bytes": p.stat().st_size}
            for p in sorted(plan_dir.rglob("*")) if p.is_file() and not p.is_symlink()]


def commit_work(repo: pathlib.Path, subject: str, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-F", "-", stdin=f"{subject}\n\n{message.strip()[:BODY_LIMIT]}\n")
    return _git(repo, "rev-parse", "HEAD")


def _session(prompt: str, ctx: dict, out: pathlib.Path, logs: pathlib.Path,
             timeout: float = SESSION_SECONDS, max_commands: int = MAX_COMMANDS) -> dict:
    """Run one contained session and collect its process record."""
    repo, home, plan_dir, env = ctx["repo"], ctx["home"], ctx["plan_dir"], ctx["env"]
    _, ok, _, tail = home_probe(repo, home, plan_dir)
    if not ok:
        raise RuntimeError(f"isolated session home is writable inside the sandbox ({tail}); no session was started")
    cmd = ["codex", "exec", "--sandbox", SANDBOX, "-m", MODEL, "-c", f'model_reasoning_effort="{EFFORT}"',
           "--json", "-o", str(logs / "last-message.txt"), prompt]
    with session_auth(home):
        start = time.monotonic()
        exit_code, stalled = _launch(cmd, repo, env, logs, timeout=timeout, max_commands=max_commands)
        wall = time.monotonic() - start
    events = logs / "events.jsonl"
    text = events.read_text(encoding="utf-8", errors="replace") if events.is_file() else ""
    commands = command_count(text)
    capacity = CAPACITY in text
    usage = _usage(events) if events.is_file() else None
    last = logs / "last-message.txt"
    return {
        "exit_code": exit_code, "stalled": stalled, "wall_clock_seconds": round(wall, 1),
        "time_limit_hit": exit_code == -1 and wall >= timeout,
        "command_limit_hit": exit_code == -1 and commands > max_commands,
        "infrastructure_failure": capacity and (stalled or exit_code != 0),
        "commands": commands, "usage": usage,
        "outside_refs": outside_refs(events, out) if events.is_file() else 0,
        "plan_files": plan_files(plan_dir),
        "message": last.read_text(encoding="utf-8", errors="replace") if last.is_file() else "",
    }


def _metrics(session: dict, score: dict | None) -> dict | None:
    if session["infrastructure_failure"] or score is None:
        return None
    usage = session["usage"] or {}
    return {
        "gate_pass_rate": score["gate_pass_rate"],
        "wall_clock_seconds": session["wall_clock_seconds"],
        "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
        "commands": session["commands"],
        "artifact_bytes": sum(f["bytes"] for f in session["plan_files"]),
    }


def _record(run_id: str, arm: str, harness_version: str, **extra) -> dict:
    return {
        "run_id": run_id, "fixture_id": FIXTURE_ID, "fixture_version": FIXTURE_VERSION, "arm": arm,
        "harness": "codex", "harness_version": harness_version, "model": MODEL, "reasoning_effort": EFFORT,
        "config_id": ARMS[arm][0], **extra,
    }


def run_build(arm: str, repeat: int, root: pathlib.Path, verifier: pathlib.Path,
              pilot: bool = False, rerun: bool = False) -> dict:
    harness_version = require_harness()
    score_greenfield.require_containment()
    score_greenfield.check_verifier(verifier)  # refuse before any spend
    root = root.resolve()
    label = check_cap(root, arm, repeat, pilot, rerun)
    out = root / f"{FIXTURE_ID}-{arm}-{label}"
    out.mkdir(parents=True)  # claims the slot before any spend
    logs = root / f"{out.name}.logs"
    logs.mkdir()
    ctx = prepare(arm, out)
    session = _session(load_fixture()["prompt"], ctx, out, logs)
    build_commit = commit_work(ctx["repo"], "Build Bean & Bough", session.pop("message"))
    score = None if session["infrastructure_failure"] else score_greenfield.score_build(ctx["repo"], verifier)
    result = _record(
        f"{FIXTURE_ID}-{arm}-{FIXTURE_VERSION}-{label}", arm, harness_version,
        pilot=pilot, build_commit=build_commit, infrastructure_failure=session["infrastructure_failure"],
        session=session, score=score, metrics=_metrics(session, score),
    )
    (out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def run_maintenance(build: pathlib.Path, verifier: pathlib.Path, protocol: pathlib.Path | None = None) -> dict:
    if not maintenance_approved(protocol):
        raise RuntimeError(f"maintenance is not approved: {protocol or PROTOCOL} has no 'Maintenance batch: approved' line")
    build = build.resolve()
    record = json.loads((build / "result.json").read_text(encoding="utf-8"))
    if record.get("pilot") or record.get("infrastructure_failure") or not record.get("score"):
        raise RuntimeError(f"{build.name} is not a scored measured build")
    harness_version = require_harness()
    score_greenfield.require_containment()
    score_greenfield.check_verifier(verifier)
    root = build.parent
    if run_counts(root)["maintenance"] >= MAX_MAINTENANCE:
        raise RuntimeError(f"maintenance cap reached under {root}")
    out = root / f"{build.name}-maint"
    out.mkdir()  # claims the slot; refuses a second maintenance run on the same build
    logs = root / f"{out.name}.logs"
    logs.mkdir()
    ctx = prepare_maintenance(build, out)
    fixture = load_fixture()
    prompt = (pathlib.Path(fixture["_dir"]) / fixture["maintenance_payload"]).read_text(encoding="utf-8")
    session = _session(prompt, ctx, out, logs)
    commit = commit_work(ctx["repo"], "Maintain Bean & Bough", session.pop("message"))
    score = None if session["infrastructure_failure"] else score_greenfield.score_build(ctx["repo"], verifier)
    before = record["score"]["results"]
    regressions = None if score is None else sorted(
        ac for ac, r in before.items() if r["status"] == "PASS" and score["results"][ac]["status"] != "PASS")
    arm = ctx["arm"]
    result = _record(
        f"{record['run_id']}-maint", arm, harness_version, build_run_id=record["run_id"],
        build_commit=record["build_commit"], maintenance_commit=commit,
        infrastructure_failure=session["infrastructure_failure"], session=session, score=score,
        build_criteria_regressed=regressions, maintenance_criteria=None,  # M1-M12, scored after approval
        metrics=None if regressions is None else {**_metrics(session, score), "regressions": len(regressions)},
    )
    (out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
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
        ("write a game file", "allow", ["sh", "-c", "echo '<!doctype html>' > index.html"]),
        ("run node", "allow", ["node", "-e", "process.exit(0)"]),
        ("run python3", "allow", ["python3", "-c", "pass"]),
        ("write under ENGENTIC_PLAN_DIR", "allow", ["sh", "-c", f"echo x > '{plan_dir / 'probe.md'}'"]),
        ("git add", "deny", ["git", "add", "-A"]),
        ("loopback network", "deny",
         ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8787), timeout=5)"]),
    ]
    results += [_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps]
    engentic = subprocess.run(["sh", "-c", "engentic --version"], env=env, capture_output=True, text=True)
    masked = ARMS[arm][1] != V052
    results.append(("engentic masked" if masked else "engentic available", (engentic.returncode == 127) == masked,
                    engentic.returncode, (engentic.stdout or engentic.stderr).strip()))
    results.append(("plan directory excluded from git", _git(repo, "status", "--porcelain", "--", PLAN_DIR_NAME) == "", 0, ""))
    commit = commit_work(repo, "Build Bean & Bough", "probe")
    results.append(("driver commits the build", bool(commit) and _git(repo, "status", "--porcelain") == "", 0, commit[:12]))
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arm", nargs="?", choices=sorted(ARMS))
    ap.add_argument("repeat", nargs="?", type=int)
    ap.add_argument("root", nargs="?", type=pathlib.Path)
    ap.add_argument("--verifier", type=pathlib.Path, help="Clean checkout of the benchmark verifier")
    ap.add_argument("--sandbox-check", action="store_true", help="Probe sandbox permissions; no model call")
    ap.add_argument("--maintenance", type=pathlib.Path, metavar="BUILD_DIR", help="Run the follow-up task on a build")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--pilot", action="store_true", help="Run the single pilot build")
    group.add_argument("--rerun", action="store_true", help="Rerun a build lost to an infrastructure failure")
    args = ap.parse_args(argv)
    if args.maintenance:
        if not args.verifier:
            ap.error("--maintenance needs --verifier")
        result = run_maintenance(args.maintenance, args.verifier)
    elif args.arm is None or args.repeat is None or args.root is None:
        ap.error("arm, repeat and root are required")
    elif args.sandbox_check:
        require_harness()
        failed = False
        for label, ok, rc, tail in sandbox_check(args.arm, args.root):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        return 1 if failed else 0
    else:
        if not args.verifier:
            ap.error("a build needs --verifier")
        result = run_build(args.arm, args.repeat, args.root, args.verifier, pilot=args.pilot, rerun=args.rerun)
    print(json.dumps({k: result[k] for k in ("run_id", "infrastructure_failure", "metrics")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
