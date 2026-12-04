import importlib.util
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


cli = _load("agent_kit_cli", "scripts/cli.py")
CLI = REPO / "scripts" / "cli.py"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _argv(script: str, *extra: str) -> list[str]:
    return [sys.executable, str(REPO / "scripts" / script), *extra]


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

    def test_version_uses_version_at_script_repo_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            scripts = root / "scripts"
            scripts.mkdir()
            shutil.copy2(CLI, scripts / "cli.py")
            (scripts / "install.py").write_text("", encoding="utf-8")
            (root / "VERSION").write_text("9.8.7\n", encoding="utf-8")
            p = subprocess.run(
                [sys.executable, str(scripts / "cli.py"), "--version"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout.strip(), "9.8.7")

    def test_dispatch_argv_construction(self) -> None:
        cases = [
            (["install", "--apply", "--only", "codex", "--home", "/tmp/h"],
             _argv("install.py", "--apply", "--only", "codex", "--home", "/tmp/h")),
            (["uninstall", "--home", "/tmp/h"],
             _argv("install.py", "--uninstall", "--home", "/tmp/h")),
            (["rollback", "20240101", "--force"],
             _argv("install.py", "--rollback", "20240101", "--force")),
            (["doctor", "--home", "/tmp/h"],
             _argv("install.py", "--doctor", "--home", "/tmp/h")),
            (["audit", "--home", "/tmp/h", "--json"],
             _argv("audit-harness.py", "--home", "/tmp/h", "--json")),
            (["validate", "check-skills", "skills/"],
             _argv("validate-workflow.py", "check-skills", "skills/")),
            (["init", "--root", "/tmp/r", "--apply", "/tmp/p.json"],
             _argv("init-project.py", "--root", "/tmp/r", "--apply", "/tmp/p.json")),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                with mock.patch.object(cli.subprocess, "run", return_value=subprocess.CompletedProcess(expected, 0)) as run:
                    rc = cli.main(args)
                self.assertEqual(rc, 0)
                run.assert_called_once_with(expected, check=False)

    def test_delegated_nonzero_exit_code_passthrough(self) -> None:
        argv = _argv("audit-harness.py")
        with mock.patch.object(cli.subprocess, "run", return_value=subprocess.CompletedProcess(argv, 7)):
            self.assertEqual(cli.main(["audit"]), 7)

    def test_missing_install_script_is_precondition_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            scripts = pathlib.Path(td) / "scripts"
            scripts.mkdir()
            fake_cli = scripts / "cli.py"
            fake_cli.write_text("", encoding="utf-8")
            with mock.patch.object(cli, "__file__", str(fake_cli)):
                with mock.patch.object(cli.subprocess, "run") as run:
                    with mock.patch("sys.stderr") as err:
                        rc = cli.main(["doctor"])
        self.assertEqual(rc, 1)
        run.assert_not_called()
        self.assertTrue(
            any("cannot locate scripts/install.py" in call.args[0] for call in err.write.call_args_list)
        )

    def test_launcher_works_through_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            link = pathlib.Path(td) / "agent-kit"
            link.symlink_to(REPO / "bin" / "agent-kit")
            p = subprocess.run(
                [str(link), "--version"], capture_output=True, text=True, check=False
            )
        self.assertEqual(p.returncode, 0, p.stderr)
        expected = (REPO / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(p.stdout.strip(), expected)

    def test_launcher_reports_missing_cli_and_unreadable_version(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            checkout = pathlib.Path(td) / "checkout"
            launcher = checkout / "bin" / "agent-kit"
            scripts = checkout / "scripts"
            launcher.parent.mkdir(parents=True)
            scripts.mkdir()
            shutil.copy2(REPO / "bin" / "agent-kit", launcher)

            p = subprocess.run([str(launcher), "--version"], capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(p.stdout, "")
            self.assertIn("scripts/cli.py", p.stderr)

            shutil.copy2(CLI, scripts / "cli.py")
            (scripts / "install.py").touch()
            (checkout / "VERSION").mkdir()
            p = subprocess.run([str(launcher), "--version"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 1)
            self.assertEqual(p.stdout, "")
            self.assertIn("agent-kit: cannot read VERSION at repo root", p.stderr)

    def test_launcher_link_fails_after_checkout_moves_and_can_be_relinked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            checkout = root / "checkout"
            for name in ("bin/agent-kit", "scripts/cli.py", "scripts/install.py", "VERSION"):
                destination = checkout / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / name, destination)
            link = root / "agent-kit"
            link.symlink_to(checkout / "bin" / "agent-kit")
            moved = checkout.rename(root / "moved")

            with self.assertRaises(FileNotFoundError):
                subprocess.run([str(link), "--version"], capture_output=True, text=True)

            link.unlink()
            link.symlink_to(moved / "bin" / "agent-kit")
            p = subprocess.run([str(link), "--version"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout.strip(), (moved / "VERSION").read_text().strip())

    def test_unknown_subcommand_exits_two(self) -> None:
        p = _run("bogus")
        self.assertEqual(p.returncode, 2)
        self.assertIn("invalid choice", p.stderr)

    def test_init_delegate_entry_and_help(self) -> None:
        self.assertEqual(cli.DELEGATES.get("init"), ("init-project.py", []))
        p = _run("init", "--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--root", p.stdout)
        self.assertIn("--apply", p.stdout)

    def test_init_delegation_preserves_json_stdout_and_exit_codes(self) -> None:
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

    def test_init_prepare_delegates_enriched_no_overlay_proposal(self) -> None:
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

            apply_first = subprocess.run(
                [str(REPO / "bin" / "agent-kit"), "init", "--root", str(root), "--apply", str(proposal_file)],
                capture_output=True,
                text=True,
                check=False,
            )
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
