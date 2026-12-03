import importlib.util
import pathlib
import tempfile
import unittest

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
    def test_dry_run_apply_and_rollback_restore_exact_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude" / "skills").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".config" / "opencode").mkdir(parents=True)

            orig = "# Old 14KB Rules\nlegacy content\n"
            c_md = home / ".claude" / "CLAUDE.md"
            x_md = home / ".codex" / "AGENTS.md"
            o_md = home / ".config" / "opencode" / "AGENTS.md"
            for f in (c_md, x_md, o_md):
                f.write_text(orig, encoding="utf-8")

            dead = home / ".claude" / "skills" / "broken-skill"
            dead.symlink_to(home / "nonexistent")

            # Dry-run writes nothing
            plan = sa.plan_sync(home, repo_root=REPO)
            self.assertEqual(len(plan["writes"]), 3)
            self.assertEqual(len(plan["remove_broken_symlinks"]), 1)
            self.assertEqual(c_md.read_text(), orig)
            self.assertTrue(dead.is_symlink())

            # Apply updates files, removes broken link, records backup
            applied = sa.apply_sync(home, backups, repo_root=REPO)
            self.assertEqual(applied["applied_files"], 3)
            self.assertEqual(applied["removed_symlinks"], 1)
            self.assertIn("Universal Engineering Core Rules", c_md.read_text())
            self.assertFalse(dead.is_symlink())

            # Rollback restores exact pre-change content and symlink
            rolled = sa.rollback_sync(backups, applied["timestamp"])
            self.assertEqual(rolled["restored_files"], 3)
            self.assertEqual(rolled["restored_symlinks"], 1)
            self.assertEqual(c_md.read_text(), orig)
            self.assertEqual(x_md.read_text(), orig)
            self.assertEqual(o_md.read_text(), orig)
            self.assertTrue(dead.is_symlink())

            # Two back-to-back apply_sync runs produce distinct backup timestamps
            first = sa.apply_sync(home, backups, repo_root=REPO)
            c_md.write_text("# modified again\n", encoding="utf-8")
            second = sa.apply_sync(home, backups, repo_root=REPO)
            self.assertNotEqual(first["timestamp"], second["timestamp"])
            self.assertTrue((backups / first["timestamp"] / "manifest.json").is_file())
            self.assertTrue((backups / second["timestamp"] / "manifest.json").is_file())

    def test_preflight_blocks_partial_update_when_second_target_is_directory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            (home / ".codex" / "AGENTS.md").mkdir(parents=True)  # directory in place of file!
            c_md = home / ".claude" / "CLAUDE.md"
            c_md.write_text("original claude rules\n", encoding="utf-8")

            with self.assertRaises(IsADirectoryError):
                sa.apply_sync(home, backups, repo_root=REPO)
            # First target MUST remain untouched
            self.assertEqual(c_md.read_text(), "original claude rules\n")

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

            orig_write_bytes = pathlib.Path.write_bytes
            calls = {"n": 0}

            def fail_on_second(self_path, data):
                calls["n"] += 1
                if self_path == x_md:
                    raise OSError("simulated disk error on second target")
                return orig_write_bytes(self_path, data)

            pathlib.Path.write_bytes = fail_on_second
            try:
                with self.assertRaises(OSError):
                    sa.apply_sync(home, backups, repo_root=REPO)
            finally:
                pathlib.Path.write_bytes = orig_write_bytes

            # Manifest must already exist on disk and rollback must cleanly restore first file
            manifests = list(backups.glob("*/manifest.json"))
            self.assertEqual(len(manifests), 1)
            ts = manifests[0].parent.name
            rolled = sa.rollback_sync(backups, ts)
            self.assertEqual(rolled["restored_files"], 1)
            self.assertEqual(c_md.read_text(), "orig claude\n")
            self.assertEqual(x_md.read_text(), "orig codex\n")

    def test_rollback_refuses_post_sync_edits_unless_forced(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude").mkdir(parents=True)
            c_md = home / ".claude" / "CLAUDE.md"
            c_md.write_text("orig\n", encoding="utf-8")

            applied = sa.apply_sync(home, backups, repo_root=REPO)
            # User edits file after sync
            c_md.write_text("user manual post-sync edit\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, applied["timestamp"])
            self.assertEqual(c_md.read_text(), "user manual post-sync edit\n")

            # Explicit --force allows rollback
            self.assertEqual(
                sa.main(["--home", str(home), "--backup-root", str(backups), "--rollback", applied["timestamp"], "--force"]),
                0,
            )
            self.assertEqual(c_md.read_text(), "orig\n")

    def test_sync_cli_dry_run_default_and_explicit_apply(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            (home / ".claude").mkdir(parents=True)
            (home / ".claude" / "CLAUDE.md").write_text("legacy\n", encoding="utf-8")
            self.assertEqual(sa.main(["--home", str(home)]), 0)
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(), "legacy\n")
            self.assertEqual(sa.main(["--home", str(home), "--apply"]), 0)
            self.assertIn("Universal Engineering Core Rules", (home / ".claude" / "CLAUDE.md").read_text())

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


if __name__ == "__main__":
    unittest.main()
