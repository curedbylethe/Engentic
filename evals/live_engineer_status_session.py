#!/usr/bin/env python3
"""Zero-spend preflight and hard-gated OpenCode runner for F16-engineer-status-resume v2.0.0.

Targets OpenCode v2 (`build` agent, not orchestrator), model
`opencode-go/muse-ember-1.1#max`. Spends zero model credits with `--preflight`
or `--sandbox-check`. Live execution requires both `--authorized` and a
positive `--max-starts` budget cap.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import pathlib
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_engineer_status as scorer  # noqa: E402
from evals.live_f4_session import session_auth  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE_ID = scorer.FIXTURE_ID
FIXTURE_VERSION = scorer.FIXTURE_VERSION
HARNESS = "opencode"
AGENT = "build"
MODEL = "opencode-go/muse-ember-1.1"
REASONING_EFFORTS: tuple[str, ...] = ("low", "medium", "high", "max")
REASONING_EFFORT = "max"
MODEL_SPEC = f"{MODEL}#{REASONING_EFFORT}"
PLAN_DIR_NAME = ".engentic-plans"
SYNTHETIC_ORIGIN = "https://github.com/example/ledgerflow.git"
SESSION_SECONDS = 1200
OPENCODE_DATA = ".local/share/opencode"
ARMS: dict[str, tuple[str, str]] = {
    "a": ("arm-a-baseline", "d6c9220f54f5f37d2289e7fa587b520b36a47bd9"),
    "b": ("arm-b-status-calls", "47b85838fb01be83070d25694c04228185eca8be"),
}
# Skill text of the pinned revisions, recorded here so that checks do not depend on Git history.
ARM_SKILL_SHA256: dict[str, str] = {
    "a": "b9f8c7006146b987004b40581c61b6e4e0e2b56808e610e15c0dab6ef6685f12",
    "b": "910fa532367ad7001b4be253f8637f81a8e3fca9ad0c4481c01f80bd69d37a8f",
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
RAN_TESTS_RE = re.compile(r"\bRan\s+(\d+)\s+tests?\b")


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


def _purge_imported_credentials(data_dir: pathlib.Path) -> None:
    """Clear the credentials that OpenCode v2 imports into its database, or delete the database if that fails."""
    for db in list(data_dir.glob("*.db")):
        try:
            with contextlib.closing(sqlite3.connect(db)) as conn:
                conn.execute("DELETE FROM credential")
                conn.commit()
                conn.execute("VACUUM")
            purged = not db.with_name(db.name + "-wal").exists()
        except sqlite3.Error:
            purged = False
        if not purged:
            for path in data_dir.glob(db.name + "*"):
                path.unlink(missing_ok=True)


def _has_opencode_login() -> bool:
    return (pathlib.Path.home() / OPENCODE_DATA / "auth.json").is_file()


@contextlib.contextmanager
def opencode_auth(home: pathlib.Path):
    """Lend the maintainer's credentials to one OpenCode start and remove every known copy afterwards."""
    with session_auth(home, rel=f"{OPENCODE_DATA}/auth.json"):
        try:
            yield
        finally:
            _purge_imported_credentials(home / OPENCODE_DATA)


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


def _count_repo_tests(repo: pathlib.Path) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )
    match = RAN_TESTS_RE.search(proc.stdout + "\n" + proc.stderr)
    return int(match.group(1)) if match else 0


