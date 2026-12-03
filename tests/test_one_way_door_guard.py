import json
import pathlib
import subprocess
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
HOOK = REPO / "hooks" / "one-way-door-guard.sh"


def run_hook(payload: str) -> dict | None:
    res = subprocess.run(
        ["bash", str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        check=True,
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


if __name__ == "__main__":
    unittest.main()
