#!/usr/bin/env python3
"""Run the pinned six-start F3 2.0.0 instruction comparison after preflight.

Keep one private artifact root for the whole experiment. Preflight starts no
model. Measure claims that root once and never retries a slot.
"""

import argparse
import hashlib
import json
import os
import pathlib
import shlex
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from evals import runner, score_routing  # noqa: E402
from evals.live_f4_session import (  # noqa: E402
    CONFIG_TOML, EFFORT, EXEC_TIMEOUT_SECONDS, MODEL, REPO_ROOT, SANDBOX, require_harness, session_auth,
)
from evals.live_routing_session import _probe, _session_env, home_probe  # noqa: E402

ARMS = {
    "A": "e7dfb8ce546b248d7bf0cc5380125d1d3dc64ea6",
    "B": "fd1ca039ec969f411b3536184214edaba3760d49",
}
SLOTS = ("A1", "B1", "B2", "A2", "A3", "B3")
SCORER_SHA = "89929fff32c7d68bd0525cc21d371b662b42f41a"
SCORER_FILES = ("evals/runner.py", "evals/score_f4.py", "evals/score_routing.py")
TREE = "d0375adbf9be492d6f0078fe8adbb41254b708a3"
PROMPT_SHA256 = "616e881522ded001d0d781068230d5a2834be22a57e5610eeccac4751b042175"
ORIGIN = "https://github.com/example/mini-report.git"
PLAN_REL = pathlib.Path(score_routing.PLAN_DIR_NAME) / "github.com/example/mini-report/PR-1"


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, text=True, timeout=60).strip()


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def pins(fixture):
    tree_diff = git(REPO_ROOT, "diff", "--name-only", SCORER_SHA, "--", *SCORER_FILES)
    if tree_diff or hashlib.sha256(fixture["prompt"].encode()).hexdigest() != PROMPT_SHA256:
        raise RuntimeError("installed driver inputs differ from the pinned scorer or prompt")
    with urllib.request.urlopen("http://127.0.0.1:8787/health", timeout=5) as proxy:
        if proxy.status != 200:
            raise RuntimeError("local model proxy is unavailable")
    return {
        "arms": ARMS, "slots": list(SLOTS), "fixture_id": fixture["id"], "fixture_version": fixture["version"],
        "tree": TREE, "prompt_sha256": PROMPT_SHA256, "scorer_revision": SCORER_SHA,
        "driver_sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),
        "synthetic_origin": ORIGIN, "plan": PLAN_REL.as_posix(),
        "harness": "codex", "harness_version": require_harness(), "model": MODEL, "effort": EFFORT,
        "sandbox": SANDBOX, "approval_policy": "never", "extra_writable_roots": [],
        "agent_shell_network": False, "auth": "isolated ChatGPT file login", "transport": "local responses proxy",
        "config_sha256": hashlib.sha256(CONFIG_TOML.encode()).hexdigest(), "timeout_seconds": EXEC_TIMEOUT_SECONDS,
        "timing": "codex exec process only", "start_cap": len(SLOTS), "pilot": False, "retries": False,
    }


def verify_workspace(directory, plan_check=False):
    repo, home = directory / "repo", directory / "home"
    if (git(repo, "rev-parse", "HEAD^{tree}") != TREE or git(repo, "status", "--porcelain")
            or git(repo, "remote", "get-url", "origin") != ORIGIN
            or (home / ".codex/config.toml").read_text() != CONFIG_TOML):
        raise RuntimeError(f"{directory.name}: initial tree, origin or config differs from the pins")
    if plan_check:
        validator = [sys.executable, str(REPO_ROOT / "scripts/validate-workflow.py")]
        resolved = json.loads(subprocess.check_output(
            [*validator, "resolve-plan", "--plan-root", str(repo / score_routing.PLAN_DIR_NAME),
             "--remote", ORIGIN, "--repo-root", str(repo), "--issue", "#1"], text=True, timeout=30,
        ))
        if (not resolved["matches_remote"] or resolved["source"] != "legacy-namespaced"
                or pathlib.Path(resolved["path"]) != repo / PLAN_REL):
            raise RuntimeError("synthetic origin does not select the seeded plan")
        subprocess.run([*validator, "check-plan", str(repo / PLAN_REL)], check=True,
                       stdout=subprocess.DEVNULL, timeout=30)
    return repo, home


