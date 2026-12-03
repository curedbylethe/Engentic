import importlib.util
import json
import os
import pathlib
import shutil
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


inst = _load("agent_kit_install", "scripts/install.py")
sa = _load("sync_adapters", "scripts/sync-adapters.py")


class TestInstaller(unittest.TestCase):
    def test_fresh_home_install_doctor_idempotency_uninstall_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"

            # Dry-run writes nothing on a fresh HOME
            plan = inst.plan_install(home, repo_root=REPO)
            self.assertEqual(len(plan["writes"]), 3)
            self.assertGreater(len(plan["create_symlinks"]), 0)
            self.assertEqual(plan["collisions"], [])
            self.assertFalse((home / ".claude").exists())
            self.assertFalse((home / ".agents").exists())

            # Apply installs rules, skill symlinks, shared contracts/scripts, and passes doctor
            res = inst.apply_install(home, backups, repo_root=REPO)
            self.assertEqual(res["applied_files"], 3)
            self.assertGreater(res["created_symlinks"], 0)
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts" / "WORKFLOW.md").is_file())
            self.assertTrue((home / ".agents" / "agent-kit" / "scripts" / "validate-workflow.py").is_file())
            self.assertTrue((home / ".claude" / "skills" / "quick-task" / "SKILL.md").is_file())
            self.assertTrue((home / ".agents" / "skills" / "quick-task" / "SKILL.md").is_file())
            self.assertTrue((home / ".config" / "opencode" / "skills" / "quick-task" / "SKILL.md").is_file())

            doc = inst.run_doctor(home, repo_root=REPO)
            self.assertEqual(doc["status"], "ok", doc)

            # Second install is an exact no-op
            second = inst.apply_install(home, backups, repo_root=REPO)
            self.assertEqual(second["applied_files"], 0)
            self.assertEqual(second["created_symlinks"], 0)
            self.assertIsNone(second["timestamp"])

            # Uninstall removes owned entries and created rule files cleanly
            un = inst.apply_uninstall(home, backups)
            self.assertEqual(un["removed_files"], 3)
            self.assertGreater(un["removed_symlinks"], 0)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())
            self.assertFalse((home / ".agents" / "agent-kit" / "contracts").exists())

            # Rollback of initial install restores clean pre-install state (after rolling back uninstall first)
            sa.rollback_sync(backups, un["timestamp"])
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())
            self.assertTrue((home / ".claude" / "skills" / "quick-task").is_symlink())

            rb_init = sa.rollback_sync(backups, res["timestamp"])
            self.assertEqual(rb_init["restored_files"], 3)
            self.assertGreater(rb_init["removed_created_symlinks"], 0)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())

    def test_existing_home_preserves_foreign_content_and_refuses_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude" / "skills" / "my-custom-skill").mkdir(parents=True)
            (home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").write_text("# custom\n", encoding="utf-8")
            (home / ".claude" / "CLAUDE.md").write_text("# My Personal Claude Instructions\n", encoding="utf-8")
            foreign_dead = home / ".claude" / "skills" / "foreign-dead"
            foreign_dead.symlink_to(home / "does-not-exist")

            # Collision with a foreign skill sharing an agent-kit skill name must fail preflight cleanly
            colliding = home / ".claude" / "skills" / "quick-task"
            colliding.mkdir(parents=True)
            (colliding / "SKILL.md").write_text("# foreign quick-task\n", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "# My Personal Claude Instructions\n")
            self.assertFalse(backups.exists())

            # Remove collision and install only claude-code
            shutil.rmtree(colliding)
            res = inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
            self.assertEqual(res["applied_files"], 1)
            self.assertFalse((home / ".codex" / "AGENTS.md").exists())
            self.assertIn("# My Personal Claude Instructions", (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertTrue((home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").is_file())
            self.assertTrue(foreign_dead.is_symlink())

            # Uninstall preserves foreign skill, foreign broken symlink, and personal instructions
            inst.apply_uninstall(home, backups, only=["claude-code"])
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "# My Personal Claude Instructions\n")
            self.assertTrue((home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").is_file())
            self.assertTrue(foreign_dead.is_symlink())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())

    def test_moved_checkout_produces_actionable_doctor_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fake_repo = root / "agent-kit-copy"
            for sub in ("rules", "contracts", "scripts", "schemas"):
                shutil.copytree(REPO / sub, fake_repo / sub)
            (fake_repo / "skills" / "quick-task").mkdir(parents=True)
            shutil.copy2(REPO / "skills" / "quick-task" / "SKILL.md", fake_repo / "skills" / "quick-task" / "SKILL.md")

            home = root / "home"
            backups = home / ".agents" / "backups"
            inst.apply_install(home, backups, repo_root=fake_repo, only=["codex"])
            self.assertEqual(inst.run_doctor(home, repo_root=fake_repo, only=["codex"])["status"], "ok")

            # Simulate moving/deleting the checkout
            shutil.rmtree(fake_repo)
            doc = inst.run_doctor(home, repo_root=fake_repo, only=["codex"])
            self.assertEqual(doc["status"], "fail")
            self.assertTrue(
                any(c["severity"] == "FAIL" and "checkout moved or deleted" in c["detail"] for c in doc["checks"]),
                doc,
            )

    def test_shell_entrypoint_dry_run_and_only_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            p = subprocess.run(
                [str(REPO / "install.sh"), "--dry-run", "--only", "codex", "--home", str(home)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["mode"], "dry-run")
            self.assertEqual(data["harnesses"], ["codex"])
            self.assertFalse((home / ".codex").exists())


if __name__ == "__main__":
    unittest.main()
