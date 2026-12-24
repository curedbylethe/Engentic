import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEXT = (ROOT / "docs" / "SECURITY-MODEL.md").read_text()


class SecurityModelDocsTest(unittest.TestCase):
    def test_deploy_row_covers_bare_deploy(self):
        self.assertIn("any `deploy` or `promote` command", TEXT)

    def test_branch_protection_sentence_limited_to_force_push(self):
        self.assertNotIn("reject the force push or reset", TEXT)
        self.assertIn("`git reset --hard` is local", TEXT)

    def test_step5_uses_hook_preview_not_doctor_native_report(self):
        self.assertNotIn("reports its native control", TEXT)
        self.assertIn("nothing left to remove", TEXT)
        self.assertIn("prints the backup ID", TEXT)

    def test_antigravity_ask_targets_risky_git_commands(self):
        self.assertNotIn('"ask": ["command(*)"]', TEXT)
        self.assertIn('"command(git push)"', TEXT)
        self.assertIn('"command(git reset)"', TEXT)
        self.assertIn('"command(git clean)"', TEXT)

    def test_antigravity_presets_and_tool_permission_separate(self):
        self.assertIn("Permission presets", TEXT)
        self.assertIn("Turbo", TEXT)
        self.assertIn("sandbox off", TEXT)
        self.assertIn("`toolPermission`", TEXT)

    def test_copilot_no_broad_git_allow_and_denies_resets(self):
        import re

        blocks = re.findall(r"```sh\n(.*?)```", TEXT, re.S)
        self.assertFalse(any("copilot" in b and "--allow-tool" in b for b in blocks))
        self.assertIn("shell(git reset)", TEXT)
        self.assertIn("shell(git clean)", TEXT)
        self.assertNotIn("#### Muse Copilot CLI", TEXT)
        self.assertIn("#### GitHub Copilot CLI", TEXT)

    def test_copilot_local_sandboxing_documented(self):
        self.assertIn("using-local-sandboxing", TEXT)
        self.assertNotIn("documents no OS sandbox for Copilot CLI", TEXT)

    def test_codex_rules_cover_clean_reset_and_rm_spellings(self):
        self.assertIn('prefix_rule(pattern=["git", "clean"]', TEXT)
        self.assertIn('prefix_rule(pattern=["git", "reset"], decision="prompt"', TEXT)
        self.assertIn('["-rf", "-fr"', TEXT)
        self.assertIn("experimental", TEXT)
        self.assertIn("Restart Codex", TEXT)
        self.assertIn("safely split", TEXT)

    def test_claude_ask_covers_clean_reset_rm_and_sandbox_keys(self):
        self.assertIn("Bash(git clean *)", TEXT)
        self.assertIn("Bash(git reset *)", TEXT)
        self.assertIn("Bash(rm *)", TEXT)
        self.assertIn('"sandbox" : {', TEXT.replace('"sandbox": {', '"sandbox" : {'))
        self.assertIn("allowUnsandboxedCommands", TEXT)
        self.assertIn("failIfUnavailable", TEXT)

    def test_pi_extension_path_and_no_ui_block(self):
        self.assertIn("~/.pi/agent/extensions/", TEXT)
        self.assertIn("ctx.hasUI", TEXT)

    def test_cursor_limits_named(self):
        self.assertIn("Not a security boundary", TEXT)
        self.assertIn("docs.grok.com", TEXT)
        self.assertIn("deprecated", TEXT)

    def test_antigravity_hooks_fail_open_stated(self):
        self.assertIn("fail open", TEXT)

    def test_opencode_rm_coverage_both_shapes(self):
        self.assertIn('"resource": "rm *"', TEXT)
        self.assertIn('"rm *": "deny"', TEXT)

    def test_external_tool_pins_and_rider_scope(self):
        self.assertIn("20ea4d5fd1746cdf9d7219cc7f6ead969005c53e", TEXT)
        self.assertIn("47408b1994099a3c42dbb849e95d225dbfabaf2b", TEXT)
        self.assertIn("d1c5b176507ba83a830a5f70ded51e3ef51e054b", TEXT)
        self.assertIn("acting on behalf", TEXT)


if __name__ == "__main__":
    unittest.main()
