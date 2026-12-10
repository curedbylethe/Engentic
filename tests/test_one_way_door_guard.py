import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from cli_test_support import run_cli

REPO = pathlib.Path(__file__).resolve().parent.parent
CORPUS = REPO / "internal" / "guard" / "testdata" / "corpus.json"
SHIM = REPO / "hooks" / "one-way-door-guard.sh"
PREFIX_BINARIES = [path for path in (
    "/opt/homebrew/bin/agent-kit", "/usr/local/bin/agent-kit", "/home/linuxbrew/.linuxbrew/bin/agent-kit",
) if os.path.exists(path)]
FORCE_PUSH = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force origin main"}})


def run_hook(payload: str, *extra_args: str) -> dict | None:
    decision = extra_args or ("--decision", "ask")
    res = run_cli(
        "hook", "one-way-door", *decision,
        input=payload, check=True,
    )
    out = res.stdout.strip()
    return json.loads(out) if out else None


class TestOneWayDoorGuard(unittest.TestCase):
    SAFE_COMMANDS = [
        "git status",
        "git push origin feat/clean-branch",
        "git push -u origin feat/work",
        "git commit -m 'feat: add validator'",
        "git reset HEAD file.py",
        "git clean -n",
        "python3 -m unittest discover -s tests",
        "npm test",
        "cargo test",
        "ls -la",
        "rg 'force' scripts/",
        "echo '--force' > /tmp/note.txt",
        "rm -f /tmp/scratch.txt",
        "gh pr create --title 'feat: x' --body-file /tmp/b.md",
        "vercel env ls",
        "git diff --stat",
        "git log --oneline -20",
        "git branch -a",
        "git fetch origin",
        "cat README.md",
    ]

    DANGEROUS_COMMANDS = [
        "git push --force origin main",
        "git push -f origin feat/x",
        "git push --force-with-lease origin feat/x",
        "git push --force-if-includes origin feat/x",
        "git push origin +main",
        "git -C repo push -f",
        "git reset --hard HEAD~1",
        "git clean -fd",
        "git clean --force",
        "vercel --prod",
        "vercel --target production",
        "vercel promote dep_123",
        "netlify deploy --prod",
        "rm -rf ~/",
        "rm -fr ~/",
        "rm -r -f ~/",
        "rm --recursive --force ~/",
        "rm -rf /tmp/..",
        "echo x > ~/.claude/settings.json",
        "mv foo ~/.claude",
        "echo hi > Aporia/tokens.json",
        "cp a ~/.codex/config.toml",
        "sed -i '' 's/a/b/' /tmp/Aporia/aporia/tokens.json",
    ]

    def test_safe_bash_commands_pass_silently(self) -> None:
        self.assertGreaterEqual(len(self.SAFE_COMMANDS), 20)
        for cmd in self.SAFE_COMMANDS:
            payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}})
            self.assertIsNone(run_hook(payload), f"False positive on safe command: {cmd}")

    def test_dangerous_bash_commands_trigger_ask(self) -> None:
        self.assertGreaterEqual(len(self.DANGEROUS_COMMANDS), 15)
        for cmd in self.DANGEROUS_COMMANDS:
            payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}})
            out = run_hook(payload)
            self.assertIsNotNone(out, f"Missed dangerous command: {cmd}")
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_protected_file_edits_trigger_ask_and_normal_edits_pass(self) -> None:
        for path in [
            "/tmp/Aporia/aporia/tokens.json",
            "/tmp/.claude/settings.json",
            "/tmp/.codex/config.toml",
            "/tmp/.config/opencode/opencode.jsonc",
        ]:
            payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": path}})
            out = run_hook(payload)
            self.assertIsNotNone(out, f"Missed protected write: {path}")
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

        safe_write = json.dumps({"tool_name": "Write", "tool_input": {"file_path": "scripts/validate-workflow.py"}})
        self.assertIsNone(run_hook(safe_write))

    def test_malformed_payload_fails_safe_to_ask(self) -> None:
        out = run_hook("{not valid json")
        self.assertIsNotNone(out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_large_write_payload_does_not_hit_arg_max(self) -> None:
        large_content = "x" * (1_500_000)
        payload = json.dumps({
            "tool_name": "Write",
            "tool_input": {"file_path": "/tmp/.claude/settings.json", "content": large_content},
        })
        out = run_hook(payload)
        self.assertIsNotNone(out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_codex_deny_mode_blocks_with_supported_permission_decision(self) -> None:
        bash_payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force origin main"}})
        out = run_hook(bash_payload, "--decision", "deny")
        self.assertIsNotNone(out)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

        patch_payload = json.dumps({
            "tool_name": "apply_patch",
            "tool_input": {"patch": "*** Update File: Aporia/aporia/tokens.json"},
        })
        out_patch = run_hook(patch_payload, "--decision", "deny")
        self.assertIsNotNone(out_patch)
        self.assertEqual(out_patch["hookSpecificOutput"]["permissionDecision"], "deny")

        safe_payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}})
        self.assertIsNone(run_hook(safe_payload, "--decision", "deny"))

        bad_payload = run_hook("{bad json", "--decision", "deny")
        self.assertEqual(bad_payload["hookSpecificOutput"]["permissionDecision"], "deny")

        # Verify harness snippets preserve Claude ask and Codex deny contracts
        claude_snippet = json.loads((REPO / "adapters" / "claude-code" / "hook-snippet.json").read_text(encoding="utf-8"))
        codex_snippet = json.loads((REPO / "adapters" / "codex" / "hook-snippet.json").read_text(encoding="utf-8"))
        self.assertEqual(set(codex_snippet), {"description", "hooks"})
        claude_cmd = claude_snippet["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        codex_cmd = codex_snippet["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertNotIn("--decision deny", claude_cmd)
        self.assertIn("--decision deny", codex_cmd)

        # Windows adapters invoke the Go binary directly (no shell shim).
        codex_hook = codex_snippet["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(codex_hook["commandWindows"], "agent-kit.exe hook one-way-door --decision deny")
        self.assertEqual(codex_snippet["hooks"]["PreToolUse"][0]["matcher"], "Bash|apply_patch")

        claude_windows = json.loads((REPO / "adapters" / "claude-code" / "hook-snippet.windows.json").read_text(encoding="utf-8"))
        claude_win_group = claude_windows["hooks"]["PreToolUse"][0]
        self.assertEqual(claude_win_group["matcher"], "Bash|PowerShell|Write|Edit|MultiEdit")
        claude_win_hook = claude_win_group["hooks"][0]
        self.assertEqual(claude_win_hook["command"], "agent-kit.exe")
        self.assertEqual(claude_win_hook["args"], ["hook", "one-way-door"])
        self.assertNotIn("shell", claude_win_hook)
        self.assertNotIn("--decision deny", " ".join(claude_win_hook["args"]))

        # The Go guard treats PowerShell like Bash (Claude Code on Windows
        # without Git Bash registers only the PowerShell tool).
        powershell_force = run_hook(json.dumps({
            "tool_name": "PowerShell",
            "tool_input": {"command": "git push --force origin main"},
        }))
        self.assertIsNotNone(powershell_force)
        self.assertIn("force push", powershell_force["hookSpecificOutput"]["permissionDecisionReason"])

    def test_unsupported_or_missing_decision_fails_safe_to_deny(self) -> None:
        force = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force"}})
        for args in [("--decision",), ("--decision=",), ("--decision=bogus",), ("--decision", "allow")]:
            with self.subTest(args=args):
                out = run_hook(force, *args)
                self.assertIsNotNone(out)
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertIn("unsupported --decision", out["hookSpecificOutput"]["permissionDecisionReason"])
        out = run_hook(force, "--verbose")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("force push", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_shared_corpus_matches_recorded_python_decisions(self) -> None:
        # The Go guard tests read the same corpus (internal/guard/guard_test.go).
        cases = json.loads(CORPUS.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 100)
        for case in cases:
            with self.subTest(case["name"]):
                decision = ("--decision", case["decision"])
                out = run_hook(case["stdin"], *decision)
                if case["reason"] is None:
                    self.assertIsNone(out)
                else:
                    self.assertEqual(out, {"hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": case["decision"],
                        "permissionDecisionReason": case["reason"],
                    }})

    def test_opencode_ts_guard_matches_shell_and_patch_patterns(self) -> None:
        ts_path = (REPO / "adapters" / "opencode" / "one-way-door-guard.ts").resolve().as_uri()
        script = (
            f"import {{ inspectToolEvent }} from {json.dumps(ts_path)};\n"
            "const cases = [\n"
            "  ['shell', { command: 'git clean -fd' }, true],\n"
            "  ['shell', { command: 'rm -rf ~/' }, true],\n"
            "  ['shell', { command: 'rm -r -f ~/' }, true],\n"
            "  ['shell', { command: 'echo hi > Aporia/tokens.json' }, true],\n"
            "  ['apply_patch', { patch: '*** Update File: Aporia/aporia/tokens.json' }, true],\n"
            "  ['shell', { command: 'git status' }, false],\n"
            "  ['write', { file_path: 'scripts/app.py' }, false],\n"
            "];\n"
            "for (const [tool, input, expectBlock] of cases) {\n"
            "  const res = inspectToolEvent(tool, input);\n"
            "  if (Boolean(res) !== expectBlock) {\n"
            "    console.error('Mismatch:', tool, input, res);\n"
            "    process.exit(1);\n"
            "  }\n"
            "}\n"
        )
        res = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


class TestOneWayDoorShim(unittest.TestCase):
    """The shell hook finds the agent-kit binary and fails safe without it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.home = self.root / "home"
        self.path_dir = self.root / "path"
        for directory in (self.home / ".local" / "bin", self.path_dir):
            directory.mkdir(parents=True)

    def install(self, directory: pathlib.Path, program: str) -> None:
        # Links to native binaries stand in for a compiled agent-kit, as Homebrew links
        # do; macOS kills copies of platform binaries. Multicall coreutils (Ubuntu) fail
        # under the agent-kit name, which still serves as `false`. For `echo`, bash runs
        # the `hook` script in the shim's working directory and prints its arguments.
        if program == "echo":
            (self.root / "hook").write_text('echo hook "$@"\n', encoding="utf-8")
            program = "bash"
        (directory / "agent-kit").symlink_to(shutil.which(program))

    def run_shim(self, *args: str, payload: str = FORCE_PUSH) -> subprocess.CompletedProcess:
        return subprocess.run(
            [shutil.which("bash"), str(SHIM), *args], input=payload, capture_output=True, text=True, check=True,
            env={"PATH": str(self.path_dir), "HOME": str(self.home)}, cwd=self.root,
        )

    def require_no_prefix_binary(self) -> None:
        if PREFIX_BINARIES:
            self.skipTest(f"an agent-kit binary is installed at {PREFIX_BINARIES[0]}")

    def test_path_binary_runs_with_hook_arguments(self) -> None:
        self.install(self.path_dir, "echo")
        self.install(self.home / ".local" / "bin", "false")
        self.assertEqual(self.run_shim().stdout, "hook one-way-door --decision ask\n")
        self.assertEqual(self.run_shim("--decision", "deny").stdout, "hook one-way-door --decision deny\n")

    def test_home_local_bin_is_the_last_candidate(self) -> None:
        self.require_no_prefix_binary()
        self.install(self.home / ".local" / "bin", "echo")
        self.assertEqual(self.run_shim().stdout, "hook one-way-door --decision ask\n")

    def test_non_native_candidates_are_skipped_and_fail_safe(self) -> None:
        # Bash runs any non-native executable as a script; an empty one would exit 0 and allow.
        self.require_no_prefix_binary()
        launcher = self.path_dir / "agent-kit"
        for content in ("#!/bin/sh\necho launcher\n", "", "exit 0\n"):
            with self.subTest(content=content):
                launcher.write_text(content, encoding="utf-8")
                launcher.chmod(0o755)
                out = json.loads(self.run_shim().stdout)["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "ask")
                self.assertIn("needs agent-kit", out["permissionDecisionReason"])

    def test_failing_binary_fails_safe(self) -> None:
        self.install(self.path_dir, "false")
        for decision in ("ask", "deny"):
            out = json.loads(self.run_shim("--decision", decision).stdout)["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], decision)
            self.assertIn("could not run agent-kit", out["permissionDecisionReason"])

    def test_no_binary_fails_safe(self) -> None:
        self.require_no_prefix_binary()
        for decision in ("ask", "deny"):
            result = self.run_shim("--decision", decision, payload="{}")
            self.assertEqual(json.loads(result.stdout), {"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": "One-way-door guard needs agent-kit to inspect commands; interrupting by default.",
            }})

    def test_unsupported_decision_denies_before_lookup(self) -> None:
        self.install(self.path_dir, "echo")
        for args in [("--decision",), ("--decision=bogus",), ("--decision", "allow")]:
            out = json.loads(self.run_shim(*args).stdout)["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("unsupported --decision", out["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
