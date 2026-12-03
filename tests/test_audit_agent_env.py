import importlib.util
import pathlib
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


env_mod = _load("audit_agent_env", "scripts/audit-agent-env.py")


class TestAuditAgentEnv(unittest.TestCase):
    def test_wok_online_and_offline_handling(self) -> None:
        def fake_offline(cmd, **kwargs):
            return SimpleNamespace(returncode=1, stdout="", stderr="wok: cannot connect to daemon")

        def fake_online(cmd, **kwargs):
            if cmd[1] == "status":
                return SimpleNamespace(returncode=0, stdout="CPU 12% RAM 40%", stderr="")
            return SimpleNamespace(returncode=0, stdout="(no current suggestions)", stderr="")

        orig_which = env_mod.shutil.which
        try:
            env_mod.shutil.which = lambda _: "/usr/local/bin/wok"
            off = env_mod.query_wok(runner=fake_offline)
            self.assertTrue(off["available"])
            self.assertFalse(off["online"])
            self.assertIn("cannot connect", off["status"])

            on = env_mod.query_wok(runner=fake_online)
            self.assertTrue(on["online"])
            self.assertIn("CPU 12%", on["status"])
        finally:
            env_mod.shutil.which = orig_which

    def test_scan_repo_worktrees_and_codegraph_locks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r = pathlib.Path(td) / "sample"
            r.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=r, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.invalid"], cwd=r, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=r, check=True)
            (r / "a.txt").write_text("hi\n")
            subprocess.run(["git", "add", "."], cwd=r, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=r, check=True)
            (r / ".claude" / "worktrees" / "wt-1").mkdir(parents=True)
            (r / ".codegraph").mkdir()
            (r / ".codegraph" / "index.lock").write_text("123")
            (r / ".codegraph" / "writer.pid").write_text("456")
            (r / ".codegraph" / "daemon.sock").write_text("")

            res = env_mod.scan_repo_worktrees(r)
            self.assertEqual(len(res["worktrees"]), 1)
            self.assertEqual(res["extra_worktree_dirs"][0]["entries"], ["wt-1"])
            self.assertEqual(res["codegraph_locks"], ["daemon.sock", "index.lock", "writer.pid"])


if __name__ == "__main__":
    unittest.main()
