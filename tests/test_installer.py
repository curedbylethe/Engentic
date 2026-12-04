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

    def test_rollback_of_replaced_managed_symlinks_restores_previous_targets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo_a = root / "checkout-a"
            repo_b = root / "checkout-b"
            for repo_copy in (repo_a, repo_b):
                for sub in ("rules", "contracts", "scripts", "schemas"):
                    shutil.copytree(REPO / sub, repo_copy / sub)
                (repo_copy / "skills" / "quick-task").mkdir(parents=True)
                shutil.copy2(
                    REPO / "skills" / "quick-task" / "SKILL.md",
                    repo_copy / "skills" / "quick-task" / "SKILL.md",
                )

            home = root / "home"
            backups = home / ".agents" / "backups"

            # Initial install from checkout A
            inst.apply_install(home, backups, repo_root=repo_a, only=["codex"])
            skill_link = home / ".agents" / "skills" / "quick-task"
            asset_link = home / ".agents" / "agent-kit" / "contracts"
            self.assertEqual(os.readlink(skill_link), str((repo_a / "skills" / "quick-task").resolve()))
            self.assertEqual(os.readlink(asset_link), str((repo_a / "contracts").resolve()))

            # Re-install from checkout B replaces managed symlinks
            upd = inst.apply_install(home, backups, repo_root=repo_b, only=["codex"])
            self.assertGreater(upd["updated_symlinks"], 0)
            self.assertEqual(os.readlink(skill_link), str((repo_b / "skills" / "quick-task").resolve()))
            self.assertEqual(os.readlink(asset_link), str((repo_b / "contracts").resolve()))

            # Manifest records one before/after transaction per symlink path
            manifest = json.loads(pathlib.Path(upd["manifest_path"]).read_text(encoding="utf-8"))
            self.assertIn("symlinks", manifest)
            paths = [s["path"] for s in manifest["symlinks"]]
            self.assertEqual(len(paths), len(set(paths)))
            skill_rec = next(s for s in manifest["symlinks"] if s["path"] == str(skill_link))
            self.assertEqual(skill_rec["before_target"], str((repo_a / "skills" / "quick-task").resolve()))
            self.assertEqual(skill_rec["after_target"], str((repo_b / "skills" / "quick-task").resolve()))

            # Rollback WITHOUT --force restores previous targets cleanly
            rb = sa.rollback_sync(backups, upd["timestamp"])
            self.assertGreaterEqual(rb["restored_symlinks"], 2)
            self.assertEqual(rb["removed_created_symlinks"], 0)
            self.assertTrue(skill_link.is_symlink())
            self.assertTrue(asset_link.is_symlink())
            self.assertEqual(os.readlink(skill_link), str((repo_a / "skills" / "quick-task").resolve()))
            self.assertEqual(os.readlink(asset_link), str((repo_a / "contracts").resolve()))
            self.assertEqual(inst.run_doctor(home, repo_root=repo_a, only=["codex"])["status"], "ok")

            # Re-apply from checkout B, then simulate a user repointing skill_link to a third directory
            upd2 = inst.apply_install(home, backups, repo_root=repo_b, only=["codex"])
            third_dir = root / "third-skill-dir"
            third_dir.mkdir()
            skill_link.unlink()
            skill_link.symlink_to(third_dir)

            # Without --force, rollback refuses to overwrite post-install manual change
            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, upd2["timestamp"])
            self.assertEqual(os.readlink(skill_link), str(third_dir))

            # With --force, rollback restores symlink pointing to directory (must not fail on is_dir())
            sa.rollback_sync(backups, upd2["timestamp"], force=True)
            self.assertEqual(os.readlink(skill_link), str((repo_a / "skills" / "quick-task").resolve()))

    def test_partial_uninstall_preserves_shared_ownership_across_rollback_and_without_temp_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            own_path = sa.default_ownership_path(home)

            inst.apply_install(home, backups, repo_root=REPO, only=["claude-code", "codex"])
            before_own = sa.load_ownership_manifest(own_path)
            shared_before = {
                k: v for k, v in before_own["managed_symlinks"].items() if v.get("harness") == "shared"
            }
            self.assertGreaterEqual(len(shared_before), 4)

            # Intercept save_ownership_manifest on inst.sa to ensure partial uninstall NEVER writes a manifest missing shared links
            orig_save = inst.sa.save_ownership_manifest
            observed_saves: list[dict] = []

            def spy_save(path, manifest):
                if path == own_path:
                    observed_saves.append(json.loads(json.dumps(manifest)))
                return orig_save(path, manifest)

            inst.sa.save_ownership_manifest = spy_save
            try:
                un = inst.apply_uninstall(home, backups, only=["codex"])
            finally:
                inst.sa.save_ownership_manifest = orig_save

            # Exactly one write to own_path, and it retained all shared asset ownership records
            self.assertEqual(len(observed_saves), 1)
            for snap in observed_saves:
                for k, v in shared_before.items():
                    self.assertEqual(snap["managed_symlinks"].get(k), v)

            # Backup ownership.json also contains full pre-uninstall shared entries
            man = json.loads(pathlib.Path(un["manifest_path"]).read_text(encoding="utf-8"))
            bak_own = json.loads(pathlib.Path(man["ownership_backup"]["backup_file"]).read_text(encoding="utf-8"))
            for k, v in shared_before.items():
                self.assertEqual(bak_own["managed_symlinks"].get(k), v)

            # Shared assets remain intact for claude-code; doctor passes for claude-code
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts" / "WORKFLOW.md").is_file())
            self.assertEqual(inst.run_doctor(home, repo_root=REPO, only=["claude-code"])["status"], "ok")

            # Rollback of partial uninstall restores BOTH codex AND full shared ownership
            sa.rollback_sync(backups, un["timestamp"])
            restored_own = sa.load_ownership_manifest(own_path)
            for k, v in shared_before.items():
                self.assertEqual(restored_own["managed_symlinks"].get(k), v)
            self.assertEqual(inst.run_doctor(home, repo_root=REPO, only=["claude-code", "codex"])["status"], "ok")

            # Uninstalling claude-code then codex removes shared assets ONLY when the last harness is uninstalled
            inst.apply_uninstall(home, backups, only=["claude-code"])
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts").is_symlink())
            inst.apply_uninstall(home, backups, only=["codex"])
            self.assertFalse((home / ".agents" / "agent-kit" / "contracts").exists())
            self.assertFalse((home / ".agents" / "agent-kit" / "contracts").is_symlink())

    def test_moved_checkout_reinstall_with_prune_managed_broken_keeps_updated_ownership(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo_a = root / "checkout-a"
            repo_b = root / "checkout-b"
            for repo_copy in (repo_a, repo_b):
                for sub in ("rules", "contracts", "scripts", "schemas"):
                    shutil.copytree(REPO / sub, repo_copy / sub)
                (repo_copy / "skills" / "quick-task").mkdir(parents=True)
                shutil.copy2(
                    REPO / "skills" / "quick-task" / "SKILL.md",
                    repo_copy / "skills" / "quick-task" / "SKILL.md",
                )

            home = root / "home"
            backups = home / ".agents" / "backups"
            inst.apply_install(home, backups, repo_root=repo_a, only=["codex"])
            shutil.rmtree(repo_a)

            # Re-install from checkout B with --prune-managed-broken must re-link AND preserve ownership
            res = inst.apply_install(home, backups, repo_root=repo_b, only=["codex"], prune_managed_broken=True)
            self.assertGreater(res["updated_symlinks"], 0)
            self.assertEqual(res["removed_symlinks"], 0)
            own = sa.load_ownership_manifest(sa.default_ownership_path(home))
            skill_link = str(home / ".agents" / "skills" / "quick-task")
            self.assertIn(skill_link, own["managed_symlinks"])
            self.assertEqual(
                own["managed_symlinks"][skill_link]["link_target"],
                str((repo_b / "skills" / "quick-task").resolve()),
            )
            self.assertEqual(inst.run_doctor(home, repo_root=repo_b, only=["codex"])["status"], "ok")

    def test_doctor_detects_symlink_target_drift_and_uninstalled_only_harness(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            inst.apply_install(home, backups, repo_root=REPO, only=["codex"])

            # Asking doctor about an uninstalled harness fails instead of false-passing
            uninstalled_doc = inst.run_doctor(home, repo_root=REPO, only=["claude-code"])
            self.assertEqual(uninstalled_doc["status"], "fail")
            self.assertTrue(any(c["check"] == "harness-not-installed" for c in uninstalled_doc["checks"]))

            # Manually repointing a managed symlink to a different valid dir fails with drift check
            other_dir = home / "other-skill"
            other_dir.mkdir()
            (other_dir / "SKILL.md").write_text("---\nname: quick-task\ndescription: x\n---\n", encoding="utf-8")
            skill_link = home / ".agents" / "skills" / "quick-task"
            skill_link.unlink()
            skill_link.symlink_to(other_dir)
            drift_doc = inst.run_doctor(home, repo_root=REPO, only=["codex"])
            self.assertEqual(drift_doc["status"], "fail")
            self.assertTrue(any(c["check"] == "managed-symlink-drift" for c in drift_doc["checks"]))

    def test_out_of_order_rollback_is_rejected_and_reverse_chronological_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            own_path = sa.default_ownership_path(home)

            # First install claude-code, then install codex
            res_claude = inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
            res_codex = inst.apply_install(home, backups, repo_root=REPO, only=["codex"])

            shared_contracts = home / ".agents" / "agent-kit" / "contracts"
            self.assertTrue(shared_contracts.is_symlink())
            own_before = sa.load_ownership_manifest(own_path)
            self.assertTrue(any(v.get("harness") == "codex" for v in own_before["managed_symlinks"].values()))

            # Attempting to roll back the older claude-code install before codex must fail
            with self.assertRaises(ValueError) as ctx:
                sa.rollback_sync(backups, res_claude["timestamp"])
            self.assertIn(res_codex["timestamp"], str(ctx.exception))

            # Even --force must not bypass reverse-chronological ordering
            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, res_claude["timestamp"], force=True)

            # Shared assets and codex ownership remain untouched
            self.assertTrue(shared_contracts.is_symlink())
            own_after_refusal = sa.load_ownership_manifest(own_path)
            self.assertEqual(own_after_refusal, own_before)

            # Rolling back in reverse-chronological order (codex first, then claude-code) succeeds cleanly
            sa.rollback_sync(backups, res_codex["timestamp"])
            self.assertTrue(shared_contracts.is_symlink())
            self.assertEqual(inst.run_doctor(home, repo_root=REPO, only=["claude-code"])["status"], "ok")

            # Rolling back an already rolled-back backup is rejected
            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, res_codex["timestamp"])

            # Now rolling back claude-code succeeds and removes shared assets cleanly
            sa.rollback_sync(backups, res_claude["timestamp"])
            self.assertFalse(shared_contracts.exists())
            self.assertFalse(shared_contracts.is_symlink())
            self.assertFalse(own_path.exists())

    def test_installer_backup_confidentiality_and_mode_restore_under_permissive_umask(self) -> None:
        import stat as stat_mod

        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True)
            claude_md.write_text("# User rules\n", encoding="utf-8")
            os.chmod(claude_md, 0o644)

            old_umask = os.umask(0o000)
            try:
                res = inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
                bdir = backups / res["timestamp"]
                self.assertEqual(stat_mod.S_IMODE(backups.stat().st_mode), 0o700)
                self.assertEqual(stat_mod.S_IMODE(bdir.stat().st_mode), 0o700)
                self.assertEqual(stat_mod.S_IMODE((bdir / "files").stat().st_mode), 0o700)
                manifest_path = pathlib.Path(res["manifest_path"])
                self.assertEqual(stat_mod.S_IMODE(manifest_path.stat().st_mode), 0o600)
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for rec in manifest["files"]:
                    self.assertEqual(stat_mod.S_IMODE(pathlib.Path(rec["backup_file"]).stat().st_mode), 0o600)

                os.chmod(claude_md, 0o600)
                sa.rollback_sync(backups, res["timestamp"])
                self.assertEqual(stat_mod.S_IMODE(claude_md.stat().st_mode), 0o644)
            finally:
                os.umask(old_umask)

    def test_installer_prunes_obsolete_managed_logo_generator_but_preserves_foreign_copy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            own_path = sa.default_ownership_path(home)

            # Simulate an older managed logo-generator symlink on codex (now broken/obsolete)
            codex_lg = home / ".agents" / "skills" / "logo-generator"
            codex_lg.parent.mkdir(parents=True, exist_ok=True)
            old_target = str(REPO / "skills" / "logo-generator")
            codex_lg.symlink_to(old_target)

            # Simulate an unrelated user-owned logo-generator installation on claude-code
            foreign_src = home / "my-custom-logo-skill"
            foreign_src.mkdir(parents=True)
            (foreign_src / "SKILL.md").write_text("---\nname: logo-generator\ndescription: custom\n---\n", encoding="utf-8")
            claude_lg = home / ".claude" / "skills" / "logo-generator"
            claude_lg.parent.mkdir(parents=True, exist_ok=True)
            claude_lg.symlink_to(foreign_src)

            sa.save_ownership_manifest(
                own_path,
                {
                    "version": 1,
                    "repo_root": str(REPO),
                    "managed_files": {},
                    "managed_symlinks": {
                        str(codex_lg): {
                            "harness": "codex",
                            "kind": "skill",
                            "link_target": old_target,
                        }
                    },
                },
            )

            res = inst.apply_install(home, backups, repo_root=REPO, only=["codex", "claude-code"])
            # Managed obsolete logo-generator symlink removed; foreign user-owned symlink preserved
            self.assertEqual(res["removed_symlinks"], 1)
            self.assertFalse(codex_lg.is_symlink())
            self.assertTrue(claude_lg.is_symlink())
            self.assertEqual(os.readlink(claude_lg), str(foreign_src))
            # Installer never installs logo-generator
            self.assertFalse(any(p.name == "logo-generator" for p in inst.discover_repo_skills(REPO)))


if __name__ == "__main__":
    unittest.main()
