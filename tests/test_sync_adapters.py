import importlib.util
import os
import pathlib
import shutil
import stat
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


sa = _load("sync_adapters", "scripts/sync-adapters.py")
mhr = _load("measure_harness_runtime", "scripts/measure-harness-runtime.py")


class TestSyncAdaptersAndRuntime(unittest.TestCase):
    def test_interrupted_directory_move_rollback_restores_staged_original(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            target = root / "skill"
            target.mkdir()
            (target / "SKILL.md").write_text("custom")
            os.chmod(target, 0o751)
            ts, backup, _ = sa._create_backup_dir(root / "backups")
            record = sa._create_private_backup_directory(target, backup / "directory")
            record.update(after_target="managed", staged_directory=str(root / ".staged"))
            sa._write_manifest(backup / "manifest.json", {
                "timestamp": ts, "home": str(root), "status": "in_progress",
                "files": [], "symlinks": [], "directories": [record],
            })
            target.rename(root / ".staged")
            target.symlink_to("managed")
            sa.rollback_sync(root / "backups", ts)
            self.assertEqual((target / "SKILL.md").read_text(), "custom")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o751)
            self.assertFalse((root / ".staged").exists())

    def test_restore_cleans_read_only_staging_directory_after_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            target = root / "skill"
            (target / "nested").mkdir(parents=True)
            (target / "nested/file").write_text("custom")
            os.chmod(target / "nested", 0o500)
            os.chmod(target, 0o500)
            record = sa._create_private_backup_directory(target, root / "backup")
            os.chmod(target, 0o700)
            os.chmod(target / "nested", 0o700)
            shutil.rmtree(target)
            with mock.patch.object(sa.os, "replace", side_effect=OSError("failed")):
                with self.assertRaises(OSError):
                    sa._restore_backup_directory(record)
            self.assertFalse(target.exists())
            self.assertEqual(list(root.glob(".skill.*")), [])
            self.assertEqual((root / "backup/nested/file").read_text(), "custom")

    def test_rollback_restores_directory_and_rejects_replaced_link(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            target = root / "skill"
            target.mkdir()
            (target / "SKILL.md").write_text("custom")
            ts, backup, _ = sa._create_backup_dir(root / "backups")
            record = sa._create_private_backup_directory(target, backup / "directory")
            record["after_target"] = "managed"
            shutil.rmtree(target)
            target.symlink_to("other")
            sa._write_manifest(backup / "manifest.json", {
                "timestamp": ts, "home": str(root), "status": "completed",
                "files": [], "symlinks": [], "directories": [record],
            })
            with self.assertRaises(ValueError):
                sa.rollback_sync(root / "backups", ts)
            target.unlink()
            target.symlink_to("managed")
            sa.rollback_sync(root / "backups", ts)
            self.assertEqual((target / "SKILL.md").read_text(), "custom")

    def test_directory_restore_failure_leaves_backup_intact(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            target = root / "skill"
            target.mkdir()
            (target / "file").write_text("custom")
            record = sa._create_private_backup_directory(target, root / "backup")
            shutil.rmtree(target)
            (root / "backup/file").unlink()
            with self.assertRaises(OSError):
                sa._restore_backup_directory(record)
            self.assertFalse(target.exists())
            self.assertTrue((root / "backup").is_dir())

    def test_private_directory_backup_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            target = root / "skill"
            (target / "nested").mkdir(parents=True)
            (target / "nested" / "file").write_text("custom")
            (target / "link").symlink_to("../../outside")
            os.chmod(target, 0o751)
            os.chmod(target / "nested" / "file", 0o640)
            old_umask = os.umask(0)
            try:
                record = sa._create_private_backup_directory(target, root / "backup")
            finally:
                os.umask(old_umask)
            self.assertEqual(stat.S_IMODE((root / "backup").stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((root / "backup/nested/file").stat().st_mode), 0o600)
            shutil.rmtree(target)
            target.symlink_to("managed")
            sa._restore_backup_directory(record)
            self.assertEqual((target / "nested/file").read_text(), "custom")
            self.assertEqual(os.readlink(target / "link"), "../../outside")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o751)
            self.assertEqual(stat.S_IMODE((target / "nested/file").stat().st_mode), 0o640)

    def test_preserves_user_content_across_install_repeat_sync_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude" / "skills").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".config" / "opencode").mkdir(parents=True)

            personal = "# Personal Rules\nNever deploy on Fridays.\nSECRET_NOTE=keep-private\n"
            c_md = home / ".claude" / "CLAUDE.md"
            x_md = home / ".codex" / "AGENTS.md"
            o_md = home / ".config" / "opencode" / "AGENTS.md"
            for f in (c_md, x_md, o_md):
                f.write_text(personal, encoding="utf-8")
            os.chmod(c_md, 0o600)

            # Dry-run writes nothing, emits unified diff without leaking unrelated user lines
            plan = sa.plan_sync(home, repo_root=REPO)
            self.assertEqual(len(plan["writes"]), 3)
            self.assertEqual(c_md.read_text(encoding="utf-8"), personal)
            self.assertIn(sa.MANAGED_START, plan["writes"][0]["diff"])
            self.assertNotIn("SECRET_NOTE=keep-private", plan["writes"][0]["diff"])

            # Apply inserts delimited block while keeping personal instructions intact
            applied = sa.apply_sync(home, backups, repo_root=REPO)
            self.assertEqual(applied["applied_files"], 3)
            for f in (c_md, x_md, o_md):
                text = f.read_text(encoding="utf-8")
                self.assertIn("# Personal Rules", text)
                self.assertIn("Never deploy on Fridays.", text)
                self.assertIn("SECRET_NOTE=keep-private", text)
                self.assertIn(sa.MANAGED_START, text)
                self.assertIn("Universal Engineering Core Rules", text)
                self.assertIn(sa.MANAGED_END, text)
            # File permissions preserved
            self.assertEqual(stat.S_IMODE(c_md.stat().st_mode), 0o600)

            # Second sync is a complete no-op
            second_plan = sa.plan_sync(home, repo_root=REPO)
            self.assertEqual(second_plan["writes"], [])
            second_apply = sa.apply_sync(home, backups, repo_root=REPO)
            self.assertEqual(second_apply["applied_files"], 0)
            self.assertIsNone(second_apply["timestamp"])

            # User adds extra content AFTER managed block; sync preserves both before and after
            c_md.write_text(c_md.read_text(encoding="utf-8") + "\n# Trailing User Note\nKeep me.\n", encoding="utf-8")
            # Force managed block update by mutating only inside managed block
            updated = c_md.read_text(encoding="utf-8").replace("Universal Engineering Core Rules", "Stale Rule Title")
            c_md.write_text(updated, encoding="utf-8")
            resync = sa.apply_sync(home, backups, repo_root=REPO)
            self.assertEqual(resync["applied_files"], 1)
            after_resync = c_md.read_text(encoding="utf-8")
            self.assertIn("Never deploy on Fridays.", after_resync)
            self.assertIn("Universal Engineering Core Rules", after_resync)
            self.assertIn("# Trailing User Note\nKeep me.\n", after_resync)

            # Uninstall strips only the managed block and preserves all personal content
            uninstalled = sa.apply_uninstall(home, backups)
            self.assertEqual(uninstalled["updated_files"], 3)
            self.assertEqual(uninstalled["removed_files"], 0)
            self.assertNotIn(sa.MANAGED_START, c_md.read_text(encoding="utf-8"))
            self.assertIn("Never deploy on Fridays.", c_md.read_text(encoding="utf-8"))
            self.assertIn("# Trailing User Note\nKeep me.\n", c_md.read_text(encoding="utf-8"))
            self.assertEqual(x_md.read_text(encoding="utf-8"), personal)

            # Rollback of initial sync restores exact original state
            rolled_uninstall = sa.rollback_sync(backups, uninstalled["timestamp"])
            self.assertEqual(rolled_uninstall["restored_files"], 3)
            self.assertIn(sa.MANAGED_START, x_md.read_text(encoding="utf-8"))

    def test_rejects_malformed_and_duplicate_delimiters_without_mutating(self) -> None:
        cases = [
            f"user\n{sa.MANAGED_START}\nunclosed\n",
            f"user\n{sa.MANAGED_END}\n{sa.MANAGED_START}\n",
            f"{sa.MANAGED_START}\na\n{sa.MANAGED_END}\n{sa.MANAGED_START}\nb\n{sa.MANAGED_END}\n",
            f"prefix {sa.MANAGED_START}\na\n{sa.MANAGED_END}\n",
        ]
        for bad in cases:
            with tempfile.TemporaryDirectory() as td:
                home = pathlib.Path(td)
                backups = home / ".agents" / "backups"
                (home / ".claude").mkdir(parents=True)
                (home / ".codex").mkdir(parents=True)
                c_md = home / ".claude" / "CLAUDE.md"
                x_md = home / ".codex" / "AGENTS.md"
                c_md.write_text("clean claude\n", encoding="utf-8")
                x_md.write_text(bad, encoding="utf-8")

                plan = sa.plan_sync(home, repo_root=REPO)
                self.assertTrue(any(w.get("error") for w in plan["writes"]))
                with self.assertRaises(ValueError):
                    sa.apply_sync(home, backups, repo_root=REPO)
                self.assertEqual(c_md.read_text(encoding="utf-8"), "clean claude\n")
                self.assertEqual(x_md.read_text(encoding="utf-8"), bad)
                self.assertFalse(backups.exists())

    def test_foreign_broken_symlinks_survive_and_managed_broken_links_reconcile_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            skills_dir = home / ".claude" / "skills"
            skills_dir.mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            c_md.write_text("personal\n", encoding="utf-8")

            foreign_dead = skills_dir / "foreign-broken"
            foreign_dead.symlink_to(home / "nowhere-foreign")

            managed_dead = skills_dir / "managed-broken"
            managed_dead.symlink_to(home / "nowhere-managed")

            # Seed ownership manifest owning ONLY managed_dead
            own_path = sa.default_ownership_path(home)
            sa.save_ownership_manifest(
                own_path,
                {
                    "version": 1,
                    "repo_root": str(REPO),
                    "managed_files": {},
                    "managed_symlinks": {
                        str(managed_dead): {
                            "harness": "claude-code",
                            "kind": "skill",
                            "link_target": str(home / "nowhere-managed"),
                        }
                    },
                },
            )

            # Default sync leaves BOTH broken symlinks intact and reports foreign vs managed
            res = sa.apply_sync(home, backups, repo_root=REPO)
            self.assertEqual(res["removed_symlinks"], 0)
            self.assertEqual(len(res["foreign_broken_symlinks"]), 1)
            self.assertEqual(res["foreign_broken_symlinks"][0]["path"], str(foreign_dead))
            self.assertEqual(len(res["managed_broken_symlinks"]), 1)
            self.assertTrue(foreign_dead.is_symlink())
            self.assertTrue(managed_dead.is_symlink())

            # Explicit --prune-managed-broken removes ONLY managed_dead; foreign_dead survives
            pruned = sa.apply_sync(home, backups, repo_root=REPO, prune_managed_broken=True)
            self.assertEqual(pruned["removed_symlinks"], 1)
            self.assertFalse(managed_dead.is_symlink())
            self.assertTrue(foreign_dead.is_symlink())

            # Rollback restores managed_dead
            rolled = sa.rollback_sync(backups, pruned["timestamp"])
            self.assertEqual(rolled["restored_symlinks"], 1)
            self.assertTrue(managed_dead.is_symlink())
            self.assertTrue(foreign_dead.is_symlink())

    def test_toctou_change_between_plan_and_apply_aborts_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            c_md.write_text("before\n", encoding="utf-8")

            stale_sha = sa._sha256_bytes(b"different content\n")
            with self.assertRaises(RuntimeError):
                sa.apply_sync(
                    home,
                    backups,
                    repo_root=REPO,
                    planned_writes_override={str(c_md): stale_sha},
                )
            self.assertEqual(c_md.read_text(encoding="utf-8"), "before\n")
            self.assertFalse(backups.exists())

    def test_preflight_blocks_partial_update_when_second_target_is_directory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            (home / ".codex" / "AGENTS.md").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            c_md.write_text("original claude rules\n", encoding="utf-8")

            with self.assertRaises(IsADirectoryError):
                sa.apply_sync(home, backups, repo_root=REPO)
            self.assertEqual(c_md.read_text(encoding="utf-8"), "original claude rules\n")

    def test_preflight_refuses_live_and_dangling_symlinked_rule_targets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            dotfiles = home / "dotfiles"
            dotfiles.mkdir()
            dot_claude = dotfiles / "CLAUDE.md"
            dot_claude.write_text("dotfiles rules\n", encoding="utf-8")

            (home / ".claude").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            x_md = home / ".codex" / "AGENTS.md"
            c_md.symlink_to(dot_claude)
            x_md.write_text("codex rules\n", encoding="utf-8")

            with self.assertRaises(OSError):
                sa.apply_sync(home, backups, repo_root=REPO)
            self.assertTrue(c_md.is_symlink())
            self.assertEqual(sa.os.readlink(c_md), str(dot_claude))
            self.assertEqual(dot_claude.read_text(encoding="utf-8"), "dotfiles rules\n")
            self.assertEqual(x_md.read_text(encoding="utf-8"), "codex rules\n")
            self.assertFalse(backups.exists())

            c_md.unlink()
            c_md.write_text("regular claude rules\n", encoding="utf-8")
            x_md.unlink()
            missing_target = dotfiles / "missing.md"
            x_md.symlink_to(missing_target)

            with self.assertRaises(OSError):
                sa.apply_sync(home, backups, repo_root=REPO)
            self.assertTrue(x_md.is_symlink())
            self.assertEqual(sa.os.readlink(x_md), str(missing_target))
            self.assertEqual(c_md.read_text(encoding="utf-8"), "regular claude rules\n")
            self.assertFalse(backups.exists())

    def test_mid_apply_failure_persists_manifest_for_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            x_md = home / ".codex" / "AGENTS.md"
            c_md.write_text("orig claude\n", encoding="utf-8")
            x_md.write_text("orig codex\n", encoding="utf-8")

            orig_atomic = sa._atomic_write_bytes

            def fail_on_second(target, data, mode_source=None, **kwargs):
                if target == x_md:
                    raise OSError("simulated disk error on second target")
                return orig_atomic(target, data, mode_source=mode_source, **kwargs)

            sa._atomic_write_bytes = fail_on_second
            try:
                with self.assertRaises(OSError):
                    sa.apply_sync(home, backups, repo_root=REPO)
            finally:
                sa._atomic_write_bytes = orig_atomic

            manifests = list(backups.glob("*/manifest.json"))
            self.assertEqual(len(manifests), 1)
            ts = manifests[0].parent.name
            rolled = sa.rollback_sync(backups, ts)
            self.assertEqual(rolled["restored_files"], 1)
            self.assertEqual(c_md.read_text(encoding="utf-8"), "orig claude\n")
            self.assertEqual(x_md.read_text(encoding="utf-8"), "orig codex\n")

    def test_interruption_after_write_and_managed_symlink_unlink_rolls_back(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude" / "skills").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            x_md = home / ".codex" / "AGENTS.md"
            c_md.write_text("orig claude\n", encoding="utf-8")
            x_md.write_text("orig codex\n", encoding="utf-8")
            dead = home / ".claude" / "skills" / "managed-broken"
            dead.symlink_to(home / "nonexistent")
            sa.save_ownership_manifest(
                sa.default_ownership_path(home),
                {
                    "version": 1,
                    "repo_root": str(REPO),
                    "managed_files": {},
                    "managed_symlinks": {
                        str(dead): {"harness": "claude-code", "kind": "skill", "link_target": str(home / "nonexistent")}
                    },
                },
            )

            orig_write_manifest = sa._write_manifest
            manifest_writes = {"n": 0}

            def crash_after_first_file_write(manifest_path, manifest):
                manifest_writes["n"] += 1
                if manifest_writes["n"] == 2:
                    raise RuntimeError("simulated crash right after atomic write, before applied=True persisted")
                return orig_write_manifest(manifest_path, manifest)

            sa._write_manifest = crash_after_first_file_write
            try:
                with self.assertRaises(RuntimeError):
                    sa.apply_sync(home, backups, repo_root=REPO, prune_managed_broken=True)
            finally:
                sa._write_manifest = orig_write_manifest

            manifests = list(backups.glob("*/manifest.json"))
            self.assertEqual(len(manifests), 1)
            saved = sa.json.loads(manifests[0].read_text(encoding="utf-8"))
            self.assertTrue(all(f["applied"] is False for f in saved["files"]))
            self.assertIn("Universal Engineering Core Rules", c_md.read_text(encoding="utf-8"))

            dead.unlink()
            self.assertFalse(dead.is_symlink())
            self.assertEqual(saved["symlinks"][0]["applied"], False)

            rolled = sa.rollback_sync(backups, manifests[0].parent.name)
            self.assertEqual(rolled["restored_files"], 1)
            self.assertEqual(rolled["restored_symlinks"], 1)
            self.assertEqual(c_md.read_text(encoding="utf-8"), "orig claude\n")
            self.assertEqual(x_md.read_text(encoding="utf-8"), "orig codex\n")
            self.assertTrue(dead.is_symlink())

    def test_rollback_refuses_post_sync_edits_unless_forced(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            c_md.write_text("orig\n", encoding="utf-8")

            applied = sa.apply_sync(home, backups, repo_root=REPO)
            c_md.write_text("user manual post-sync edit\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, applied["timestamp"])
            self.assertEqual(c_md.read_text(encoding="utf-8"), "user manual post-sync edit\n")

            self.assertEqual(
                sa.main(["--home", str(home), "--backup-root", str(backups), "--rollback", applied["timestamp"], "--force"]),
                0,
            )
            self.assertEqual(c_md.read_text(encoding="utf-8"), "orig\n")

    def test_sync_cli_dry_run_default_only_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            (home / ".claude").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".claude" / "CLAUDE.md").write_text("legacy claude\n", encoding="utf-8")
            (home / ".codex" / "AGENTS.md").write_text("legacy codex\n", encoding="utf-8")

            self.assertEqual(sa.main(["--home", str(home)]), 0)
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "legacy claude\n")

            self.assertEqual(sa.main(["--home", str(home), "--apply", "--only", "codex"]), 0)
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "legacy claude\n")
            codex_text = (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("legacy codex", codex_text)
            self.assertIn("Universal Engineering Core Rules", codex_text)

            self.assertEqual(sa.main(["--home", str(home), "--uninstall", "--only", "codex"]), 0)
            self.assertEqual((home / ".codex" / "AGENTS.md").read_text(encoding="utf-8"), "legacy codex\n")

    def test_sync_uninstall_only_preserves_shared_assets_when_other_harness_remains(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".claude" / "CLAUDE.md").write_text("claude\n", encoding="utf-8")
            (home / ".codex" / "AGENTS.md").write_text("codex\n", encoding="utf-8")
            sa.apply_sync(home, backups, repo_root=REPO, only=["claude-code", "codex"])

            shared_link = home / ".agents" / "agent-kit" / "contracts"
            shared_link.parent.mkdir(parents=True, exist_ok=True)
            shared_link.symlink_to(REPO / "contracts")
            own_path = sa.default_ownership_path(home)
            own = sa.load_ownership_manifest(own_path)
            own["managed_symlinks"][str(shared_link)] = {
                "harness": "shared",
                "kind": "asset",
                "link_target": str(REPO / "contracts"),
            }
            sa.save_ownership_manifest(own_path, own)

            # Direct sync-adapters partial uninstall for codex must NOT remove shared asset
            un = sa.apply_uninstall(home, backups, only=["codex"])
            self.assertEqual(un["removed_symlinks"], 0)
            self.assertTrue(shared_link.is_symlink())
            self.assertIn(str(shared_link), sa.load_ownership_manifest(own_path)["managed_symlinks"])

    def test_rollback_supports_legacy_split_removed_and_created_symlink_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            old_target = home / "old-dir"
            new_target = home / "new-dir"
            old_target.mkdir()
            new_target.mkdir()
            link = home / ".agents" / "skills" / "quick-task"
            link.parent.mkdir(parents=True)
            link.symlink_to(new_target)

            ts = "20260101T000000_000000Z"
            bdir = backups / ts
            bdir.mkdir(parents=True)
            (bdir / "manifest.json").write_text(
                sa.json.dumps({
                    "timestamp": ts,
                    "home": str(home),
                    "operation": "install",
                    "status": "completed",
                    "files": [],
                    "removed_symlinks": [{"path": str(link), "link_target": str(old_target), "removed": True}],
                    "created_symlinks": [{"path": str(link), "link_target": str(new_target), "created": True}],
                }),
                encoding="utf-8",
            )

            rb = sa.rollback_sync(backups, ts)
            self.assertEqual(rb["restored_symlinks"], 1)
            self.assertEqual(rb["removed_created_symlinks"], 0)
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), str(old_target))

    def test_per_harness_runtime_telemetry_summaries(self) -> None:
        c = mhr.summarize_claude_usage([{"input_tokens": 100, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 700}])
        self.assertEqual(c["cache_read_ratio"], 0.7)
        x = mhr.summarize_codex_usage([
            {"input_tokens": 1000, "cached_tokens": 800},
            {"input_tokens": 500, "cached_tokens": None, "input_tokens_details": None},
        ])
        self.assertEqual(x["input_tokens"], 1500)
        self.assertEqual(x["cached_tokens"], 800)
        o_empty = mhr.summarize_opencode_usage([])
        self.assertEqual(o_empty["status"], "unmeasured")
        self.assertIsNone(o_empty["cache_read_ratio"])
        o_cache_read = mhr.summarize_opencode_usage([{"prompt_tokens": 1000, "cache_read": 600}])
        self.assertEqual(o_cache_read["cache_read_ratio"], 0.6)
        self.assertEqual(o_cache_read["status"], "measured")

    def test_backup_confidentiality_under_permissive_umask_and_exact_mode_restore(self) -> None:
        import json as json_mod
        import stat as stat_mod

        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            claude_md = home / ".claude" / "CLAUDE.md"
            codex_md = home / ".codex" / "AGENTS.md"
            claude_md.parent.mkdir(parents=True)
            codex_md.parent.mkdir(parents=True)
            claude_md.write_text("# Claude private\n", encoding="utf-8")
            codex_md.write_text("# Codex private\n", encoding="utf-8")
            os.chmod(claude_md, 0o644)
            os.chmod(codex_md, 0o640)

            old_umask = os.umask(0o000)
            try:
                res = sa.apply_sync(home, backups, repo_root=REPO, only=["claude-code", "codex"])
                ts = res["timestamp"]
                bdir = backups / ts
                files_dir = bdir / "files"
                manifest_path = pathlib.Path(res["manifest_path"])
                own_path = sa.default_ownership_path(home)

                # Backup directories must be 0700 independent of umask
                self.assertEqual(stat_mod.S_IMODE(backups.stat().st_mode), 0o700)
                self.assertEqual(stat_mod.S_IMODE(bdir.stat().st_mode), 0o700)
                self.assertEqual(stat_mod.S_IMODE(files_dir.stat().st_mode), 0o700)

                # Manifest, ownership file, and every backup file must be 0600
                self.assertEqual(stat_mod.S_IMODE(manifest_path.stat().st_mode), 0o600)
                self.assertEqual(stat_mod.S_IMODE(own_path.stat().st_mode), 0o600)
                manifest = json_mod.loads(manifest_path.read_text(encoding="utf-8"))
                for rec in manifest["files"]:
                    bf = pathlib.Path(rec["backup_file"])
                    self.assertEqual(stat_mod.S_IMODE(bf.stat().st_mode), 0o600)
                    self.assertIn("mode_before", rec)

                # Mutate modes before rollback to prove rollback restores recorded mode_before
                os.chmod(claude_md, 0o600)
                os.chmod(codex_md, 0o600)
                sa.rollback_sync(backups, ts)
                self.assertEqual(stat_mod.S_IMODE(claude_md.stat().st_mode), 0o644)
                self.assertEqual(stat_mod.S_IMODE(codex_md.stat().st_mode), 0o640)
            finally:
                os.umask(old_umask)


if __name__ == "__main__":
    unittest.main()
