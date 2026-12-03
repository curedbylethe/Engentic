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


class TestCmuxAdapter(unittest.TestCase):
    def test_dispatch_plan_new_workspace_and_surface_message(self) -> None:
        p1 = cmux_mod.build_dispatch_plan(REPO, "abcdef1234", pathlib.Path("HANDOFF.md"), "claude")
        self.assertEqual(p1["command"][:2], ["cmux", "new-workspace"])
        self.assertFalse(p1["authorizes_merge"])
        cmd_idx = p1["command"].index("--command")
        launch_cmd = p1["command"][cmd_idx + 1]
        self.assertTrue(launch_cmd.startswith("claude "))
        self.assertIn("abcdef1234", launch_cmd)
        self.assertIn("HANDOFF.md", launch_cmd)
        self.assertIn("/review-plan", launch_cmd)

        p_oc = cmux_mod.build_dispatch_plan(REPO, "abcdef1234", None, "opencode")
        oc_launch = p_oc["command"][p_oc["command"].index("--command") + 1]
        self.assertIn("--prompt", oc_launch)
        self.assertIn("abcdef1234", oc_launch)

        p2 = cmux_mod.build_dispatch_plan(REPO, "abcdef1234", pathlib.Path("HANDOFF.md"), "codex", target_surface="surface:2")
        self.assertEqual(p2["command"][:4], ["cmux", "agent", "message", "surface:2"])
        self.assertIn("HANDOFF.md", p2["handoff_message"])

    def test_detect_worktree_state_on_temp_repo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r = pathlib.Path(td) / "repo"
            r.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=r, check=True)
            (r / ".gitignore").write_text(".worktrees/\n")
            st = cmux_mod.detect_worktree_state(r)
            self.assertFalse(st["in_linked_worktree"])
            self.assertFalse(st["is_submodule"])
            self.assertTrue(st["dot_worktrees_ignored"])


if __name__ == "__main__":
    unittest.main()
