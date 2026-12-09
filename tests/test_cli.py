import json
import pathlib
import subprocess
import tempfile
import unittest

from cli_test_support import REPO, run_cli as _run


class TestCli(unittest.TestCase):
    def test_version_prints_version_line(self) -> None:
        expected = (REPO / "VERSION").read_text(encoding="utf-8").strip()
        p = _run("--version")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), expected)
        self.assertEqual(p.stderr, "")

    def test_help_lists_subcommands(self) -> None:
        p = _run("--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        for name in ("install", "uninstall", "rollback", "doctor", "audit", "validate", "init"):
            self.assertIn(name, p.stdout)

    def test_subcommand_help_is_delegated(self) -> None:
        p = _run("install", "--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--apply", p.stdout)
        self.assertIn("--link-bin", p.stdout)

    def test_unknown_subcommand_exits_two(self) -> None:
        p = _run("bogus")
        self.assertEqual(p.returncode, 2)
        self.assertRegex(p.stderr, r"invalid choice|unknown command")
        self.assertIn("bogus", p.stderr)

    def test_init_help(self) -> None:
        p = _run("init", "--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--root", p.stdout)
        self.assertIn("--apply", p.stdout)

    def test_init_preserves_json_stdout_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p_ok = _run("init", "--root", td)
            self.assertEqual(p_ok.returncode, 0, p_ok.stderr)
            payload = json.loads(p_ok.stdout)
            self.assertEqual(payload["schema_version"], 1)

            bad_proposal = pathlib.Path(td) / "bad.json"
            bad_proposal.write_text("", encoding="utf-8")
            p_err = _run("init", "--root", td, "--apply", str(bad_proposal))
            self.assertEqual(p_err.returncode, 1)
            refusal = json.loads(p_err.stdout)
            self.assertEqual(refusal["status"], "refused")
            self.assertTrue(refusal["reason"])

    def test_init_prepare_accepts_enriched_no_overlay_proposal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "repo"
            root.mkdir()
            original = _run("init", "--root", str(root))
            self.assertEqual(original.returncode, 0, original.stderr)
            self.assertEqual(json.loads(original.stdout)["status"], "no-overlay-needed")
            proposal = base / "original.json"
            proposal.write_text(original.stdout, encoding="utf-8")
            overlay = base / "overlay.md"
            overlay.write_text("## Verification\n\n- Gate: make check\n", encoding="utf-8")
            prepared = _run("init", "--root", str(root), "--prepare", str(proposal), "--overlay-file", str(overlay))
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            result = json.loads(prepared.stdout)
            self.assertEqual(result["status"], "proposed")
            proposal.write_text(prepared.stdout, encoding="utf-8")
            applied = _run("init", "--root", str(root), "--apply", str(proposal))
            self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
            self.assertEqual((root / ".agents/workflow.md").read_bytes(), overlay.read_bytes())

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