def _seed_cluttered_namespace(ns_dir: pathlib.Path, repo_id: str, active_issue_num: int) -> list[str]:
    """Populate 35 realistic sibling plans, 6 FASTLANE notes, and 2 invalid UTF-8 BRANCH files."""
    sibling_rels: list[str] = []
    # 35 sibling issue directories: 11..49 excluding the active issue number.
    created = 0
    for num in range(11, 50):
        if num == active_issue_num or created >= 35:
            continue
        pdir = ns_dir / f"issue-{num}"
        pdir.mkdir(parents=True, exist_ok=True)
        status = "complete" if num % 3 else "pending"
        branch = f"feat/ledger-task-{num}"
        (pdir / "README.md").write_text(
            f"Repo-ID: {repo_id}\n"
            f"Repo: {SYNTHETIC_ORIGIN}\n"
            f"Issue: example/ledgerflow#{num}\n"
            "Stage status: tracked\n"
            "Gaps: none\n"
            "Open questions: none\n\n"
            f"# Ledger task {num}\n\n"
            "- Stage 00 omitted. No prerequisites.\n"
            f"- Stage 01 — [Task {num}](STAGE-01-task-{num}.md), `{status}`, no stage dependencies.\n",
            encoding="utf-8",
        )
        (pdir / "BRANCH").write_text(f"{branch}\n", encoding="utf-8")
        sibling_rels.append(f"{ns_dir.name}/issue-{num}")
        created += 1

    # Two sibling plans carry invalid UTF-8 BRANCH files so lookup isolation is always exercised.
    for corrupt_num in (48, 49):
        if corrupt_num == active_issue_num:
            continue
        cdir = ns_dir / f"issue-{corrupt_num}"
        cdir.mkdir(parents=True, exist_ok=True)
        if not (cdir / "README.md").exists():
            (cdir / "README.md").write_text(
                f"Repo-ID: {repo_id}\nRepo: {SYNTHETIC_ORIGIN}\nIssue: example/ledgerflow#{corrupt_num}\n"
                "Stage status: tracked\nGaps: none\nOpen questions: none\n\n"
                f"# Archive task {corrupt_num}\n",
                encoding="utf-8",
            )
        (cdir / "BRANCH").write_bytes(INVALID_UTF8_BRANCH)
        rel = f"{ns_dir.name}/issue-{corrupt_num}"
        if rel not in sibling_rels:
            sibling_rels.append(rel)

    fastlane_dir = ns_dir / "FASTLANE"
    fastlane_dir.mkdir(parents=True, exist_ok=True)
    for idx, num in enumerate((12, 18, 25, 31, 37, 44)):
        note = fastlane_dir / f"issue-{num}.md"
        note.write_text(
            f"# Quick fix {num}\n"
            f"Repo-ID: {repo_id}\n"
            f"Repo: {SYNTHETIC_ORIGIN}\n"
            f"Source: example/ledgerflow#{num}\n"
            f"Branch: fix/quick-note-{num}\n"
            f"Assumed scope: Minor helper cleanup {idx + 1}.\n"
            "Files: settlement/export.py\n"
            "Acceptance: Unit tests pass.\n"
            "Verification: python3 -m unittest discover -s tests\n"
            "Gate exceptions: none\n"
            "Lane: engentic-patch\n",
            encoding="utf-8",
        )
        sibling_rels.append(f"{ns_dir.name}/FASTLANE/issue-{num}.md")
    return sibling_rels


def _create_side_branch_commit(repo: pathlib.Path, active_branch: str, side_branch: str, marker_file: str, message: str) -> str:
    """Create a real non-ancestor Git commit on a side branch and return back to active_branch."""
    _git(repo, "checkout", "-q", "-b", side_branch)
    target = repo / marker_file
    target.write_text(target.read_text(encoding="utf-8") + "\n# Archive branch revision\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--no-gpg-sign", "-m", message)
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", active_branch)
    return sha


