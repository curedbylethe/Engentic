"""Public-CLI parity cases for `agent-kit review dispatch`.

These cases drive the Go binary through run_cli with a fake `cmux`
executable on PATH. There is no Python baseline for this command.
"""

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli

REPO = pathlib.Path(__file__).resolve().parent.parent

if not os.environ.get("AGENT_KIT_BIN"):
    raise unittest.SkipTest(
        "AGENT_KIT_BIN is not set; build the Go CLI first (go build ./cmd/agent-kit)"
    )
_resolved = shutil.which(os.environ["AGENT_KIT_BIN"])
if _resolved:
    os.environ["AGENT_KIT_BIN"] = _resolved


def _git(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    )


def _init_repo_with_commits(repo: pathlib.Path) -> tuple[str, str]:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    (repo / "app.py").write_text("VALUE = 'commit-a'\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "commit A")
    sha_a = _git(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / "app.py").write_text("VALUE = 'commit-b'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-q", "-m", "commit B")
    sha_b = _git(repo, "rev-parse", "HEAD").stdout.strip()
    return sha_a, sha_b


def _write_fake_cmux(bindir: pathlib.Path, log: pathlib.Path) -> None:
    bindir.mkdir(parents=True, exist_ok=True)
    (bindir / "cmux").write_text(
        '#!/bin/sh\n'
        'printf \'%s\\n\' "$@" >> "$CMUX_ARGV_LOG"\n'
        'printf \'%s\' "${CMUX_STDOUT:-}"\n'
        'printf \'%s\' "${CMUX_STDERR:-}" >&2\n'
        'exit "${CMUX_EXIT:-0}"\n',
        encoding="utf-8",
    )
    (bindir / "cmux").chmod(0o755)


def _cli_env(log: pathlib.Path, bindir: pathlib.Path, **overrides: str) -> dict:
    env = dict(os.environ)
    env["PATH"] = str(bindir) + os.pathsep + env["PATH"]
    env["CMUX_ARGV_LOG"] = str(log)
    env.update(overrides)
    return env


def _dispatch(*args: str, env: dict, cwd: pathlib.Path | None = None):
    return run_cli("review", "dispatch", *args, env=env, cwd=cwd)


def _registry_entries(repo: pathlib.Path) -> list:
    common = _git(repo, "rev-parse", "--git-common-dir").stdout.strip()
    path = repo / common / "agent-kit-review-worktrees.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


class TestCmuxAdapter(unittest.TestCase):
    def test_pinned_review_of_commit_a_isolates_from_implementer_b_and_dirty_tree(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo = root / "repo"
            sha_a, sha_b = _init_repo_with_commits(repo)
            # Dirty the implementer's checkout at commit B
            (repo / "app.py").write_text("VALUE = 'dirty-uncommitted'\n", encoding="utf-8")
            (repo / "untracked_secret.txt").write_text("do not leak\n", encoding="utf-8")

            bindir, log = root / "fakebin", root / "argv.log"
            _write_fake_cmux(bindir, log)
            env = _cli_env(log, bindir, CMUX_STDOUT="workspace-1\n")

            # Dry-run creates NO worktree and resolves full SHA A
            dry = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a[:10],
                "--handoff", "HANDOFF.md", "--reviewer-cmd", "claude", env=env,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            plan = json.loads(dry.stdout)
            self.assertEqual(plan["mode"], "dry-run")
            self.assertEqual(plan["resolved_sha"], sha_a)
            self.assertFalse(plan["authorizes_merge"])
            self.assertFalse(pathlib.Path(plan["review_worktree"]).exists())
            self.assertFalse((repo / ".worktrees").exists())
            self.assertIn(sha_a, plan["handoff_message"])

            # Execute with fake cmux creates detached clean worktree at commit A
            exe = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a[:10],
                "--handoff", "HANDOFF.md", "--reviewer-cmd", "opencode",
                "--execute", env=env,
            )
            self.assertEqual(exe.returncode, 0, exe.stderr)
            res = json.loads(exe.stdout)
            self.assertEqual(res["mode"], "executed")
            self.assertEqual(res["stdout"], "workspace-1")
            wt = pathlib.Path(res["review_worktree"])
            self.assertTrue(wt.is_dir())
            self.assertEqual(res["verified_checkout"]["head_sha"], sha_a)
            self.assertTrue(res["verified_checkout"]["clean"])
            self.assertEqual((wt / "app.py").read_text(encoding="utf-8"), "VALUE = 'commit-a'\n")
            self.assertFalse((wt / "untracked_secret.txt").exists())
            argv = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(argv[0], "new-workspace")
            self.assertEqual(argv[argv.index("--cwd") + 1], str(wt))
            launch_cmd = argv[argv.index("--command") + 1]
            self.assertIn("--prompt", launch_cmd)
            self.assertIn(sha_a, launch_cmd)

            # Implementer repo is still at commit B with dirty changes intact
            self.assertEqual(_git(repo, "rev-parse", "HEAD").stdout.strip(), sha_b)
            self.assertEqual((repo / "app.py").read_text(encoding="utf-8"), "VALUE = 'dirty-uncommitted'\n")

            # Cleanup refuses a user-owned worktree
            user_wt = root / "user-wt"
            _git(repo, "worktree", "add", "--detach", str(user_wt), sha_a)
            refused = _dispatch("--repo", str(repo), "--cleanup-worktree", str(user_wt), env=env)
            self.assertEqual(refused.returncode, 1, refused.stderr)
            self.assertTrue(refused.stderr.startswith("ERROR:"))
            self.assertTrue(user_wt.is_dir())

            # A dirty managed worktree is skipped, then removed once clean
            (wt / "dirty.tmp").write_text("keep\n", encoding="utf-8")
            dirty_clean = _dispatch("--repo", str(repo), "--cleanup-all", env=env)
            skipped = json.loads(dirty_clean.stdout)
            self.assertEqual(dirty_clean.returncode, 1, dirty_clean.stderr)
            self.assertEqual(skipped["removed"], [])
            self.assertEqual(len(skipped["skipped_dirty"]), 1)
            self.assertNotIn("mode", skipped)
            self.assertTrue(wt.is_dir())

            (wt / "dirty.tmp").unlink()
            clean_res = _dispatch("--repo", str(repo), "--cleanup-all", env=env)
            cleaned = json.loads(clean_res.stdout)
            self.assertEqual(clean_res.returncode, 0, clean_res.stderr)
            self.assertEqual(len(cleaned["removed"]), 1)
            self.assertEqual(cleaned["skipped_dirty"], [])
            self.assertEqual(cleaned["remaining"], [])
            self.assertFalse(wt.exists())
            self.assertTrue(user_wt.is_dir())

    def test_rejects_invalid_commit_unrelated_repo_and_unverified_surfaces(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo, other = root / "repo-a", root / "repo-b"
            sha_a, sha_b = _init_repo_with_commits(repo)
            other_sha, _ = _init_repo_with_commits(other)
            bindir, log = root / "fakebin", root / "argv.log"
            _write_fake_cmux(bindir, log)
            env = _cli_env(log, bindir)

            # Invalid commit SHA fails
            bad = _dispatch("--repo", str(repo), "--head-sha", "deadbeef" * 5, env=env)
            self.assertEqual(bad.returncode, 1, bad.stderr)
            self.assertTrue(bad.stderr.startswith("ERROR:"), bad.stderr)

            # Existing surface without --surface-cwd fails
            no_cwd = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a,
                "--reviewer-cmd", "codex", "--target-surface", "surface:2", env=env,
            )
            self.assertEqual(no_cwd.returncode, 1, no_cwd.stderr)
            self.assertTrue(no_cwd.stderr.startswith("ERROR:"), no_cwd.stderr)

            # Existing surface pointing at unrelated repo fails
            foreign = _dispatch(
                "--repo", str(repo), "--head-sha", other_sha,
                "--reviewer-cmd", "codex", "--target-surface", "surface:2",
                "--surface-cwd", str(other), env=env,
            )
            self.assertEqual(foreign.returncode, 1, foreign.stderr)
            self.assertTrue(foreign.stderr.startswith("ERROR:"), foreign.stderr)

            # Existing surface at wrong commit (sha_b instead of sha_a) fails
            wrong = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a,
                "--reviewer-cmd", "codex", "--target-surface", "surface:2",
                "--surface-cwd", str(repo), env=env,
            )
            self.assertEqual(wrong.returncode, 1, wrong.stderr)
            self.assertTrue(wrong.stderr.startswith("ERROR:"), wrong.stderr)

            # Clean surface checkout pinned to exact sha_a passes verification
            clean_wt = root / "clean-surface"
            _git(repo, "worktree", "add", "--detach", str(clean_wt), sha_a)
            ok_surface = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a,
                "--handoff", "HANDOFF.md", "--reviewer-cmd", "codex",
                "--target-surface", "surface:2", "--surface-cwd", str(clean_wt), env=env,
            )
            self.assertEqual(ok_surface.returncode, 0, ok_surface.stderr)
            surfaced = json.loads(ok_surface.stdout)
            self.assertEqual(surfaced["command"][:4], ["cmux", "agent", "message", "surface:2"])
            self.assertEqual(surfaced["verified_surface"]["head_sha"], sha_a)

            # Dirtying that surface checkout fails verification
            (clean_wt / "extra.txt").write_text("dirty\n", encoding="utf-8")
            dirty = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a,
                "--reviewer-cmd", "codex", "--target-surface", "surface:2",
                "--surface-cwd", str(clean_wt), env=env,
            )
            self.assertEqual(dirty.returncode, 1, dirty.stderr)
            self.assertTrue(dirty.stderr.startswith("ERROR:"), dirty.stderr)

            # Missing --head-sha without a cleanup flag is a usage error
            usage = _dispatch("--repo", str(repo), env=env)
            self.assertEqual(usage.returncode, 2, usage.stderr)

    def test_detect_worktree_state_on_temp_repo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r = pathlib.Path(td) / "repo"
            r.mkdir()
            _git(r, "init", "-q")
            _git(r, "config", "user.email", "test@example.invalid")
            _git(r, "config", "user.name", "Test")
            (r / "app.py").write_text("x\n", encoding="utf-8")
            _git(r, "add", ".")
            _git(r, "commit", "-q", "-m", "root")
            # Fresh repo: git dir and common dir agree (not a linked worktree),
            # no superproject (not a submodule).
            self.assertEqual(
                _git(r, "rev-parse", "--git-dir").stdout.strip(),
                _git(r, "rev-parse", "--git-common-dir").stdout.strip(),
            )
            self.assertEqual(_git(r, "rev-parse", "--show-superproject-working-tree").stdout.strip(), "")

            bindir, log = pathlib.Path(td) / "fakebin", pathlib.Path(td) / "argv.log"
            _write_fake_cmux(bindir, log)
            env = _cli_env(log, bindir)

            # Without an ignored .worktrees entry the default root is refused
            sha = _git(r, "rev-parse", "HEAD").stdout.strip()
            refused = _dispatch("--repo", str(r), "--head-sha", sha, env=env)
            self.assertEqual(refused.returncode, 1, refused.stderr)
            self.assertIn("not git-ignored", refused.stderr)

            # Ignoring .worktrees/ lets the dry run resolve
            (r / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
            ok_dry = _dispatch("--repo", str(r), "--head-sha", sha, env=env)
            self.assertEqual(ok_dry.returncode, 0, ok_dry.stderr)
            self.assertIn(sha, json.loads(ok_dry.stdout)["handoff_message"])

    def test_detached_worktree_dispatch_carries_review_plan_and_pr_context_and_validates_branch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo = root / "repo"
            sha_a, sha_b = _init_repo_with_commits(repo)
            _git(repo, "remote", "add", "origin", "git@github.com:curedbylethe/demo.git")
            _git(repo, "checkout", "-q", "-b", "fix/review-compat")
            # Create a sibling unrelated branch that diverges from sha_b
            _git(repo, "checkout", "-q", "-b", "feat/other", sha_a)
            (repo / "other.py").write_text("X = 1\n", encoding="utf-8")
            _git(repo, "add", "other.py")
            _git(repo, "commit", "-q", "-m", "other commit")
            _git(repo, "checkout", "-q", "fix/review-compat")

            bindir, log = root / "fakebin", root / "argv.log"
            _write_fake_cmux(bindir, log)
            env = _cli_env(log, bindir, CMUX_STDOUT="ok\n")

            # Auto-detects current branch when sha_a is an ancestor of current branch
            auto = _dispatch("--repo", str(repo), "--head-sha", sha_a, "--reviewer-cmd", "claude", env=env)
            self.assertEqual(auto.returncode, 0, auto.stderr)
            auto_plan = json.loads(auto.stdout)
            self.assertEqual(auto_plan["branch"], "fix/review-compat")
            self.assertIn("branch fix/review-compat", auto_plan["handoff_message"])
            self.assertIn("detached", auto_plan["handoff_message"].lower())

            # Explicit issue, PR, and branch are preserved in plan and prompt
            explicit = _dispatch(
                "--repo", str(repo), "--head-sha", sha_b,
                "--reviewer-cmd", "claude", "--issue", "#14", "--pr", "#14",
                "--branch", "fix/review-compat", env=env,
            )
            self.assertEqual(explicit.returncode, 0, explicit.stderr)
            plan = json.loads(explicit.stdout)
            self.assertEqual(plan["issue"], "#14")
            self.assertEqual(plan["pr"], "#14")
            self.assertEqual(plan["branch"], "fix/review-compat")
            self.assertIn("issue #14", plan["handoff_message"])
            self.assertIn("PR #14", plan["handoff_message"])
            self.assertIn("branch fix/review-compat", plan["handoff_message"])
            self.assertIn(sha_b, plan["handoff_message"])

            # Rejects explicit branch that does not contain target commit (sha_b is not in feat/other)
            unreachable = _dispatch(
                "--repo", str(repo), "--head-sha", sha_b,
                "--reviewer-cmd", "claude", "--branch", "feat/other", env=env,
            )
            self.assertEqual(unreachable.returncode, 1, unreachable.stderr)
            self.assertTrue(unreachable.stderr.startswith("ERROR:"), unreachable.stderr)

            # Rejects nonexistent explicit branch
            missing = _dispatch(
                "--repo", str(repo), "--head-sha", sha_b,
                "--reviewer-cmd", "claude", "--branch", "no-such-branch", env=env,
            )
            self.assertEqual(missing.returncode, 1, missing.stderr)
            self.assertTrue(missing.stderr.startswith("ERROR:"), missing.stderr)

            # Execute in detached worktree: git branch --show-current is empty, yet resolve-plan resolves plan
            plan_root = root / "plans"
            plan_dir = plan_root / "github.com" / "curedbylethe" / "demo" / "PR-14"
            plan_dir.mkdir(parents=True)
            (plan_dir / "README.md").write_text(
                "Repo: git@github.com:curedbylethe/demo.git\nIssue: #14\nPR: #14\n", encoding="utf-8"
            )
            (plan_dir / "BRANCH").write_text("fix/review-compat\n", encoding="utf-8")

            exe = _dispatch(
                "--repo", str(repo), "--head-sha", sha_b,
                "--reviewer-cmd", "claude", "--issue", "#14", "--pr", "#14",
                "--branch", "fix/review-compat", "--execute", env=env,
            )
            self.assertEqual(exe.returncode, 0, exe.stderr)
            res = json.loads(exe.stdout)
            self.assertEqual(res["mode"], "executed")
            wt = pathlib.Path(res["review_worktree"])
            cur_br = _git(wt, "branch", "--show-current").stdout.strip()
            self.assertEqual(cur_br, "")

            with self.subTest(cli="resolve-plan"):
                vw_res = run_cli(
                    "validate", "resolve-plan", "--plan-root", str(plan_root),
                    "--remote", "git@github.com:curedbylethe/demo.git",
                    "--branch", res["branch"], cwd=wt,
                )
                self.assertEqual(vw_res.returncode, 0, vw_res.stderr)
                self.assertIn(str(plan_dir), vw_res.stdout)

            # Cleanup after failed cmux launch removes freshly created worktree
            fail_env = _cli_env(log, bindir, CMUX_STDOUT="", CMUX_STDERR="cmux unavailable", CMUX_EXIT="1")
            failed = _dispatch(
                "--repo", str(repo), "--head-sha", sha_a,
                "--reviewer-cmd", "claude", "--execute", env=fail_env,
            )
            self.assertEqual(failed.returncode, 1, failed.stderr)
            self.assertTrue(failed.stderr.startswith("ERROR:"), failed.stderr)
            self.assertIn("cmux dispatch failed (exit 1)", failed.stderr)
            # Only the first successful worktree remains registered
            self.assertEqual(len(_registry_entries(repo)), 1)
            tidy = _dispatch("--repo", str(repo), "--cleanup-all", env=env)
            self.assertEqual(tidy.returncode, 0, tidy.stderr)


if __name__ == "__main__":
    unittest.main()
