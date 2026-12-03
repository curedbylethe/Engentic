import importlib.util
import json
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


ah = _load("audit_harness", "scripts/audit-harness.py")


class TestAuditHarness(unittest.TestCase):
    def test_strip_jsonc_handles_comments_trailing_commas_and_urls(self) -> None:
        raw = """{
          // line comment
          "url": "https://example.com/a//b/*not-a-comment*/",
          /* block
             comment */
          "items": [1, 2, ],
        }"""
        parsed = json.loads(ah.strip_jsonc(raw))
        self.assertEqual(parsed["url"], "https://example.com/a//b/*not-a-comment*/")
        self.assertEqual(parsed["items"], [1, 2])
        with self.assertRaises(ValueError):
            ah.strip_jsonc('{"a": 1 /* unclosed block comment')

    def test_static_audit_flags_broken_links_nested_mcp_and_downloads(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            # Claude broken symlink + UserPromptSubmit
            (home / ".claude" / "skills").mkdir(parents=True)
            (home / ".claude" / "skills" / "dead-link").symlink_to(home / "missing-target")
            (home / ".claude" / "settings.json").write_text(
                json.dumps({"hooks": {"UserPromptSubmit": []}, "enabledPlugins": {"frontend-design@x": True}})
            )
            # Codex stale Downloads path in command field
            (home / ".codex").mkdir(parents=True)
            (home / ".codex" / "config.toml").write_text(
                '[mcp_servers.design]\ncommand = "/Users/x/Downloads/tool/bin"\nargs = []\n'
            )
            # OpenCode JSONC with comments + nested mcp.servers + singular plugin opencode-dcp
            (home / ".config" / "opencode").mkdir(parents=True)
            (home / ".config" / "opencode" / "opencode.jsonc").write_text(
                '// comment\n{"mcp": {"codegraph": {}, "servers": {"codegraph": {},}}, "plugins": [], "plugin": ["opencode-dcp"]}\n'
            )

            report = ah.run_audit(home)
            by_h = {h["harness"]: h["findings"] for h in report["harnesses"]}
            self.assertTrue(any(f["check"] == "broken-symlinks" for f in by_h["claude-code"]))
            self.assertTrue(any(f["kind"] == "runtime-unmeasured" for f in by_h["claude-code"]))
            self.assertTrue(any(f["check"] == "stale-downloads-path" for f in by_h["codex"]))
            self.assertTrue(any(f["check"] == "nested-mcp-servers" for f in by_h["opencode"]))
            self.assertTrue(any(f["check"] == "dual-plugin-keys" for f in by_h["opencode"]))
            self.assertTrue(any(f["check"] == "dynamic-context-pruning" for f in by_h["opencode"]))
            # CLI --json must still exit non-zero on FAIL findings
            self.assertEqual(ah.main(["--home", str(home), "--json"]), 1)


if __name__ == "__main__":
    unittest.main()
