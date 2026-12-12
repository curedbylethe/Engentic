import json
import pathlib
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli as _run


class TestCli(unittest.TestCase):
    def test_init_end_to_end_propose_apply_and_refuse_second_apply(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "repo"
            root.mkdir()
            git = subprocess.run(
                ["git", "init", "-q"], cwd=root, capture_output=True, text=True, check=False
            )
            self.assertEqual(git.returncode, 0, git.stderr)
            remote = subprocess.run(
                ["git", "remote", "add", "origin", "https://github.com/acme/demo.git"],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(remote.returncode, 0, remote.stderr)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "demo"\n', encoding="utf-8"
            )
            (root / "Makefile").write_text("test:\n\tpytest\n", encoding="utf-8")

            propose = _run("init", "--root", str(root))
            self.assertEqual(propose.returncode, 0, propose.stderr)
            proposal = json.loads(propose.stdout)
            self.assertEqual(proposal["status"], "proposed")
            self.assertIsNotNone(proposal["overlay"]["text"])

            proposal_file = pathlib.Path(td) / "proposal.json"
            proposal_file.write_text(propose.stdout, encoding="utf-8")

            apply_first = _run("init", "--root", str(root), "--apply", str(proposal_file))
            self.assertEqual(apply_first.returncode, 0, apply_first.stderr)
            created = json.loads(apply_first.stdout)
            self.assertEqual(created["status"], "created")
            overlay_path = root / ".agents" / "workflow.md"
            self.assertTrue(overlay_path.is_file())
            self.assertEqual(overlay_path.read_text(encoding="utf-8"), proposal["overlay"]["text"])

            apply_second = _run("init", "--root", str(root), "--apply", str(proposal_file))
            self.assertEqual(apply_second.returncode, 1)
            refused = json.loads(apply_second.stdout)
            self.assertEqual(refused["status"], "refused")
            self.assertEqual(refused["reason"], "overlay-exists")


if __name__ == "__main__":
    unittest.main()
