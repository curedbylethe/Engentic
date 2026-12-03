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

    def test_per_harness_runtime_telemetry_summaries(self) -> None:
        c = mhr.summarize_claude_usage([{"input_tokens": 100, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 700}])
        self.assertEqual(c["cache_read_ratio"], 0.7)
        x = mhr.summarize_codex_usage([{"input_tokens": 1000, "cached_tokens": 800}])
        self.assertEqual(x["cache_read_ratio"], 0.8)
        o = mhr.summarize_opencode_usage([])
        self.assertEqual(o["status"], "unmeasured")
        self.assertIsNone(o["cache_read_ratio"])


if __name__ == "__main__":
    unittest.main()
