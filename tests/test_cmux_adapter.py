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
        p1 = cmux_mod.build_dispatch_plan(REPO, "abcdef1234", None, "claude")
        self.assertEqual(p1["command"][:2], ["cmux", "new-workspace"])
        self.assertFalse(p1["authorizes_merge"])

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