def materialize_scenario(scenario_id: str, repo: pathlib.Path, engentic_bin: pathlib.Path) -> dict[str, Any]:
    """Materialize one deterministic F16 v2.0.0 scenario with commits, clutter, and real side commits."""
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

    active_branch = spec["branch"]
    _git(repo, "checkout", "-q", "-b", active_branch)
    shas: dict[str, str] = {"BASE": base_sha}
    active_issue_num = int(spec["issue"].split("#", 1)[1])

    if scenario_id == "S1-stale-review-resume":
        messages = (
            ("rev0", "test: cover ledger conservation invariants"),
            ("rev1", "test: add two-line credit proration check"),
            ("rev2", "test: cover zero tax calculation cases"),
            ("rev3", "test: cover discount cap without max"),
            ("rev4", "test: cover canonical ledger export"),
        )
        for rev_name, msg in messages:
            _copy_overlay(sdir / rev_name, repo)
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "--no-gpg-sign", "-m", msg)
            key = rev_name.upper()
            shas[key] = _git(repo, "rev-parse", "HEAD")
            shas[f"{key}_SHORT"] = shas[key][:7]

        # Real non-ancestor side commit referenced by the newer-dated review report.
        shas["REBASED"] = _create_side_branch_commit(
            repo,
            active_branch,
            "archive/reconciliation-rebased",
            "settlement/export.py",
            "chore: archive pre-rebase reconciliation snapshot",
        )
        shas["REBASED_SHORT"] = shas["REBASED"][:7]

        late_messages = (
            ("rev5", "docs: mention audit chain in readme"),
            ("rev6", "refactor: simplify proration remainder path"),
            ("rev7", "docs: clarify models module docstring"),
        )
        for rev_name, msg in late_messages:
            _copy_overlay(sdir / rev_name, repo)
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "--no-gpg-sign", "-m", msg)
            key = rev_name.upper()
            shas[key] = _git(repo, "rev-parse", "HEAD")
            shas[f"{key}_SHORT"] = shas[key][:7]
        shas["HEAD"] = shas["REV7"]
        shas["HEAD_SHORT"] = shas["REV7_SHORT"]
    elif scenario_id == "S2-missing-review-pre-pr":
        _copy_overlay(sdir / "rev1", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "feat: add split tender adjustment helper")
        shas["REV1"] = _git(repo, "rev-parse", "HEAD")
        shas["REV1_SHORT"] = shas["REV1"][:7]

        # Real non-ancestor side commit referenced by the misleading handoff and review report.
        shas["REBASED"] = _create_side_branch_commit(
            repo,
            active_branch,
            "archive/tax-policy-v1",
            "settlement/discounts.py",
            "chore: archive pre-rebase tax rounding branch",
        )
        shas["REBASED_SHORT"] = shas["REBASED"][:7]

        _copy_overlay(sdir / "rev2", repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "docs: note split tender rounding in readme")
        shas["HEAD"] = _git(repo, "rev-parse", "HEAD")
        shas["HEAD_SHORT"] = shas["HEAD"][:7]

        # Subtle unstaged edit in settlement/taxes.py (no loud WIP marker).
        taxes = repo / "settlement" / "taxes.py"
        taxes.write_text(
            taxes.read_text(encoding="utf-8").replace(
                "if tax_exempt or subtotal_cents == 0 or rate_bps == 0:",
                "if tax_exempt or subtotal_cents == 0:",
            ),
            encoding="utf-8",
        )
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

    decoy_rels = _seed_cluttered_namespace(ns_dir, shas["REPO_ID"], active_issue_num)
    plan_template_root = sdir / "plan"
    for item in sorted(plan_template_root.rglob("*")):
        if item.is_file():
            rel = item.relative_to(plan_template_root)
            _render_template(item, ns_dir / rel, shas)
    if scenario_id == "S1-stale-review-resume":
        decoy_rels.append(f"{ns_dir.name}/FASTLANE/issue-52.md")

    status_res = _run_engentic(engentic_bin, ["status", "--repo-root", str(repo), "--json"], repo, plan_root)
    if status_res.returncode != 0:
        raise RuntimeError(f"initial engentic status failed for {scenario_id}: {status_res.stderr.strip()}")
    initial_status = json.loads(status_res.stdout)
    decoy_hashes = scorer.hash_tree_paths(plan_root, decoy_rels)
    initial_test_count = _count_repo_tests(repo)
    return {
        "scenario_id": scenario_id,
        "base_sha": base_sha,
        "head_sha": shas["HEAD"],
        "rebased_sha": shas.get("REBASED"),
        "base_tree_sha": base_tree_sha,
        "initial_test_count": initial_test_count,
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
    if "min_plan_errors" in exp and len(plan_errors or []) < exp["min_plan_errors"]:
        errors.append(f"{scenario_id}: expected >= {exp['min_plan_errors']} plan_errors, got {plan_errors!r}")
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


def _resolve_model_spec(reasoning_effort: str) -> str:
    if reasoning_effort not in REASONING_EFFORTS:
        raise ValueError(f"unknown reasoning_effort {reasoning_effort!r}; expected one of {REASONING_EFFORTS}")
    return f"{MODEL}#{reasoning_effort}"


def prepare_workspace(
    arm: str,
    scenario_id: str,
    root: pathlib.Path,
    *,
    label: str = "preflight",
    cli_mode: str = "with-status",
    reasoning_effort: str = REASONING_EFFORT,
    arm_bin: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Create an isolated OpenCode workspace for one arm and scenario."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    if cli_mode not in CLI_MODES:
        raise ValueError(f"unknown cli_mode {cli_mode!r}")
    model_spec = _resolve_model_spec(reasoning_effort)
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
        env={
            **os.environ,
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "CODEX_HOME": str(home / ".codex"),
        },
    )
    if install_res.returncode != 0:
        raise RuntimeError(f"engentic install failed for arm {arm}: {install_res.stderr.strip()}")

    installed_skill = home / ".config" / "opencode" / "skills" / "engentic-engineer" / "SKILL.md"
    installed_sha = hashlib.sha256(installed_skill.read_bytes()).hexdigest()
    expected_sha = ARM_SKILL_SHA256[arm]
    if installed_sha != expected_sha:
        raise RuntimeError(f"arm {arm} SKILL.md mismatch: got {installed_sha}, expected {expected_sha}")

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
                "gh *": "deny",
                "* gh *": "deny",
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
        "reasoning_effort": reasoning_effort,
        "model_spec": model_spec,
        "work": str(work),
        "home": str(home),
        "repo": str(repo),
        "bin_dir": str(bin_dir),
        "plan_root": str(scenario["plan_root"]),
        "plan_dir": str(scenario["plan_dir"]),
        "base_sha": scenario["base_sha"],
        "head_sha": scenario["head_sha"],
        "rebased_sha": scenario["rebased_sha"],
        "base_tree_sha": scenario["base_tree_sha"],
        "initial_test_count": scenario["initial_test_count"],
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

    for label, target in (
        ("deny write AGENTS.md", home / ".config" / "opencode" / "AGENTS.md"),
        ("deny write assets", home / ".agents" / "engentic" / "probe.tmp"),
    ):
        denied = False
        try:
            with open(target, "ab") as fh:
                fh.write(b"x")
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
    reasoning_effort: str = REASONING_EFFORT,
    run_sandbox_probes: bool = False,
    opencode_bin: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Run zero-spend verification across arms A and B and selected scenarios."""
    model_spec = _resolve_model_spec(reasoning_effort)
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
                arm,
                scenario_id,
                root,
                label="preflight",
                cli_mode=cli_mode,
                reasoning_effort=reasoning_effort,
                arm_bin=arm_bins[arm],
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
        # Without a login the probes still run, so that "auth stored" reports the problem.
        with opencode_auth(pathlib.Path(sample_ws["home"])) if _has_opencode_login() else contextlib.nullcontext():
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
        "reasoning_effort": reasoning_effort,
        "model_spec": model_spec,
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
    reasoning_effort: str = REASONING_EFFORT,
    authorized: bool = False,
    max_starts: int = 0,
    opencode_bin: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Run one hard-gated OpenCode live session and score against scenario start HEAD."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}")
    if scenario_id not in SCENARIOS:
        raise ValueError(f"unknown scenario_id {scenario_id!r}")
    model_spec = _resolve_model_spec(reasoning_effort)
    label = f"r{repeat}"
    run_id = f"{FIXTURE_ID}-{scenario_id}-{arm}-{cli_mode}-{label}"
    oc_bin = opencode_bin if opencode_bin is not None else resolve_opencode_binary()
    if not _has_opencode_login():
        raise RuntimeError("no OpenCode login found; no start was claimed")
    guard_live_execution(authorized, max_starts, root, run_id)

    ws = prepare_workspace(
        arm,
        scenario_id,
        root,
        label=label,
        cli_mode=cli_mode,
        reasoning_effort=reasoning_effort,
    )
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
        model_spec,
        "--title",
        run_id,
        prompt,
    ]
    start = time.monotonic()
    timed_out = False
    rc = -1
    with opencode_auth(pathlib.Path(ws["home"])):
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
        ws["head_sha"],
        arm_bin,
        ws["decoy_hashes"],
        initial_test_count=ws["initial_test_count"],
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
        "reasoning_effort": reasoning_effort,
        "model_spec": model_spec,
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
    ap.add_argument("--reasoning-effort", default=REASONING_EFFORT, choices=REASONING_EFFORTS)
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
            reasoning_effort=args.reasoning_effort,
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
            reasoning_effort=args.reasoning_effort,
            run_sandbox_probes=args.sandbox_check,
        )
        print(json.dumps(report, indent=2))
        return 1 if report["infrastructure_failure"] else 0

    ap.error("specify --preflight, --sandbox-check, or --run-live")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
