"""CLI lifecycle conformance: apply/reinstall/upgrade/collision/doctor/uninstall/rollback.

Every scenario runs in a temporary HOME. No test touches the real $HOME.
"""

import json
import pathlib
import tempfile
import unittest

from cli_test_support import REPO, run_cli as _run, run_installer

START = "<!-- engentic:managed-rules:start -->"
END = "<!-- engentic:managed-rules:end -->"
VERSION = (REPO / "VERSION").read_text(encoding="utf-8").strip()


def _apply(home: pathlib.Path, *extra: str) -> dict:
    p = _run("install", "--apply", "--home", str(home), *extra)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class TestCliLifecycle(unittest.TestCase):
    def test_migration_lifecycle_via_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            args = ("--home", str(home), "--only", "claude-code")
            preview = _run("install", *args, "--migrate", "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertEqual(json.loads(preview.stdout)["migrations"][0]["equivalence"], "different")
            applied = _run("install", *args, "--migrate", "--apply", "--review-token", json.loads(preview.stdout)["review_token"])
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertTrue(target.is_symlink())
            rolled = _run("rollback", json.loads(applied.stdout)["timestamp"], *args)
            self.assertEqual(rolled.returncode, 0, rolled.stderr)
            self.assertEqual((target / "SKILL.md").read_text(), "custom")

    def test_fresh_install_creates_managed_state_and_wrapper_works(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            p = _run("install", "--apply", "--home", str(home))
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["applied_files"], 5, data)
            self.assertGreater(data["created_symlinks"], 0, data)
            self.assertTrue(data["timestamp"])
            for rel in (
                ".claude/CLAUDE.md",
                ".codex/AGENTS.md",
                ".config/opencode/AGENTS.md",
                ".pi/agent/AGENTS.md",
                ".gemini/AGENTS.md",
                ".agents/engentic/contracts/WORKFLOW.md",
                ".agents/engentic-ownership.json",
            ):
                self.assertTrue((home / rel).is_file(), rel)
            for rel in (
                ".claude/skills/quick-task",
                ".agents/skills/quick-task",
                ".config/opencode/skills/quick-task",
                ".gemini/config/skills/quick-task",
                ".copilot/skills/quick-task",
                ".cursor/skills/quick-task",
            ):
                link = home / rel
                self.assertTrue(link.is_symlink(), rel)
                self.assertTrue((link / "SKILL.md").is_file(), rel)

            # Same install through the developer install.sh wrapper, on a second isolated HOME
            home2 = root / "home2"
            wrapped = run_installer("--apply", "--home", str(home2), use_wrapper=True)
            self.assertEqual(wrapped.returncode, 0, wrapped.stderr)
            wrapped_data = json.loads(wrapped.stdout)
            self.assertTrue(wrapped_data["timestamp"])
            self.assertTrue((home2 / ".claude" / "CLAUDE.md").is_file())
            self.assertEqual(p.stderr, "")

    def test_reinstall_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td) / "home"
            first = _apply(home)
            self.assertGreater(first["applied_files"], 0)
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
            self.assertIn("Nothing was changed.", p.stderr)
            self.assertIn("engentic install --migrate --dry-run", p.stderr)
            self.assertIn(str(colliding), p.stderr)
            self.assertEqual(p.stdout, "")
            self.assertFalse((home / ".agents" / "backups").exists())

            home2 = root / "bin"
            bin_link = home2 / ".local" / "bin" / "engentic"
            bin_link.parent.mkdir(parents=True)
            bin_link.write_text("#!/bin/sh\n", encoding="utf-8")
            p2 = _run("install", "--apply", "--link-bin", "--home", str(home2))
            self.assertNotEqual(p2.returncode, 0)
            self.assertIn("ERROR:", p2.stderr)
            self.assertIn("--link-bin", p2.stderr)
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
            # Pi shares ~/.agents/skills with Codex and stays installed, so the
            # shared skill link must survive a Codex-only uninstall (GAP-2).
            self.assertTrue((home / ".agents" / "skills" / "quick-task").is_symlink())
            self.assertIn(START, (home / ".pi" / "agent" / "AGENTS.md").read_text(encoding="utf-8"))

            self.assertIn(START, (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertIn(START, (home / ".config" / "opencode" / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertTrue((home / ".claude" / "skills" / "quick-task").is_symlink())
            self.assertTrue((home / ".agents" / "engentic" / "contracts" / "WORKFLOW.md").is_file())

            other = _run("doctor", "--home", str(home), "--only", "claude-code")
            self.assertEqual(other.returncode, 0, other.stdout)
            self.assertEqual(json.loads(other.stdout)["status"], "ok")
            # Pi remains installed on the shared skills root, so Pi doctor passes.
            pi_doc = _run("doctor", "--home", str(home), "--only", "pi")
            self.assertEqual(pi_doc.returncode, 0, pi_doc.stdout)
            self.assertEqual(json.loads(pi_doc.stdout)["status"], "ok")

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
            self.assertRegex(unknown.stderr, r"invalid choice|unknown command")
            self.assertIn("bogus", unknown.stderr)
            self.assertEqual(unknown.stdout, "")


if __name__ == "__main__":
    unittest.main()
