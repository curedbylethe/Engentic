import importlib.util
import pathlib
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


cmux_mod = _load("dispatch_review", "adapters/cmux/dispatch-review.py")


def _init_repo_with_commits(repo: pathlib.Path) -> tuple[str, str]:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    (repo / "app.py").write_text("VALUE = 'commit-a'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "commit A"], cwd=repo, check=True)
    sha_a = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

    (repo / "app.py").write_text("VALUE = 'commit-b'\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "commit B"], cwd=repo, check=True)
    sha_b = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    return sha_a, sha_b


class TestCmuxAdapter(unittest.TestCase):
    def test_pinned_review_of_commit_a_isolates_from_implementer_b_and_dirty_tree(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "repo"
            sha_a, sha_b = _init_repo_with_commits(repo)
            # Dirty the implementer's checkout at commit B
            (repo / "app.py").write_text("VALUE = 'dirty-uncommitted'\n", encoding="utf-8")
            (repo / "untracked_secret.txt").write_text("do not leak\n", encoding="utf-8")

            # Dry-run creates NO worktree and resolves full SHA A
            plan = cmux_mod.build_dispatch_plan(repo, sha_a[:10], pathlib.Path("HANDOFF.md"), "claude")
            self.assertEqual(plan["resolved_sha"], sha_a)
            self.assertFalse(plan["authorizes_merge"])
            self.assertFalse(pathlib.Path(plan["review_worktree"]).exists())
            self.assertFalse((repo / ".worktrees").exists())
            self.assertIn(sha_a, plan["handoff_message"])

            # Execute with mocked cmux creates detached clean worktree at commit A
            captured: list[list[str]] = []

            def fake_cmux(cmd, capture_output=True, text=True):
                captured.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="workspace-1\n", stderr="")

            res = cmux_mod.execute_dispatch(
                repo,
                sha_a[:10],
                pathlib.Path("HANDOFF.md"),
                "opencode",
                cmux_runner=fake_cmux,
                check_cmux_binary=False,
            )
            wt = pathlib.Path(res["review_worktree"])
            self.assertTrue(wt.is_dir())
            self.assertEqual(res["verified_checkout"]["head_sha"], sha_a)
            self.assertTrue(res["verified_checkout"]["clean"])
            self.assertEqual((wt / "app.py").read_text(encoding="utf-8"), "VALUE = 'commit-a'\n")
            self.assertFalse((wt / "untracked_secret.txt").exists())
            self.assertEqual(captured[0][:2], ["cmux", "new-workspace"])
            self.assertEqual(captured[0][captured[0].index("--cwd") + 1], str(wt))
            launch_cmd = captured[0][captured[0].index("--command") + 1]
            self.assertIn("--prompt", launch_cmd)
            self.assertIn(sha_a, launch_cmd)

            # Implementer repo is still at commit B with dirty changes intact
            self.assertEqual(
                subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip(),
                sha_b,
            )
            self.assertEqual((repo / "app.py").read_text(encoding="utf-8"), "VALUE = 'dirty-uncommitted'\n")

            # Cleanup refuses dirty managed worktree and user-owned worktree
            user_wt = pathlib.Path(td) / "user-wt"
            subprocess.run(["git", "worktree", "add", "--detach", str(user_wt), sha_a], cwd=repo, capture_output=True, check=True)
            with self.assertRaises(ValueError):
                cmux_mod.cleanup_managed_worktrees(repo, target_path=user_wt)
            self.assertTrue(user_wt.is_dir())

            (wt / "dirty.tmp").write_text("keep\n", encoding="utf-8")
            dirty_clean = cmux_mod.cleanup_managed_worktrees(repo, cleanup_all=True)
            self.assertEqual(dirty_clean["removed"], [])
            self.assertEqual(len(dirty_clean["skipped_dirty"]), 1)
            self.assertTrue(wt.is_dir())

            # Removing the dirty file allows clean managed worktree removal; user_wt untouched
            (wt / "dirty.tmp").unlink()
            clean_res = cmux_mod.cleanup_managed_worktrees(repo, cleanup_all=True)
            self.assertEqual(len(clean_res["removed"]), 1)
            self.assertFalse(wt.exists())
            self.assertTrue(user_wt.is_dir())

    def test_rejects_invalid_commit_unrelated_repo_and_unverified_surfaces(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo = root / "repo-a"
            other = root / "repo-b"
            sha_a, sha_b = _init_repo_with_commits(repo)
            other_sha, _ = _init_repo_with_commits(other)

            # Invalid commit SHA fails
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(repo, "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef", None, "claude")

            # Existing surface without --surface-cwd fails
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(repo, sha_a, None, "codex", target_surface="surface:2")

            # Existing surface pointing at unrelated repo fails
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(
                    repo,
                    other_sha,
                    None,
                    "codex",
                    target_surface="surface:2",
                    surface_cwd=other,
                )

            # Existing surface at wrong commit (sha_b instead of sha_a) fails
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(
                    repo,
                    sha_a,
                    None,
                    "codex",
                    target_surface="surface:2",
                    surface_cwd=repo,
                )

            # Clean surface checkout pinned to exact sha_a passes verification
            clean_wt = root / "clean-surface"
            subprocess.run(["git", "worktree", "add", "--detach", str(clean_wt), sha_a], cwd=repo, capture_output=True, check=True)
            p2 = cmux_mod.build_dispatch_plan(
                repo,
                sha_a,
                pathlib.Path("HANDOFF.md"),
                "codex",
                target_surface="surface:2",
                surface_cwd=clean_wt,
            )
            self.assertEqual(p2["command"][:4], ["cmux", "agent", "message", "surface:2"])
            self.assertEqual(p2["verified_surface"]["head_sha"], sha_a)

            # Dirtying that surface checkout fails verification
            (clean_wt / "extra.txt").write_text("dirty\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(
                    repo,
                    sha_a,
                    None,
                    "codex",
                    target_surface="surface:2",
                    surface_cwd=clean_wt,
                )

    def test_detect_worktree_state_on_temp_repo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r = pathlib.Path(td) / "repo"
            r.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=r, check=True)
            (r / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
            st = cmux_mod.detect_worktree_state(r)
            self.assertFalse(st["in_linked_worktree"])
            self.assertFalse(st["is_submodule"])
            self.assertTrue(st["dot_worktrees_ignored"])

    def test_detached_worktree_dispatch_carries_review_plan_and_pr_context_and_validates_branch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo = root / "repo"
            sha_a, sha_b = _init_repo_with_commits(repo)
            subprocess.run(["git", "remote", "add", "origin", "git@github.com:curedbylethe/demo.git"], cwd=repo, check=True)
            subprocess.run(["git", "checkout", "-q", "-b", "fix/review-compat"], cwd=repo, check=True)
            # Create a sibling unrelated branch that diverges from sha_b
            subprocess.run(["git", "checkout", "-q", "-b", "feat/other", sha_a], cwd=repo, check=True)
            (repo / "other.py").write_text("X = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "other.py"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "other commit"], cwd=repo, check=True)
            subprocess.run(["git", "checkout", "-q", "fix/review-compat"], cwd=repo, check=True)

            # Auto-detects current branch when sha_a is an ancestor of current branch
            auto_plan = cmux_mod.build_dispatch_plan(repo, sha_a, None, "claude")
            self.assertEqual(auto_plan["branch"], "fix/review-compat")
            self.assertIn("branch fix/review-compat", auto_plan["handoff_message"])
            self.assertIn("detached", auto_plan["handoff_message"].lower())

            # Explicit issue, PR, and branch are preserved in plan and prompt
            plan = cmux_mod.build_dispatch_plan(
                repo,
                sha_b,
                None,
                "claude",
                issue="#14",
                pr="#14",
                branch="fix/review-compat",
            )
            self.assertEqual(plan["issue"], "#14")
            self.assertEqual(plan["pr"], "#14")
            self.assertEqual(plan["branch"], "fix/review-compat")
            self.assertIn("issue #14", plan["handoff_message"])
            self.assertIn("PR #14", plan["handoff_message"])
            self.assertIn("branch fix/review-compat", plan["handoff_message"])
            self.assertIn(sha_b, plan["handoff_message"])

            # Rejects explicit branch that does not contain target commit (sha_b is not in feat/other)
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(repo, sha_b, None, "claude", branch="feat/other")

            # Rejects nonexistent explicit branch
            with self.assertRaises(ValueError):
                cmux_mod.build_dispatch_plan(repo, sha_b, None, "claude", branch="no-such-branch")

            # Execute in detached worktree: git branch --show-current is empty, yet resolve-plan --branch resolves plan
            plan_root = root / "plans"
            plan_dir = plan_root / "github.com" / "curedbylethe" / "demo" / "PR-14"
            plan_dir.mkdir(parents=True)
            (plan_dir / "README.md").write_text("Repo: git@github.com:curedbylethe/demo.git\nIssue: #14\nPR: #14\n", encoding="utf-8")
            (plan_dir / "BRANCH").write_text("fix/review-compat\n", encoding="utf-8")

            def fake_cmux(cmd, capture_output=True, text=True):
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

            res = cmux_mod.execute_dispatch(
                repo,
                sha_b,
                None,
                "claude",
                issue="#14",
                pr="#14",
                branch="fix/review-compat",
                cmux_runner=fake_cmux,
                check_cmux_binary=False,
            )
            wt = pathlib.Path(res["review_worktree"])
            cur_br = subprocess.run(["git", "branch", "--show-current"], cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(cur_br, "")

            # Running validate-workflow.py resolve-plan from the detached worktree using dispatched branch succeeds
            vw_res = subprocess.run(
                [
                    "python3",
                    str(REPO / "scripts" / "validate-workflow.py"),
                    "resolve-plan",
                    "--plan-root",
                    str(plan_root),
                    "--remote",
                    "git@github.com:curedbylethe/demo.git",
                    "--branch",
                    res["branch"],
                ],
                cwd=wt,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(vw_res.returncode, 0, vw_res.stderr)
            self.assertIn(str(plan_dir), vw_res.stdout)

            # Cleanup after failed cmux launch removes freshly created worktree
            def failing_cmux(cmd, capture_output=True, text=True):
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="cmux unavailable")

            with self.assertRaises(RuntimeError):
                cmux_mod.execute_dispatch(
                    repo,
                    sha_a,
                    None,
                    "claude",
                    cmux_runner=failing_cmux,
                    check_cmux_binary=False,
                )
            # Only the first successful worktree remains registered
            common_dir = cmux_mod._resolve_git_dir(repo, "--git-common-dir")
            self.assertEqual(len(cmux_mod.load_managed_worktrees(common_dir)), 1)
            cmux_mod.cleanup_managed_worktrees(repo, cleanup_all=True)


if __name__ == "__main__":
    unittest.main()
