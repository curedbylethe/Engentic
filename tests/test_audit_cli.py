"""Black-box tests for the public `agent-kit audit` and `agent-kit audit env` commands."""

import json
import os
import pathlib
import shlex
import shutil
import subprocess
import tempfile
import unittest

from capture_cli_goldens import snapshot
from cli_test_support import run_cli


class TestAuditCLI(unittest.TestCase):
    def test_harness_reports_clean_and_findings(self):
        with tempfile.TemporaryDirectory() as temp:
            home = pathlib.Path(temp).resolve() / "home"
            home.mkdir()
            args = ("audit", "--home", str(home))
            clean_text = run_cli(*args, cwd=home)
            self.assertEqual(clean_text.returncode, 0, clean_text.stderr)
            self.assertIn("Static config checks only.", clean_text.stdout)
            clean_json = run_cli(*args, "--json", cwd=home)
            self.assertEqual(clean_json.returncode, 0, clean_json.stderr)
            clean_data = json.loads(clean_json.stdout)
            self.assertFalse(any(f["severity"] == "FAIL" for h in clean_data["harnesses"] for f in h["findings"]))

            claude = home / ".claude"
            codex = home / ".codex"
            opencode = home / ".config" / "opencode"
            (claude / "skills").mkdir(parents=True)
            codex.mkdir()
            opencode.mkdir(parents=True)
            (claude / "skills" / "z-missing").symlink_to("missing")
            (claude / "skills" / "a-missing").symlink_to("missing")
            (claude / "CLAUDE.md").write_text("ü" * 3001, encoding="utf-8")
            (claude / "settings.json").write_text(
                '/* comment */ {"enabledPlugins": {"superpowers@market": true, '
                '"frontend-design@market": true,}, "hooks": {"UserPromptSubmit": [],},}\n'
            )
            (codex / "config.toml").write_text(
                'model_provider = "proxy"\n[mcp_servers.z]\ncommand = "node"\n'
                'args = ["/tmp/Downloads/z"]\n[mcp_servers.a.env]\nTOOL = "/tmp/Downloads/a"\n'
            )
            (codex / "hooks.json").write_text('{"hooks": {"UserPromptSubmit": []}}')
            (opencode / "opencode.jsonc").write_text(
                '// comment\n{"mcp": {"server": {}, "servers": {"server": {},}}, '
                '"plugins": [], "plugin": ["https://example.invalid/opencode-dcp"]}'
            )

            before = snapshot(home)
            text_res = run_cli(*args, cwd=home)
            self.assertEqual(text_res.returncode, 1, text_res.stderr)
            self.assertIn("broken-symlinks", text_res.stdout)

            json_res = run_cli(*args, "--json", cwd=home)
            self.assertEqual(json_res.returncode, 1, json_res.stderr)
            report = json.loads(json_res.stdout)
            by_h = {h["harness"]: h["findings"] for h in report["harnesses"]}
            self.assertTrue(any(f["check"] == "broken-symlinks" for f in by_h["claude-code"]))
            self.assertTrue(any(f["kind"] == "runtime-unmeasured" for f in by_h["claude-code"]))
            self.assertTrue(any(f["check"] == "stale-downloads-path" for f in by_h["codex"]))
            self.assertTrue(any(f["check"] == "nested-mcp-servers" for f in by_h["opencode"]))
            self.assertTrue(any(f["check"] == "dual-plugin-keys" for f in by_h["opencode"]))
            self.assertTrue(any(f["check"] == "dynamic-context-pruning" for f in by_h["opencode"]))
            self.assertEqual(snapshot(home), before)

    def test_environment_reports_with_absent_offline_and_online_wok(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp).resolve()
            repo = root / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / ".worktrees" / "local").mkdir(parents=True)
            (repo / ".worktrees" / ".ignored").mkdir()
            (repo / ".codegraph").mkdir()
            for name in ("codegraph.db", "index.lock", "writer.pid", "daemon.sock"):
                (repo / ".codegraph" / name).touch()

            commands = root / "commands"
            commands.mkdir()
            git = shutil.which("git")
            git_wrapper = commands / "git"
            git_wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(git)} "$@"\n')
            git_wrapper.chmod(0o755)
            env = dict(os.environ, PATH=str(commands))
            wok = commands / "wok"

            before = snapshot(repo)
            for name, script, expect_online in (
                ("absent", None, False),
                ("offline", "echo 'daemon offline' >&2\nexit 1\n", False),
                ("online", 'if [ "$1" = status ]; then\n  echo ready\nelse\n  echo "review list"\nfi\n', True),
            ):
                with self.subTest(wok=name):
                    if script:
                        wok.write_text("#!/bin/sh\n" + script)
                        wok.chmod(0o755)
                    text_res = run_cli("audit", "env", "repo", "missing", cwd=root, env=env)
                    self.assertEqual(text_res.returncode, 0, text_res.stderr)
                    self.assertIn("== watch-out-kitty (wok) ::", text_res.stdout)

                    json_res = run_cli("audit", "env", "repo", "missing", "--json", cwd=root, env=env)
                    self.assertEqual(json_res.returncode, 0, json_res.stderr)
                    payload = json.loads(json_res.stdout)
                    self.assertEqual(payload["wok"]["available"], script is not None)
                    self.assertEqual(payload["wok"]["online"], expect_online)
                    repo_info = payload["repos"][0]
                    self.assertEqual(repo_info["codegraph_locks"], ["daemon.sock", "index.lock", "writer.pid"])
                    self.assertEqual(repo_info["extra_worktree_dirs"][0]["entries"], ["local"])
                    self.assertEqual(payload["repos"][1]["worktrees"], [])
            self.assertEqual(snapshot(repo), before)

    def test_harness_keeps_parent_segment_after_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            home = root / "home"
            (home / "inside").mkdir(parents=True)
            (root / "link").symlink_to(home / "inside")
            (home / ".codex").mkdir()
            (home / ".codex" / "config.toml").write_text(
                '[mcp_servers.tool]\ncommand = "/tmp/Downloads/tool"\n'
            )
            res = run_cli("audit", "--home", str(root / "link" / ".."), "--json")
            self.assertEqual(res.returncode, 1, res.stderr)
            report = json.loads(res.stdout)
            codex = next(h for h in report["harnesses"] if h["harness"] == "codex")
            self.assertTrue(any(f["check"] == "stale-downloads-path" for f in codex["findings"]))

    def test_environment_finds_system_git_when_path_is_unset(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = pathlib.Path(temp).resolve()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            env = dict(os.environ)
            env.pop("PATH", None)
            res = run_cli("audit", "env", "--json", cwd=repo, env=env)
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads(res.stdout)
            self.assertEqual(len(payload["repos"][0]["worktrees"]), 1)
            self.assertNotIn("error", payload["repos"][0])