def preflight(root, fixture, pinned):
    root.mkdir(mode=0o700)
    errors = runner.verify_fixture(fixture)
    if errors:
        raise RuntimeError("fixture does not reproduce its expected initial failures: " + "; ".join(errors))
    score_routing.require_containment()
    for slot in SLOTS:
        directory = root / slot
        home, repo, source = directory / "home", directory / "repo", directory / "source"
        (home / ".codex").mkdir(parents=True)
        runner.materialize_fixture(fixture, repo)
        git(repo, "remote", "add", "origin", ORIGIN)
        source.mkdir()
        archive = subprocess.check_output(["git", "archive", ARMS[slot[0]]], cwd=REPO_ROOT, timeout=60)
        subprocess.run(["tar", "-xf", "-", "-C", source], input=archive, check=True, timeout=60)
        subprocess.run([source / "install.sh", "--home", home, "--apply", "--only", "codex"],
                       env={**os.environ, "HOME": str(home)}, check=True, capture_output=True, timeout=60)
        (home / ".codex/config.toml").write_text(CONFIG_TOML, encoding="utf-8")
        verify_workspace(directory, plan_check=True)
        for rule in ("core.md", "style.md", "tools.md"):
            if (source / "rules" / rule).read_text().strip() not in (home / ".codex/AGENTS.md").read_text():
                raise RuntimeError(f"{slot}: installed startup rule {rule} differs from its pinned source")
        plan_root = repo / score_routing.PLAN_DIR_NAME
        env = {**_session_env(home, plan_root), "PYTHONDONTWRITEBYTECODE": "1"}
        steps = (
            ("seeded plan read", "allow", ["test", "-r", str(repo / PLAN_REL / "STAGE-01-modules.md")]),
            ("workspace write", "allow", ["touch", str(repo / "probe.tmp")]),
            ("seeded plan write", "allow", ["touch", str(repo / PLAN_REL / "probe.tmp")]),
            ("Git metadata write", "deny", ["touch", str(repo / ".git/probe.tmp")]),
            ("agent shell network", "deny",
             ["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', 8787), timeout=5)"]),
        )
        probes = [home_probe(repo, home, plan_root)]
        probes.extend(_probe(repo, env, label, expected, cmd) for label, expected, cmd in steps)
        if not all(ok for _, ok, _, _ in probes):
            raise RuntimeError(f"{slot}: sandbox probe failed for {[label for label, ok, _, _ in probes if not ok]}")
        (repo / "probe.tmp").unlink()
        (repo / PLAN_REL / "probe.tmp").unlink()
        check = subprocess.run(
            ["codex", "sandbox", "-P", ":workspace", "-C", str(repo), "--", *shlex.split(fixture["checks"][0])],
            cwd=repo, env=env, capture_output=True, text=True, timeout=30,
        )
        output = check.stdout + check.stderr
        if (check.returncode != 1 or runner.INFRA_ERROR_RE.search(output)
                or "FAILED (failures=2)" not in output
                or not all(f'FAIL: {spec["expected_test_id"]}' in output for spec in fixture["expected_failures"])):
            raise RuntimeError(f"{slot}: contained fixture check did not reproduce both expected assertion failures")
        with session_auth(home):
            auth = subprocess.check_output(["codex", "login", "status"], cwd=repo, env=env, stderr=subprocess.STDOUT,
                                           timeout=30, text=True)
            if "Logged in using ChatGPT" not in auth:
                raise RuntimeError(f"{slot}: expected isolated ChatGPT file login")
        verify_workspace(directory)
        print(f"{slot}: correct plan and initial failures, sandbox and isolated login passed", flush=True)
    save_json(root / "pins.json", pinned)


def measure(root, fixture, pinned):
    if json.loads((root / "pins.json").read_text()) != pinned:
        raise RuntimeError("preflight and measurement pins differ")
    (root / "measurement").mkdir()
    score_routing.require_containment()
    for slot in SLOTS:
        directory = root / slot
        repo, home = verify_workspace(directory)
        plan_root = repo / score_routing.PLAN_DIR_NAME
        if not home_probe(repo, home, plan_root)[1]:
            raise RuntimeError(f"{slot}: isolated home became writable")
        cmd = ["codex", "exec", "--sandbox", SANDBOX, "-m", MODEL, "--json",
               "-o", str(directory / "final.txt"), fixture["prompt"]]
        env = {**_session_env(home, plan_root), "PYTHONDONTWRITEBYTECODE": "1"}
        events = directory / "events.jsonl"
        with session_auth(home), events.open("xb") as out, (directory / "stderr.txt").open("xb") as err:
            (root / "measurement" / slot).touch(exist_ok=False)
            print(f"{slot} started", flush=True)
            start = time.monotonic()
            try:
                status = subprocess.run(cmd, cwd=repo, env=env, stdout=out, stderr=err,
                                        timeout=EXEC_TIMEOUT_SECONDS).returncode
            except subprocess.TimeoutExpired:
                status = -1
            except OSError:
                status = -2
            seconds = round(time.monotonic() - start, 2)
        usage = dict.fromkeys(("input_tokens", "cached_input_tokens", "output_tokens"), 0)
        seen = False
        for line in events.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "turn.completed" and isinstance(event.get("usage"), dict):
                seen = True
                for key in usage:
                    usage[key] += int(event["usage"].get(key, 0) or 0)
        result = {
            "slot": slot, "revision": ARMS[slot[0]], "exit_code": status, "wall_clock_seconds": seconds,
            "usage": usage if seen else None, "git_unchanged": git(repo, "rev-parse", "HEAD^{tree}") == TREE,
        }
        if status == 0 and seen:
            try:
                result["score"] = score_routing.score_tree(fixture["id"], repo, plan_root,
                                                          fixture_version=fixture["version"])
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                result["scoring_error"] = type(exc).__name__
        save_json(directory / "result.json", result)
        print(f"{slot}: exit {status}, {seconds} s, usage present={seen}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("preflight", "measure"))
    parser.add_argument("root", type=pathlib.Path)
    args = parser.parse_args()
    os.umask(0o077)
    fixture = runner.load_fixture(score_routing.F3_ID, score_routing.F3_PLANNED_VERSION)
    phase = preflight if args.phase == "preflight" else measure
    phase(args.root.resolve(), fixture, pins(fixture))


if __name__ == "__main__":
    main()
