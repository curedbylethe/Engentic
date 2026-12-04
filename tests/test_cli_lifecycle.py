"""CLI lifecycle parity: apply/reinstall/upgrade/collision/doctor/uninstall/rollback.

Every scenario runs in a temporary HOME. No test touches the real $HOME.
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "cli.py"
LAUNCHER = REPO / "bin" / "agent-kit"
START = "<!-- agent-kit:managed-rules:start -->"
END = "<!-- agent-kit:managed-rules:end -->"
VERSION = (REPO / "VERSION").read_text(encoding="utf-8").strip()


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


cli = _load("agent_kit_cli_lifecycle", "scripts/cli.py")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _launch(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(LAUNCHER), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _apply(home: pathlib.Path, *extra: str) -> dict:
    p = _run("install", "--apply", "--home", str(home), *extra)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class TestCliLifecycle(unittest.TestCase):
    def test_fresh_install_creates_managed_state_via_cli_and_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            p = _run("install", "--apply", "--home", str(home))
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["applied_files"], 3, data)
            self.assertGreater(data["created_symlinks"], 0, data)
            self.assertTrue(data["timestamp"])
            for rel in (
                ".claude/CLAUDE.md",
                ".codex/AGENTS.md",
                ".config/opencode/AGENTS.md",
                ".agents/agent-kit/contracts/WORKFLOW.md",
                ".agents/agent-kit-ownership.json",
            ):
                self.assertTrue((home / rel).is_file(), rel)
            for rel in (
                ".claude/skills/quick-task",
                ".agents/skills/quick-task",
                ".config/opencode/skills/quick-task",
            ):
                link = home / rel
                self.assertTrue(link.is_symlink(), rel)
                self.assertTrue((link / "SKILL.md").is_file(), rel)

            # Same lifecycle through the shell launcher, on a second isolated HOME
            home2 = root / "home2"
            launched = subprocess.run(
                [str(LAUNCHER), "install", "--apply", "--home", str(home2)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(launched.returncode, 0, launched.stderr)
            launched_data = json.loads(launched.stdout)
            self.assertTrue(launched_data["timestamp"])
            self.assertTrue((home2 / ".claude" / "CLAUDE.md").is_file())
            self.assertEqual(p.stderr, "")

    def test_reinstall_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            first = _apply(home)
            links_before = sorted(
                str(p) for p in home.rglob("*") if p.is_symlink() and "backups" not in p.parts
            )
            second = _apply(home)
            self.assertEqual(second["applied_files"], 0, second)
            self.assertEqual(second["created_symlinks"], 0, second)
            self.assertIsNone(second["timestamp"], second)
            links_after = sorted(
                str(p) for p in home.rglob("*") if p.is_symlink() and "backups" not in p.parts
            )
            self.assertEqual(links_after, links_before)
            doc = _run("doctor", "--home", str(home))
            self.assertEqual(doc.returncode, 0, doc.stdout)
            self.assertEqual(json.loads(doc.stdout)["status"], "ok")

    def test_upgrade_refreshes_managed_block_and_takes_backup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            first = _apply(home)
            ts1 = first["timestamp"]
            rule = home / ".claude" / "CLAUDE.md"
            original = rule.read_text(encoding="utf-8")
            start = original.index(START)
            end = original.index(END) + len(END)
            rule.write_text(original[:start] + START + "\n# stale managed content\n" + END + original[end:], encoding="utf-8")

            second = _apply(home)
            ts2 = second["timestamp"]
            self.assertTrue(ts2)
            self.assertNotEqual(ts2, ts1)
            refreshed = rule.read_text(encoding="utf-8")
            self.assertNotIn("# stale managed content", refreshed)
            self.assertEqual(refreshed.count(START), 1)
            self.assertEqual(refreshed.count(END), 1)

            backup_dir = home / ".agents" / "backups" / ts2
            self.assertTrue(backup_dir.is_dir())
            manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["operation"], "install")
            records = [r for r in manifest["files"] if r["target"] == str(rule)]
            self.assertEqual(len(records), 1, manifest)
            self.assertTrue(pathlib.Path(records[0]["backup_file"]).is_file())
            self.assertTrue((backup_dir / "files").is_dir())

    def test_collision_refuses_apply_and_link_bin_without_backup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)

            home = root / "managed"
            colliding = home / ".claude" / "skills" / "quick-task"
            colliding.mkdir(parents=True)
            (colliding / "SKILL.md").write_text("# foreign skill\n", encoding="utf-8")
            p = _run("install", "--apply", "--home", str(home))
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("ERROR:", p.stderr)
            self.assertIn("Refusing install due to non-owned target collisions", p.stderr)
            self.assertIn(str(colliding), p.stderr)
            self.assertEqual(p.stdout, "")
            self.assertFalse((home / ".agents" / "backups").exists())

            home2 = root / "bin"
            bin_link = home2 / ".local" / "bin" / "agent-kit"
            bin_link.parent.mkdir(parents=True)
            bin_link.write_text("#!/bin/sh\n", encoding="utf-8")
            p2 = _run("install", "--apply", "--link-bin", "--home", str(home2))
            self.assertNotEqual(p2.returncode, 0)
            self.assertIn("ERROR:", p2.stderr)
            self.assertIn(str(bin_link), p2.stderr)
            self.assertEqual(p2.stdout, "")
            self.assertFalse((home2 / ".agents" / "backups").exists())
            self.assertTrue(bin_link.is_file())

    def test_doctor_ok_on_good_install_and_fails_when_owned_link_removed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            _apply(home)
            good = _run("doctor", "--home", str(home))
            self.assertEqual(good.returncode, 0, good.stdout)
            self.assertEqual(json.loads(good.stdout)["status"], "ok")
            self.assertEqual(good.stderr, "")

            link = home / ".claude" / "skills" / "quick-task"
            self.assertTrue(link.is_symlink())
            link.unlink()
            broken = _run("doctor", "--home", str(home))
            self.assertNotEqual(broken.returncode, 0)
            data = json.loads(broken.stdout)
            self.assertEqual(data["status"], "fail", data)
            self.assertTrue(
                any(
                    c["severity"] == "FAIL"
                    and c["check"] == "managed-symlink"
                    and str(link) in c["detail"]
                    for c in data["checks"]
                ),
                data,
            )

    def test_selective_uninstall_removes_only_codex_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            _apply(home)
            p = _run("uninstall", "--home", str(home), "--only", "codex")
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertGreater(data["removed_files"], 0, data)
            self.assertFalse((home / ".codex" / "AGENTS.md").exists())
            self.assertFalse((home / ".agents" / "skills" / "quick-task").exists())

            self.assertIn(START, (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertIn(START, (home / ".config" / "opencode" / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertTrue((home / ".claude" / "skills" / "quick-task").is_symlink())
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts" / "WORKFLOW.md").is_file())

            other = _run("doctor", "--home", str(home), "--only", "claude-code")
            self.assertEqual(other.returncode, 0, other.stdout)
            self.assertEqual(json.loads(other.stdout)["status"], "ok")
            gone = _run("doctor", "--home", str(home), "--only", "codex")
            self.assertNotEqual(gone.returncode, 0)
            self.assertEqual(json.loads(gone.stdout)["status"], "fail")

    def test_rollback_restores_exact_prior_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            rule = home / ".claude" / "CLAUDE.md"
            rule.parent.mkdir(parents=True)
            prior = "# personal instructions\n"
            rule.write_text(prior, encoding="utf-8")

            applied = _apply(home)
            ts = applied["timestamp"]
            self.assertTrue(ts)
            self.assertIn(START, rule.read_text(encoding="utf-8"))
            link = home / ".claude" / "skills" / "quick-task"
            self.assertTrue(link.is_symlink())

            p = _run("rollback", ts, "--home", str(home))
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertGreater(data["restored_files"], 0, data)
            self.assertGreater(data["removed_created_symlinks"], 0, data)
            self.assertEqual(rule.read_text(encoding="utf-8"), prior)
            self.assertFalse(link.exists())
            self.assertFalse(link.is_symlink())
            doc = _run("doctor", "--home", str(home))
            self.assertNotEqual(doc.returncode, 0)
            self.assertEqual(json.loads(doc.stdout)["status"], "fail")

    def test_delegation_argv_parity_and_exit_code_passthrough(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = str(pathlib.Path(td) / "home")
            cases = [
                ("install", "install.py", [], ["--apply", "--home", home]),
                ("uninstall", "install.py", ["--uninstall"], ["--home", home, "--only", "codex"]),
                ("rollback", "install.py", ["--rollback"], ["20260101T000000_000000Z", "--home", home]),
                ("doctor", "install.py", ["--doctor"], ["--home", home]),
                ("audit", "audit-harness.py", [], ["--home", home, "--json"]),
                ("validate", "validate-workflow.py", [], ["check-skills", "skills/"]),
            ]
            for command, script, prefix, forwarded in cases:
                expected = [sys.executable, str(REPO / "scripts" / script), *prefix, *forwarded]
                with self.subTest(command=command):
                    with mock.patch.object(cli.subprocess, "run", return_value=subprocess.CompletedProcess(expected, 0)) as run:
                        self.assertEqual(cli.main([command, *forwarded]), 0)
                    run.assert_called_once_with(expected, check=False)
                    with mock.patch.object(cli.subprocess, "run", return_value=subprocess.CompletedProcess(expected, 7)):
                        self.assertEqual(cli.main([command, *forwarded]), 7)

    def test_launcher_link_bin_ownership_and_uninstall_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            bin_link = home / ".local" / "bin" / "agent-kit"
            bin_link.parent.mkdir(parents=True)
            bin_link.symlink_to(REPO / "bin" / "agent-kit")

            adopted = _launch("install", "--apply", "--link-bin", "--home", str(home))
            self.assertEqual(adopted.returncode, 0, adopted.stderr)
            self.assertIn(str(bin_link), json.loads(adopted.stdout)["preexisting_unmanaged_links"])
            ownership = json.loads(
                (home / ".agents" / "agent-kit-ownership.json").read_text(encoding="utf-8")
            )
            self.assertNotIn(str(bin_link), ownership["managed_symlinks"])

            uninstalled = _launch("uninstall", "--home", str(home))
            self.assertEqual(uninstalled.returncode, 0, uninstalled.stderr)
            self.assertTrue(bin_link.is_symlink())

            bin_link.unlink()
            installed = _launch("install", "--apply", "--link-bin", "--home", str(home))
            self.assertEqual(installed.returncode, 0, installed.stderr)

            wrapper = root / "wrapper"
            wrapper.write_text("#!/bin/sh\n", encoding="utf-8")
            bin_link.unlink()
            bin_link.symlink_to(wrapper)
            drifted = _launch("install", "--apply", "--link-bin", "--home", str(home))
            self.assertEqual(drifted.returncode, 0, drifted.stderr)
            self.assertIn(
                str(bin_link),
                [item["path"] for item in json.loads(drifted.stdout)["drifted_managed_links"]],
            )
            self.assertEqual(os.readlink(bin_link), str(wrapper))

            home2 = root / "home2"
            link2 = home2 / ".local" / "bin" / "agent-kit"
            self.assertEqual(
                _launch("install", "--apply", "--link-bin", "--home", str(home2)).returncode, 0
            )
            selective = _launch("uninstall", "--home", str(home2), "--only", "codex")
            self.assertEqual(selective.returncode, 0, selective.stderr)
            self.assertFalse((home2 / ".codex" / "AGENTS.md").exists())
            self.assertTrue(link2.is_symlink())
            for harness in ("claude-code", "opencode"):
                removed = _launch("uninstall", "--home", str(home2), "--only", harness)
                self.assertEqual(removed.returncode, 0, removed.stderr)
            self.assertFalse(link2.is_symlink())

    def test_streams_json_stdout_error_stderr_help_version_and_usage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = str(pathlib.Path(td) / "home")
            dry = _run("install", "--dry-run", "--home", home)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertEqual(json.loads(dry.stdout)["mode"], "dry-run")
            self.assertEqual(dry.stderr, "")

            bad = _run("rollback", "not-a-timestamp", "--home", home)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("ERROR:", bad.stderr)
            self.assertEqual(bad.stdout, "")

            h = _run("--help")
            self.assertEqual(h.returncode, 0, h.stderr)
            for name in ("install", "uninstall", "rollback", "doctor", "audit", "validate"):
                self.assertIn(name, h.stdout)
            self.assertEqual(h.stderr, "")

            v = _run("--version")
            self.assertEqual(v.returncode, 0, v.stderr)
            self.assertEqual(v.stdout.strip(), VERSION)
            self.assertEqual(v.stderr, "")

            unknown = _run("bogus")
            self.assertEqual(unknown.returncode, 2)
            self.assertIn("invalid choice", unknown.stderr)
            self.assertEqual(unknown.stdout, "")


if __name__ == "__main__":
    unittest.main()
