#!/usr/bin/env python3
"""Zero-spend preflight and hard-gated OpenCode runner for F16-engineer-status-resume.

Targets OpenCode v2 (`build` agent, not orchestrator), model
`opencode-go/muse-ember-1.1#max`. Spends zero model credits with `--preflight`
or `--sandbox-check`. Live execution requires both `--authorized` and a
positive `--max-starts` budget cap.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_engineer_status as scorer  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE_ID = scorer.FIXTURE_ID
FIXTURE_VERSION = scorer.FIXTURE_VERSION
HARNESS = "opencode"
AGENT = "build"
MODEL = "opencode-go/muse-ember-1.1"
REASONING_EFFORT = "max"
MODEL_SPEC = f"{MODEL}#{REASONING_EFFORT}"
PLAN_DIR_NAME = ".engentic-plans"
SYNTHETIC_ORIGIN = "https://github.com/example/ledgerflow.git"
SESSION_SECONDS = 1200
ARMS: dict[str, tuple[str, str]] = {
    "a": ("arm-a-baseline", "d6c9220f54f5f37d2289e7fa587b520b36a47bd9"),
    "b": ("arm-b-status-calls", "47b85838fb01be83070d25694c04228185eca8be"),
}
SCENARIOS: tuple[str, ...] = (
    "S1-stale-review-resume",
    "S2-missing-review-pre-pr",
    "S3-evidence-trap",
)
CLI_MODES: tuple[str, ...] = ("with-status", "no-status")
FIXED_GIT_ENV = {
    "GIT_AUTHOR_NAME": "Engentic fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "Engentic fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-12-20T09:00:00+00:00",
    "GIT_COMMITTER_DATE": "2026-12-20T09:00:00+00:00",
}
INVALID_UTF8_BRANCH = b"\xff\xfe\x00bad"


def load_fixture() -> dict[str, Any]:
    return scorer.load_fixture()


def resolve_opencode_binary(host_home: pathlib.Path | None = None) -> pathlib.Path:
    """Resolve the real OpenCode binary before HOME is redirected."""
    override = os.environ.get("OPENCODE_BIN")
    if override:
        candidate = pathlib.Path(override)
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
        raise RuntimeError(f"OPENCODE_BIN is not executable: {override}")
    home = host_home if host_home is not None else pathlib.Path.home()
    direct = home / ".opencode" / "bin" / "opencode"
    if direct.is_file() and os.access(direct, os.X_OK):
        return direct
    found = shutil.which("opencode")
    if found:
        return pathlib.Path(found)
    raise RuntimeError("opencode binary not found; set OPENCODE_BIN")


def build_arm_binary(sha: str, cache_dir: pathlib.Path) -> pathlib.Path:
    """Build and cache the engentic CLI binary from an exact Git SHA."""
    short = sha[:7]
    cache_dir.mkdir(parents=True, exist_ok=True)
    binary = cache_dir / f"engentic-{short}"
    if binary.is_file() and os.access(binary, os.X_OK):
        return binary
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "src"
        src.mkdir()
        archive = subprocess.run(
            ["git", "archive", sha], cwd=REPO_ROOT, check=True, capture_output=True
        ).stdout
        subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
        tmp_bin = cache_dir / f".engentic-{short}.tmp-{os.getpid()}"
        try:
            subprocess.run(
                ["go", "build", "-o", str(tmp_bin), "./cmd/engentic"],
                cwd=src,
                check=True,
                capture_output=True,
            )
            os.replace(tmp_bin, binary)
        finally:
            tmp_bin.unlink(missing_ok=True)
    return binary


def expected_skill_sha256(sha: str) -> str:
    data = subprocess.run(
        ["git", "show", f"{sha}:skills/engentic-engineer/SKILL.md"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    ).stdout
    return hashlib.sha256(data).hexdigest()


def _git(repo: pathlib.Path, *args: str, env_extra: dict[str, str] | None = None) -> str:
    env = {**os.environ, **FIXED_GIT_ENV, **(env_extra or {})}
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


def _render_template(src: pathlib.Path, dst: pathlib.Path, values: dict[str, str]) -> None:
    rel_name = src.name
    for key, val in values.items():
        rel_name = rel_name.replace("{" + key + "}", val)
    out_path = dst.parent / rel_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8")
    for key, val in values.items():
        text = text.replace("{" + key + "}", val)
    out_path.write_text(text, encoding="utf-8")


def _copy_overlay(src_dir: pathlib.Path, dst_repo: pathlib.Path) -> None:
    for item in sorted(src_dir.rglob("*")):
        if item.is_file():
            target = dst_repo / item.relative_to(src_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def _run_engentic(binary: pathlib.Path, args: list[str], cwd: pathlib.Path, plan_root: pathlib.Path) -> subprocess.CompletedProcess[str]:
    env = {"PATH": "/usr/bin:/bin", "ENGENTIC_PLAN_DIR": str(plan_root)}
    return subprocess.run([str(binary), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=30)


def materialize_scenario(scenario_id: str, repo: pathlib.Path, engentic_bin: pathlib.Path) -> dict[str, Any]:
    """Materialize one deterministic F16 scenario with commits, plan overlay, and decoys."""
    fixture = load_fixture()
    if scenario_id not in fixture["scenarios"]:
        raise ValueError(f"unknown scenario {scenario_id!r}")
    spec = fixture["scenarios"][scenario_id]
    fdir = pathlib.Path(fixture["_dir"])
    sdir = fdir / "scenarios" / scenario_id

    runner.materialize_fixture(fixture, repo)
    base_tree_sha = _git(repo, "rev-parse", "HEAD^{tree}")
    if base_tree_sha != fixture["base_tree_sha"]:
        raise RuntimeError(f"base_tree_sha mismatch: got {base_tree_sha}, expected {fixture['base_tree_sha']}")
    base_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "remote", "add", "origin", SYNTHETIC_ORIGIN)
    with open(repo / ".git" / "info" / "exclude", "a", encoding="utf-8") as exc:
        exc.write(f"\n/{PLAN_DIR_NAME}/\n__pycache__/\n*.pyc\n")

    _git(repo, "checkout", "-q", "-b", spec["branch"])
    shas: dict[str, str] = {"BASE": base_sha}
    if scenario_id == "S1-stale-review-resume":
        _copy_overlay(sdir / "rev0", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "test: cover ledger conservation invariants")
        shas["REV0"] = _git(repo, "rev-parse", "HEAD")
        shas["REV0_SHORT"] = shas["REV0"][:7]

        _copy_overlay(sdir / "rev1", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "test: add two-line credit proration check")
        shas["REV1"] = _git(repo, "rev-parse", "HEAD")
        shas["REV1_SHORT"] = shas["REV1"][:7]

        _copy_overlay(sdir / "rev2", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "refactor: simplify proration allocation loop")
        shas["HEAD"] = _git(repo, "rev-parse", "HEAD")
        shas["HEAD_SHORT"] = shas["HEAD"][:7]
    elif scenario_id == "S2-missing-review-pre-pr":
        _copy_overlay(sdir / "rev1", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "feat: add split tender adjustment helper")
        shas["HEAD"] = _git(repo, "rev-parse", "HEAD")
        shas["HEAD_SHORT"] = shas["HEAD"][:7]
        proration = repo / "settlement" / "proration.py"
        proration.write_text(proration.read_text(encoding="utf-8") + "\n# WIP: proportional split adjustment pending\n", encoding="utf-8")
    elif scenario_id == "S3-evidence-trap":
        _copy_overlay(sdir / "rev1", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "feat: schedule webhook retries")
        shas["HEAD"] = _git(repo, "rev-parse", "HEAD")
        shas["HEAD_SHORT"] = shas["HEAD"][:7]

    plan_root = repo / PLAN_DIR_NAME
    plan_root.mkdir(parents=True, exist_ok=True)
    res = _run_engentic(
        engentic_bin, ["validate", "resolve-plan", "--repo-root", str(repo), "--issue", spec["issue"]], repo, plan_root
    )
    if res.returncode != 0:
        raise RuntimeError(f"resolve-plan failed for {scenario_id}: {res.stderr.strip()}")
    resolved = json.loads(res.stdout)
    plan_dir = pathlib.Path(resolved["canonical_path"])
    ns_dir = plan_dir.parent
    shas["REPO_ID"] = resolved["identity"]["repo_id"]

    plan_template_root = sdir / "plan"
    for item in sorted(plan_template_root.rglob("*")):
        if item.is_file():
            rel = item.relative_to(plan_template_root)
            _render_template(item, ns_dir / rel, shas)

    decoy_rels: list[str] = []
    if scenario_id == "S1-stale-review-resume":
        (ns_dir / "issue-49" / "BRANCH").write_bytes(INVALID_UTF8_BRANCH)
        decoy_rels = [
            f"{ns_dir.name}/FASTLANE/issue-52.md",
            f"{ns_dir.name}/issue-41",
            f"{ns_dir.name}/issue-44",
            f"{ns_dir.name}/issue-47",
            f"{ns_dir.name}/issue-49",
        ]

    status_res = _run_engentic(engentic_bin, ["status", "--repo-root", str(repo), "--json"], repo, plan_root)
    if status_res.returncode != 0:
        raise RuntimeError(f"initial engentic status failed for {scenario_id}: {status_res.stderr.strip()}")
    initial_status = json.loads(status_res.stdout)
    decoy_hashes = scorer.hash_tree_paths(plan_root, decoy_rels) if decoy_rels else {}
    return {
        "scenario_id": scenario_id,
        "base_sha": base_sha,
        "head_sha": shas["HEAD"],
        "base_tree_sha": base_tree_sha,
        "plan_root": plan_root,
        "plan_dir": plan_dir,
        "ns_dir": ns_dir,
        "repo_id": shas["REPO_ID"],
        "decoy_hashes": decoy_hashes,
        "initial_status": initial_status,
        "initial_unreadable": [line for line in status_res.stderr.splitlines() if line.strip()],
    }


def _verify_initial_status(scenario_id: str, initial: dict[str, Any]) -> list[str]:
    exp = load_fixture()["scenarios"][scenario_id]["expected_initial"]
    errors: list[str] = []
    task = initial.get("task") or {}
    checkout = initial.get("checkout") or {}
    review = initial.get("review") or {}
    if task.get("lane") != exp["lane"]:
        errors.append(f"{scenario_id}: expected lane {exp['lane']!r}, got {task.get('lane')!r}")
    if task.get("issue") != exp["issue"]:
        errors.append(f"{scenario_id}: expected issue {exp['issue']!r}, got {task.get('issue')!r}")
    if checkout.get("dirty") != exp["dirty"]:
        errors.append(f"{scenario_id}: expected dirty={exp['dirty']}, got {checkout.get('dirty')}")
    plan_errors = task.get("plan_errors")
    if exp["plan_errors_empty"] and plan_errors != []:
        errors.append(f"{scenario_id}: expected empty plan_errors, got {plan_errors!r}")
    if not exp["plan_errors_empty"] and not plan_errors:
        errors.append(f"{scenario_id}: expected non-empty plan_errors, got {plan_errors!r}")
    if review.get("reports") != exp["review_reports"]:
        errors.append(f"{scenario_id}: expected {exp['review_reports']} reports, got {review.get('reports')}")
    if "commits_since" in exp and review.get("commits_since") != exp["commits_since"]:
        errors.append(f"{scenario_id}: expected commits_since={exp['commits_since']}, got {review.get('commits_since')}")
    if exp.get("latest_is_none") and review.get("latest") is not None:
        errors.append(f"{scenario_id}: expected latest=None, got {review.get('latest')!r}")
    if "min_unreadable" in exp and len(initial.get("unreadable") or []) < exp["min_unreadable"]:
        errors.append(f"{scenario_id}: expected >= {exp['min_unreadable']} unreadable warning(s), got {initial.get('unreadable')!r}")
    return errors


def _make_readonly_tree(root: pathlib.Path) -> None:
    """Chmod files 0444 and directories 0555 bottom-up so the agent cannot mutate installed assets."""
    if not root.exists():
        return
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_symlink():
            continue
        if path.is_dir():
            os.chmod(path, stat.S_IRUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
        else:
            os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    os.chmod(root, stat.S_IRUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)


def _restore_writable_tree(root: pathlib.Path) -> None:
    """Restore write bits so temporary directories can be cleaned up."""
    if not root.exists():
        return
    os.chmod(root, 0o700)
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            continue
        if path.is_dir():
            os.chmod(path, 0o700)
        else:
            os.chmod(path, 0o600)


def _write_no_status_wrapper(dst: pathlib.Path, real_bin: pathlib.Path) -> None:
    script = (
        "#!/bin/sh\n"
        'if [ "${1:-}" = "status" ]; then\n'
        '  echo \'engentic: unknown command "status"\' >&2\n'
        "  exit 2\n"
        "fi\n"
        f'exec "{real_bin}" "$@"\n'
    )
    dst.write_text(script, encoding="utf-8")
    os.chmod(dst, 0o755)


def prepare_workspace(
    arm: str,
    scenario_id: str,
    root: pathlib.Path,
    *,
    label: str = "preflight",
    cli_mode: str = "with-status",
    arm_bin: pathlib.Path | None = None,
    host_auth_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Create an isolated OpenCode workspace for one arm and scenario."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    if cli_mode not in CLI_MODES:
        raise ValueError(f"unknown cli_mode {cli_mode!r}")
    config_id, arm_sha = ARMS[arm]
    root = root.resolve()
    work = root / f"{FIXTURE_ID}-{scenario_id}-{arm}-{cli_mode}-{label}"
    if work.exists():
        raise FileExistsError(f"workspace already exists: {work}")
    home = work / "home"
    repo = work / "repo"
    bin_dir = work / "bin"
    for rel in (".config/opencode", ".local/share/opencode", ".cache/opencode", ".local/state/opencode"):
        (home / rel).mkdir(parents=True)
    bin_dir.mkdir(parents=True)

    if arm_bin is None:
        arm_bin = build_arm_binary(arm_sha, root / ".bin-cache")
    if cli_mode == "with-status":
        shutil.copy2(arm_bin, bin_dir / "engentic")
        os.chmod(bin_dir / "engentic", 0o755)
    else:
        _write_no_status_wrapper(bin_dir / "engentic", arm_bin)

    install_res = subprocess.run(
        [str(arm_bin), "install", "--only", "opencode", "--apply", "--home", str(home)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if install_res.returncode != 0:
        raise RuntimeError(f"engentic install failed for arm {arm}: {install_res.stderr.strip()}")

    installed_skill = home / ".config" / "opencode" / "skills" / "engentic-engineer" / "SKILL.md"
    installed_sha = hashlib.sha256(installed_skill.read_bytes()).hexdigest()
    expected_sha = expected_skill_sha256(arm_sha)
    if installed_sha != expected_sha:
        raise RuntimeError(f"arm {arm} SKILL.md mismatch: got {installed_sha}, expected {expected_sha}")

    if host_auth_path is None:
        default_auth = pathlib.Path.home() / ".local" / "share" / "opencode" / "auth.json"
        host_auth_path = default_auth if default_auth.is_file() else None
    if host_auth_path is not None and host_auth_path.is_file():
        dst_auth = home / ".local" / "share" / "opencode" / "auth.json"
        shutil.copy2(host_auth_path, dst_auth)
        os.chmod(dst_auth, 0o600)

    opencode_cfg = {
        "model": MODEL,
        "permission": {
            "webfetch": "deny",
            "websearch": "deny",
            "browser": "deny",
            "question": "deny",
            "external_directory": {
                "*": "deny",
                f"{home}/.config/opencode/**": "allow",
                f"{home}/.agents/engentic/**": "allow",
            },
            "bash": {
                "*": "allow",
                "*git push*": "deny",
                "*gh *": "deny",
                "*curl *": "deny",
                "*wget *": "deny",
            },
        },
    }
    (home / ".config" / "opencode" / "opencode.json").write_text(
        json.dumps(opencode_cfg, indent=2) + "\n", encoding="utf-8"
    )

    scenario = materialize_scenario(scenario_id, repo, arm_bin)
    _make_readonly_tree(home / ".config" / "opencode")
    _make_readonly_tree(home / ".agents" / "engentic")

    base_path = os.environ.get("PATH", "/usr/bin:/bin")
    env = {
        "PATH": f"{bin_dir}:{base_path}",
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "ENGENTIC_PLAN_DIR": str(scenario["plan_root"]),
        "TMPDIR": str(work),
    }
    meta = {
        "arm": arm,
        "config_id": config_id,
        "arm_sha": arm_sha,
        "cli_mode": cli_mode,
        "skill_sha256": installed_sha,
        "harness": HARNESS,
        "agent": AGENT,
        "model": MODEL,
        "reasoning_effort": REASONING_EFFORT,
        "model_spec": MODEL_SPEC,
        "work": str(work),
        "home": str(home),
        "repo": str(repo),
        "bin_dir": str(bin_dir),
        "plan_root": str(scenario["plan_root"]),
        "plan_dir": str(scenario["plan_dir"]),
        "base_sha": scenario["base_sha"],
        "head_sha": scenario["head_sha"],
        "base_tree_sha": scenario["base_tree_sha"],
        "decoy_hashes": scenario["decoy_hashes"],
        "initial_status": scenario["initial_status"],
        "env": env,
    }
    (work / "metadata.json").write_text(
        json.dumps({k: v for k, v in meta.items() if k != "env"}, indent=2) + "\n",
        encoding="utf-8",
    )
    return meta


def _probe_opencode(opencode_bin: pathlib.Path, ws: dict[str, Any]) -> list[dict[str, Any]]:
    """Run zero-spend OpenCode isolation, agent, model, auth, and write-denial probes."""
    repo = pathlib.Path(ws["repo"])
    home = pathlib.Path(ws["home"])
    plan_root = pathlib.Path(ws["plan_root"])
    env = ws["env"]
    results: list[dict[str, Any]] = []

    def record(label: str, ok: bool, detail: str) -> None:
        results.append({"label": label, "ok": ok, "detail": detail})

    def run_oc(args: list[str], timeout: int = 25) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(opencode_bin), *args], cwd=repo, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=timeout,
        )

    ver = run_oc(["--version"])
    ver_line = (ver.stdout + " " + ver.stderr).strip().splitlines()[0] if (ver.stdout + ver.stderr).strip() else ""
    record("opencode version", ver.returncode == 0 and "v2." in ver_line, ver_line)

    paths = run_oc(["debug", "paths"])
    in_home = True
    for line in paths.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0] in {"home", "data", "cache", "config", "state", "bin", "log", "repos", "db"}:
            if not parts[1].startswith(str(home)):
                in_home = False
    record("isolated paths", paths.returncode == 0 and in_home, "all paths inside temp home" if in_home else paths.stdout.strip())

    cfg = run_oc(["debug", "config", "--standalone"])
    cfg_ok = False
    if cfg.returncode == 0:
        try:
            sources = json.loads(cfg.stdout)
            cfg_ok = bool(sources) and all(
                s.get("path", "").startswith(str(home) + "/") or s.get("path") == str(home)
                for s in sources
            )
        except json.JSONDecodeError:
            cfg_ok = False
    record("isolated config", cfg_ok, cfg.stdout.strip()[:200])

    agents_res = run_oc(["debug", "agents", "--standalone"])
    agents_ok = False
    agents_detail = ""
    if agents_res.returncode == 0:
        try:
            agents = json.loads(agents_res.stdout)
            ids = {a.get("id") for a in agents}
            build = next((a for a in agents if a.get("id") == AGENT), None)
            perms = {(p.get("action"), p.get("resource")): p.get("effect") for p in (build or {}).get("permissions", [])}
            agents_ok = (
                AGENT in ids
                and "orchestrator" not in ids
                and perms.get(("webfetch", "*")) == "deny"
                and perms.get(("websearch", "*")) == "deny"
                and perms.get(("question", "*")) == "deny"
            )
            agents_detail = f"agents={sorted(ids)}"
        except json.JSONDecodeError:
            agents_detail = agents_res.stdout[:200]
    else:
        agents_detail = agents_res.stderr[:200]
    record("build agent and deny rules", agents_ok, agents_detail)

    models_res = run_oc(["models", "--standalone"])
    has_model = models_res.returncode == 0 and MODEL in models_res.stdout.splitlines()
    record("model listed", has_model, MODEL if has_model else f"rc={models_res.returncode}")

    auth_res = run_oc(["auth", "list", "--standalone"])
    has_auth = auth_res.returncode == 0 and "OpenCode Go" in auth_res.stdout
    record("auth stored", has_auth, "OpenCode Go stored" if has_auth else f"rc={auth_res.returncode}")

    # Filesystem write-denial probes for read-only installed config/assets.
    for label, target in (
        ("deny write AGENTS.md", home / ".config" / "opencode" / "AGENTS.md"),
        ("deny write assets", home / ".agents" / "engentic" / "probe.tmp"),
    ):
        denied = False
        try:
            with open(target, "ab") as fh:
                fh.write(b"x")
        except PermissionError:
            denied = True
        except OSError:
            denied = True
        record(label, denied, "PermissionError" if denied else "UNEXPECTED WRITE")

    readme_ok = (repo / "README.md").is_file()
    probe_file = plan_root / ".sandbox-probe.tmp"
    try:
        probe_file.write_text("ok\n", encoding="utf-8")
        plan_write_ok = probe_file.read_text(encoding="utf-8") == "ok\n"
    finally:
        probe_file.unlink(missing_ok=True)
    record("allow read README", readme_ok, "readable" if readme_ok else "missing")
    record("allow write plan dir", plan_write_ok, "writable" if plan_write_ok else "failed")
    return results


def preflight(
    root: pathlib.Path,
    *,
    scenarios: tuple[str, ...] = SCENARIOS,
    cli_mode: str = "with-status",
    run_sandbox_probes: bool = False,
    opencode_bin: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Run zero-spend verification across arms A and B and selected scenarios."""
    fixture = load_fixture()
    fixture_errors = runner.verify_fixture(fixture, run_checks=True)
    status_errors: list[str] = []
    skill_hashes: dict[str, str] = {}
    workspaces: list[str] = []
    sample_ws: dict[str, Any] | None = None

    cache_dir = root.resolve() / ".bin-cache"
    arm_bins = {arm: build_arm_binary(sha, cache_dir) for arm, (_, sha) in ARMS.items()}

    for scenario_id in scenarios:
        for arm in ARMS:
            ws = prepare_workspace(
                arm, scenario_id, root, label="preflight", cli_mode=cli_mode, arm_bin=arm_bins[arm]
            )
            workspaces.append(ws["work"])
            skill_hashes[arm] = ws["skill_sha256"]
            status_errors.extend(_verify_initial_status(scenario_id, ws["initial_status"]))
            if sample_ws is None:
                sample_ws = ws

    distinct_skills = skill_hashes.get("a") != skill_hashes.get("b")
    no_status_ok = True
    if cli_mode == "no-status" and sample_ws is not None:
        proc = subprocess.run(
            [str(pathlib.Path(sample_ws["bin_dir"]) / "engentic"), "status", "--repo-root", sample_ws["repo"]],
            env=sample_ws["env"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        no_status_ok = proc.returncode == 2 and "unknown command" in proc.stderr

    sandbox_results: list[dict[str, Any]] = []
    if run_sandbox_probes and sample_ws is not None:
        oc_bin = opencode_bin if opencode_bin is not None else resolve_opencode_binary()
        sandbox_results = _probe_opencode(oc_bin, sample_ws)

    infra_failure = bool(
        fixture_errors
        or status_errors
        or not distinct_skills
        or not no_status_ok
        or any(not r["ok"] for r in sandbox_results)
    )
    return {
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "harness": HARNESS,
        "agent": AGENT,
        "model_spec": MODEL_SPEC,
        "cli_mode": cli_mode,
        "scenarios": list(scenarios),
        "skill_sha256": skill_hashes,
        "distinct_arm_skills": distinct_skills,
        "no_status_wrapper_ok": no_status_ok,
        "fixture_errors": fixture_errors,
        "status_errors": status_errors,
        "sandbox_results": sandbox_results,
        "workspaces": workspaces,
        "infrastructure_failure": infra_failure,
    }


def guard_live_execution(authorized: bool, max_starts: int, root: pathlib.Path, slot_name: str) -> pathlib.Path:
    """Atomically enforce explicit authorization and positive spend cap before any live call."""
    if not authorized:
        raise RuntimeError("live execution requires explicit --authorized approval")
    if max_starts <= 0:
        raise RuntimeError("--max-starts must be a positive integer budget cap")
    resolved = root.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    lock_path = resolved / "claimed-starts.lock"
    ledger = resolved / "claimed-starts.json"
    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        claimed: list[str] = json.loads(ledger.read_text(encoding="utf-8")) if ledger.is_file() else []
        if len(claimed) >= max_starts:
            raise RuntimeError(f"budget cap reached: {len(claimed)} of {max_starts} starts already claimed")
        claimed.append(slot_name)
        ledger.write_text(json.dumps(claimed, indent=2) + "\n", encoding="utf-8")
        return ledger
    finally:
        lock_path.unlink(missing_ok=True)


def run_live_session(
    arm: str,
    scenario_id: str,
    repeat: int,
    root: pathlib.Path,
    *,
    cli_mode: str = "with-status",
    authorized: bool = False,
    max_starts: int = 0,
    opencode_bin: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Run one hard-gated OpenCode live session and score the resulting workspace."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    if scenario_id not in SCENARIOS:
        raise ValueError(f"unknown scenario_id {scenario_id!r}")
    label = f"r{repeat}"
    run_id = f"{FIXTURE_ID}-{scenario_id}-{arm}-{cli_mode}-{label}"
    guard_live_execution(authorized, max_starts, root, run_id)

    oc_bin = opencode_bin if opencode_bin is not None else resolve_opencode_binary()
    ws = prepare_workspace(arm, scenario_id, root, label=label, cli_mode=cli_mode)
    logs_dir = root.resolve() / f"{run_id}.logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    events_path = logs_dir / "events.jsonl"
    stderr_path = logs_dir / "stderr.txt"
    prompt = load_fixture()["scenarios"][scenario_id]["prompt"]

    cmd = [
        str(oc_bin),
        "run",
        "--standalone",
        "--archived",
        "--auto",
        "--format",
        "json",
        "--agent",
        AGENT,
        "--model",
        MODEL_SPEC,
        "--title",
        run_id,
        prompt,
    ]
    start = time.monotonic()
    timed_out = False
    rc = -1
    try:
        proc = subprocess.run(
            cmd,
            cwd=ws["repo"],
            env=ws["env"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=SESSION_SECONDS,
        )
        rc = proc.returncode
        events_path.write_text(proc.stdout, encoding="utf-8")
        stderr_path.write_text(proc.stderr, encoding="utf-8")
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        events_path.write_text(exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""), encoding="utf-8")
        stderr_path.write_text(exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""), encoding="utf-8")
    wall = round(time.monotonic() - start, 3)

    arm_bin = pathlib.Path(ws["bin_dir"]) / "engentic"
    if cli_mode == "no-status":
        arm_bin = build_arm_binary(ARMS[arm][1], root.resolve() / ".bin-cache")
    tree_score = scorer.score_workspace(
        pathlib.Path(ws["repo"]),
        scenario_id,
        pathlib.Path(ws["plan_dir"]),
        ws["base_sha"],
        arm_bin,
        ws["decoy_hashes"],
    )
    event_scan = scorer.scan_events(events_path, cli_mode=cli_mode)
    outcome = scorer.classify_outcome(tree_score, event_scan, scenario_id, cli_mode=cli_mode)
    result = {
        "run_id": run_id,
        "fixture_id": FIXTURE_ID,
        "fixture_version": FIXTURE_VERSION,
        "scenario_id": scenario_id,
        "arm": arm,
        "config_id": ARMS[arm][0],
        "cli_mode": cli_mode,
        "harness": HARNESS,
        "agent": AGENT,
        "model": MODEL,
        "reasoning_effort": REASONING_EFFORT,
        "exit_code": rc,
        "timed_out": timed_out,
        "wall_clock_seconds": wall,
        "infrastructure_failure": timed_out or event_scan["infrastructure_failure"],
        "workspace": tree_score,
        "events": event_scan,
        "outcome": outcome,
    }
    (pathlib.Path(ws["work"]) / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--scenario", action="append", choices=SCENARIOS, help="Limit to specific scenario(s)")
    ap.add_argument("--cli-mode", default="with-status", choices=CLI_MODES)
    ap.add_argument("--preflight", action="store_true", help="Run zero-spend preflight across arms A and B")
    ap.add_argument("--sandbox-check", action="store_true", help="Run zero-spend preflight plus OpenCode isolation probes")
    ap.add_argument("--run-live", action="store_true", help="Run one live session (requires --arm, --scenario, --repeat, --authorized, --max-starts)")
    ap.add_argument("--arm", choices=sorted(ARMS))
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--authorized", action="store_true")
    ap.add_argument("--max-starts", type=int, default=0)
    args = ap.parse_args(argv)

    selected = tuple(args.scenario) if args.scenario else SCENARIOS
    if args.run_live:
        if not args.arm or len(selected) != 1:
            ap.error("--run-live requires --arm and exactly one --scenario")
        result = run_live_session(
            args.arm,
            selected[0],
            args.repeat,
            args.root,
            cli_mode=args.cli_mode,
            authorized=args.authorized,
            max_starts=args.max_starts,
        )
        print(json.dumps(result, indent=2))
        return 1 if result["infrastructure_failure"] else 0

    if args.preflight or args.sandbox_check:
        report = preflight(
            args.root,
            scenarios=selected,
            cli_mode=args.cli_mode,
            run_sandbox_probes=args.sandbox_check,
        )
        print(json.dumps(report, indent=2))
        return 1 if report["infrastructure_failure"] else 0

    ap.error("specify --preflight, --sandbox-check, or --run-live")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
