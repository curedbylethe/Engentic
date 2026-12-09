"""Compare the public audit commands with their Python references."""

import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from capture_cli_goldens import snapshot
from cli_test_support import REPO, run_cli


class TestAuditCLI(unittest.TestCase):
    def assert_audit_matches(self, args, *, json_output, status=0, **kwargs):
        if json_output:
            args = (*args, "--json")
        expected = run_cli(*args, baseline=True, **kwargs)
        actual = run_cli(*args, **kwargs)
        self.assertEqual(expected.returncode, status, expected.stderr)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)
        self.assertEqual(actual.stderr, expected.stderr)
        if json_output:
            self.assertEqual(json.loads(actual.stdout), json.loads(expected.stdout))
        else:
            self.assertEqual(actual.stdout, expected.stdout)

    def test_harness_reports_match(self):
        with tempfile.TemporaryDirectory() as temp:
            home = pathlib.Path(temp).resolve() / "home"
            home.mkdir()
            args = ("audit", "--home", str(home))
            for json_output in (False, True):
                self.assert_audit_matches(args, json_output=json_output, cwd=home)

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
            for json_output in (False, True):
                self.assert_audit_matches(args, json_output=json_output, status=1, cwd=home)
            self.assertEqual(snapshot(home), before)

    def test_environment_reports_match(self):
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
            expected_command = (sys.executable, str(REPO / "scripts" / "audit-agent-env.py"))

            before = snapshot(repo)
            for name, script in (
                ("absent", None),
                ("offline", "echo 'daemon offline' >&2\nexit 1\n"),
                ("online", 'if [ "$1" = status ]; then\n  echo ready\nelse\n  echo "review list"\nfi\n'),
            ):
                with self.subTest(wok=name):
                    if script:
                        wok.write_text("#!/bin/sh\n" + script)
                        wok.chmod(0o755)
                    for json_output in (False, True):
                        python_args = ["repo", "missing"] + (["--json"] if json_output else [])
                        self.assert_audit_matches(
                            ("audit", "env", "repo", "missing"),
                            json_output=json_output,
                            cwd=root,
                            env=env,
                            python_command=expected_command,
                            python_args=python_args,
                        )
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
            self.assert_audit_matches(
                ("audit", "--home", str(root / "link" / "..")),
                json_output=True,
                status=1,
            )

    def test_environment_finds_system_git_when_path_is_unset(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = pathlib.Path(temp).resolve()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            env = dict(os.environ)
            env.pop("PATH", None)
            self.assert_audit_matches(
                ("audit", "env"),
                json_output=True,
                cwd=repo,
                env=env,
                python_command=(sys.executable, str(REPO / "scripts" / "audit-agent-env.py")),
                python_args=["--json"],
            )
