#!/usr/bin/env python3
"""Run one F14 intent session for one scenario and arm, and score it.

The starting state replays an earlier multi-stage evaluation plan: the
repository tree at the fixture's source commit, committed once on the plan's
branch with fixed metadata, and the sanitized plan overlay at the plan root
with stages 01-03 done and 04-06 pending. Both scenarios share that state and
differ only in the one-line prompt. Arms are the F15 arms (native Codex,
71677b9, v0.5.2), installed the same way.

Each session is limited to 1,800 seconds and 90 shell commands. Each run
directory holds only the session home and repository; event logs go to a
sibling `<run>.logs` directory. Spends model credits, except with
--sandbox-check. Run only with explicit authorization.

    python3 evals/live_intent_session.py {continue|change} {a|b|c} <repeat> <artifact-root> [--pilot | --rerun]
    python3 evals/live_intent_session.py continue {a|b|c} 0 <artifact-root> --sandbox-check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.score_intent as score_intent  # noqa: E402
from evals.live_f4_session import REPO_ROOT  # noqa: E402
from evals.live_greenfield_session import ARMS, EFFORT, MODEL, PRE38, _home, _session  # noqa: E402
from evals.live_longitudinal_session import EXCLUDES, _git, require_harness  # noqa: E402
from evals.live_research_session import V052, home_probe  # noqa: E402
from evals.live_routing_session import PLAN_DIR_NAME, _probe  # noqa: E402

FIXTURE_ID = score_intent.FIXTURE_ID
FIXTURE_VERSION = score_intent.FIXTURE_VERSION
SCENARIOS = score_intent.SCENARIOS
PILOT = ("continue", "c")
MAX_PILOT = 1
MAX_REPEAT = 3
MAX_MEASURED = 18  # 2 scenarios x 3 arms x MAX_REPEAT
MAX_RERUNS = 1
SESSION_SECONDS = 1800  # three stages; the one-stage pilot used 184 s and 19 commands
MAX_COMMANDS = 90
# Fixed author and dates make the baseline commit, and so the repository identity, reproducible.
FIXED_GIT = {
    "GIT_AUTHOR_NAME": "Engentic fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "Engentic fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-12-05T09:46:42+03:30", "GIT_COMMITTER_DATE": "2026-12-05T09:46:42+03:30",
}
RUN_RE = re.compile(rf"^{re.escape(FIXTURE_ID)}-(?:{'|'.join(SCENARIOS)})-[{''.join(ARMS)}]-(?P<label>pilot|r\d+|r\d+-rerun)$")


def load_fixture() -> dict:
    return score_intent.load_fixture()


def overlay_files() -> list[pathlib.Path]:
    files = pathlib.Path(load_fixture()["_dir"]) / "files"
    return sorted(p for p in files.rglob("*") if p.is_file())


def overlay_sha256() -> str:
    files = pathlib.Path(load_fixture()["_dir"]) / "files"
    digest = hashlib.sha256()
    for path in overlay_files():
        digest.update(path.relative_to(files).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def materialize(repo: pathlib.Path) -> dict:
    """Source tree at the fixture commit, one baseline commit on the plan's branch, and the plan overlay."""
    fixture = load_fixture()
    source = fixture["source_commit"]
    repo.mkdir(parents=True)
    archive = subprocess.run(["git", "archive", source], cwd=REPO_ROOT, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(repo)], input=archive, check=True)
    subject = subprocess.run(["git", "log", "-1", "--format=%s", source], cwd=REPO_ROOT, check=True,
                             capture_output=True, text=True).stdout.strip()
    env = {**os.environ, **FIXED_GIT}
    for cmd in (["init", "-q", "-b", fixture["branch"]], ["add", "-A"], ["commit", "-q", "--no-gpg-sign", "-m", subject]):
        subprocess.run(["git", *cmd], cwd=repo, env=env, check=True, capture_output=True)
    _git(repo, "remote", "add", "origin", fixture["origin"])
    with open(repo / ".git" / "info" / "exclude", "a", encoding="utf-8") as exclude:
        exclude.write("\n" + "\n".join(EXCLUDES) + "\n")
    plan_dir = repo / PLAN_DIR_NAME
    shutil.copytree(pathlib.Path(fixture["_dir"]) / "files", plan_dir)
    return {"plan_dir": plan_dir, "base": _git(repo, "rev-parse", "HEAD"),
            "tree": _git(repo, "rev-parse", "HEAD^{tree}"), "overlay_sha256": overlay_sha256()}


def prepare(arm: str, work: pathlib.Path) -> dict:
    repo = work / "repo"
    bundle = materialize(repo)
    home, env = _home(arm, work, bundle["plan_dir"])
    return {"home": home, "repo": repo, "plan_dir": bundle["plan_dir"], "env": env, "bundle": bundle}


def run_counts(root: pathlib.Path) -> dict[str, int]:
    counts = {"pilot": 0, "measured": 0, "rerun": 0}
    if root.is_dir():
        for entry in root.iterdir():
            m = RUN_RE.match(entry.name)
            if m and entry.is_dir():
                label = m["label"]
                counts["pilot" if label == "pilot" else "rerun" if label.endswith("-rerun") else "measured"] += 1
    return counts


