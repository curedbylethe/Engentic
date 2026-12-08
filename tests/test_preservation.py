import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest

from cli_test_support import run_installer


REPO = pathlib.Path(__file__).resolve().parent.parent
START = b"<!-- agent-kit:managed-rules:start -->"
END = b"<!-- agent-kit:managed-rules:end -->"


class TestPreservation(unittest.TestCase):
    def run_rules(self, home, *args, command=(str(REPO / "install.sh"),)):
        arguments = ("--home", str(home), "--only", "codex", *args)
        if command == (str(REPO / "install.sh"),):
            result = run_installer(*arguments)
        else:
            result = subprocess.run(
                [*command, *arguments],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_crlf_rules_survive_apply_and_rollback(self) -> None:
        for command in ((str(REPO / "install.sh"),), (sys.executable, str(REPO / "scripts/sync-adapters.py"))):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as td:
                home = pathlib.Path(td)
                rule = home / ".codex/AGENTS.md"
                rule.parent.mkdir()
                original = b"# Personal instructions\r\n\r\nKeep this text.  \r\n\r\n\r\n"
                rule.write_bytes(original)

                preview = self.run_rules(home, "--dry-run", command=command)
                self.assertEqual(preview["writes"][0]["before_sha256"], hashlib.sha256(original).hexdigest())
                self.assertEqual(rule.read_bytes(), original)
                applied = self.run_rules(home, "--apply", command=command)
                installed = rule.read_bytes()
                self.assertTrue(installed.startswith(original))
                self.assertIn(START + b"\r\n", installed)
                self.assertNotIn(b"\n", installed.replace(b"\r\n", b""))
                self.assertIsNone(self.run_rules(home, "--apply", command=command)["timestamp"])
                removed = self.run_rules(home, "--uninstall", command=command)
                self.assertEqual(rule.read_bytes(), original.rstrip(b"\r\n") + b"\r\n")
                self.run_rules(home, "--rollback", removed["timestamp"], command=command)
                self.assertEqual(rule.read_bytes(), installed)
                self.run_rules(home, "--rollback", applied["timestamp"], command=command)
                self.assertEqual(rule.read_bytes(), original)

    def test_crlf_rules_survive_middle_block_uninstall_and_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            rule = home / ".codex/AGENTS.md"
            rule.parent.mkdir()
            before = b"# Personal instructions\r\n\r\n\r\n"
            after = b"\r\n\r\nKeep this paragraph.  \r\n"
            legacy = before + START + b"\r\n# Old managed rules\r\n" + END + b"\r\n" + after
            rule.write_bytes(legacy)

            removed = self.run_rules(home, "--uninstall")
            self.assertEqual(rule.read_bytes(), before + after)
            self.run_rules(home, "--rollback", removed["timestamp"])
            self.assertEqual(rule.read_bytes(), legacy)

            self.run_rules(home, "--apply")
            installed = rule.read_bytes()
            self.assertTrue(installed.startswith(before + START + b"\r\n"))
            self.assertTrue(installed.endswith(END + b"\r\n" + after))
            self.assertNotIn(b"# Old managed rules", installed)
            self.assertEqual(self.run_rules(home, "--doctor")["status"], "ok")
            self.run_rules(home, "--uninstall")
            self.assertEqual(rule.read_bytes(), before + after)

    def test_uninstall_preserves_whitespace_based_on_rule_file_ownership(self) -> None:
        for original, suffix in ((None, b"\n"), (b"\t \r\n\r\n", b""), (b"", b"\n")):
            with self.subTest(original=original, suffix=suffix), tempfile.TemporaryDirectory() as td:
                home = pathlib.Path(td)
                rule = home / ".codex/AGENTS.md"
                if original is not None:
                    rule.parent.mkdir()
                    rule.write_bytes(original)
                self.run_rules(home, "--apply")
                installed = rule.read_bytes() + suffix
                rule.write_bytes(installed)

                removed = self.run_rules(home, "--uninstall")
                if original is None:
                    self.assertFalse(rule.exists())
                else:
                    self.assertEqual(rule.read_bytes(), original + suffix)
                self.run_rules(home, "--rollback", removed["timestamp"])
                self.assertEqual(rule.read_bytes(), installed)

    def test_codex_upgrade_uninstall_and_rollback_preserve_user_content(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            rule = home / ".codex/AGENTS.md"
            rule.parent.mkdir(parents=True)
            before = b"# Personal instructions\n\n"
            after = b"\nKeep this paragraph.  \n"
            uninstalled = before + after
            rule.write_bytes(uninstalled)
            rule.chmod(0o640)
            settings = home / ".codex/config.toml"
            settings.write_bytes(b"# User settings\r\n")
            settings.chmod(0o640)
            user_skill = home / "my-skill"
            user_skill.mkdir(mode=0o750)
            (user_skill / "SKILL.md").write_bytes(b"# User-owned skill\n")
            skills = home / ".agents/skills"
            skills.mkdir(parents=True)
            user_link = skills / "custom-skill"
            user_link.symlink_to("../../my-skill")
            broken = skills / "broken-skill"
            broken.symlink_to("missing-target")
            preserved = (settings, user_skill, user_skill / "SKILL.md", user_link, broken)

            def snapshot():
                return {
                    path: (
                        path.lstat().st_mode,
                        os.readlink(path) if path.is_symlink() else (
                            path.read_bytes() if path.is_file() else tuple(path.iterdir())
                        ),
                    )
                    for path in preserved
                }

            original_user_state = snapshot()

            def run(*args):
                result = self.run_rules(home, *args)
                self.assertEqual(snapshot(), original_user_state)
                self.assertEqual(stat.S_IMODE(rule.stat().st_mode), 0o640)
                return result

            first = run("--apply")
            self.assertTrue(rule.read_bytes().startswith(uninstalled))

            # Model a v0.1.0-style managed block between two user paragraphs.
            legacy = before + START + b"\n# Old managed rules\n" + END + b"\n" + after
            rule.write_bytes(legacy)
            upgraded = run("--apply")
            self.assertNotEqual(upgraded["timestamp"], first["timestamp"])
            installed_rule = rule.read_bytes()
            self.assertTrue(installed_rule.startswith(before + START + b"\n"))
            self.assertTrue(installed_rule.endswith(END + b"\n" + after))
            self.assertNotIn(b"# Old managed rules", installed_rule)
            self.assertEqual(run("--doctor")["status"], "ok")
            self.assertEqual(rule.read_bytes(), installed_rule)

            un = run("--uninstall")
            self.assertEqual(rule.read_bytes(), uninstalled)
            run("--rollback", un["timestamp"])
            self.assertEqual(rule.read_bytes(), installed_rule)
            run("--rollback", upgraded["timestamp"])
            self.assertEqual(rule.read_bytes(), legacy)