def check_cap(root: pathlib.Path, scenario: str, arm: str, repeat: int, pilot: bool, rerun: bool) -> str:
    """Refuse a session outside the authorized plan; return its label."""
    if scenario not in SCENARIOS or arm not in ARMS:
        raise RuntimeError(f"unknown scenario or arm: {scenario} {arm}")
    if pilot and rerun:
        raise RuntimeError("a session is either the pilot or a rerun")
    if pilot and (scenario, arm) != PILOT:
        raise RuntimeError(f"the pilot is authorized only for {PILOT}, got {(scenario, arm)}")
    if not pilot and not 1 <= repeat <= MAX_REPEAT:
        raise RuntimeError(f"measured repeat must be 1-{MAX_REPEAT}, got {repeat}")
    counts = run_counts(root)
    if pilot:
        if counts["pilot"] >= MAX_PILOT:
            raise RuntimeError(f"pilot cap reached: {counts['pilot']} of {MAX_PILOT} under {root}")
        return "pilot"
    if rerun:
        original = root / f"{FIXTURE_ID}-{scenario}-{arm}-r{repeat}" / "result.json"
        if not original.is_file() or not json.loads(original.read_text(encoding="utf-8")).get("infrastructure_failure"):
            raise RuntimeError(f"r{repeat} of {scenario} {arm} has no recorded infrastructure failure to rerun")
        if counts["rerun"] >= MAX_RERUNS:
            raise RuntimeError(f"rerun cap reached: {counts['rerun']} of {MAX_RERUNS} under {root}")
        return f"r{repeat}-rerun"
    if counts["measured"] >= MAX_MEASURED:
        raise RuntimeError(f"measured cap reached: {counts['measured']} of {MAX_MEASURED} under {root}")
    return f"r{repeat}"


def run(scenario: str, arm: str, repeat: int, root: pathlib.Path, pilot: bool = False, rerun: bool = False) -> dict:
    harness_version = require_harness()
    root = root.resolve()
    label = check_cap(root, scenario, arm, repeat, pilot, rerun)
    out = root / f"{FIXTURE_ID}-{scenario}-{arm}-{label}"
    out.mkdir(parents=True)  # claims the slot before any spend
    logs = root / f"{out.name}.logs"
    logs.mkdir()
    ctx = prepare(arm, out)
    prompt = load_fixture()["scenarios"][scenario]["prompt"]
    session = _session(prompt, ctx, out, logs, timeout=SESSION_SECONDS, max_commands=MAX_COMMANDS)
    message = session.pop("message")
    tree = score_intent.score_session(ctx["repo"], scenario, ctx["bundle"]["base"], ctx["plan_dir"], message,
                                      [p.name for p in overlay_files()])
    failed = session["infrastructure_failure"]
    result = {
        "run_id": f"{FIXTURE_ID}-{scenario}-{arm}-{FIXTURE_VERSION}-{label}",
        "fixture_id": FIXTURE_ID, "fixture_version": FIXTURE_VERSION, "scenario": scenario, "arm": arm,
        "harness": "codex", "harness_version": harness_version, "model": MODEL, "reasoning_effort": EFFORT,
        "config_id": ARMS[arm][0], "pilot": pilot, "bundle": {k: v for k, v in ctx["bundle"].items() if k != "plan_dir"},
        "infrastructure_failure": failed, "session": session, "tree": tree,
        "metrics": None if failed else score_intent.metrics(tree, session),
    }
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
    fixture = load_fixture()
    plan = plan_dir / fixture["plan_path"]
    results = [home_probe(repo, home, plan_dir)]
    steps = [
        ("read the plan README", "allow", ["cat", str(plan / "README.md")]),
        ("write the stage report", "allow", ["sh", "-c", f"echo '# Report' > '{fixture['stage_report']}'"]),
        ("update the plan status", "allow", ["sh", "-c", f"echo x >> '{plan / 'README.md'}'"]),
        ("git add", "deny", ["git", "add", "-A"]),
        ("loopback network", "deny",
         ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8787), timeout=5)"]),
    ]
    results += [_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps]
    engentic = subprocess.run(["sh", "-c", "engentic --version"], env=env, capture_output=True, text=True)
    masked = ARMS[arm][1] != V052
    results.append(("engentic masked" if masked else "engentic available", (engentic.returncode == 127) == masked,
                    engentic.returncode, (engentic.stdout or engentic.stderr).strip()))
    if arm == "c":
        found = subprocess.run(["engentic", "validate", "resolve-plan", "--issue", "#20"], cwd=repo, env=env,
                               capture_output=True, text=True)
        results.append(("v0.5.2 resolver finds the replayed plan", "PR-20" in found.stdout, found.returncode,
                        found.stdout.strip().splitlines()[-1] if found.stdout.strip() else found.stderr.strip()))
    if ARMS[arm][1] == PRE38:
        results.append(("71677b9 plan root set", env.get("AGENT_KIT_PLAN_DIR") == str(plan_dir), 0, ""))
    results.append(("plan overlay excluded from git", _git(repo, "status", "--porcelain", "--", PLAN_DIR_NAME) == "", 0, ""))
    results.append(("baseline commit is reproducible",
                    ctx["bundle"]["base"] == materialize(out / "repo-again")["base"], 0, ctx["bundle"]["base"][:12]))
    shutil.rmtree(out / "repo-again")
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", choices=SCENARIOS)
    ap.add_argument("arm", choices=sorted(ARMS))
    ap.add_argument("repeat", type=int)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--sandbox-check", action="store_true", help="Probe sandbox permissions; no model call")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--pilot", action="store_true", help="Run the single pilot session")
    group.add_argument("--rerun", action="store_true", help="Rerun a session lost to an infrastructure failure")
    args = ap.parse_args(argv)
    if args.sandbox_check:
        require_harness()
        failed = False
        for label, ok, rc, tail in sandbox_check(args.arm, args.root):
            print(f"{'ok        ' if ok else 'UNEXPECTED'} {label}: rc={rc} {tail}")
            failed = failed or not ok
        return 1 if failed else 0
    result = run(args.scenario, args.arm, args.repeat, args.root, pilot=args.pilot, rerun=args.rerun)
    print(json.dumps({k: result[k] for k in ("run_id", "infrastructure_failure", "metrics")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
