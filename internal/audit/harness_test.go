package audit

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestHarnessFindingsAndOrder(t *testing.T) {
	home := t.TempDir()
	writeHarnessFixture(t, home, ".claude/CLAUDE.md", strings.Repeat("x", 6001))
	writeHarnessFixture(t, home, ".claude/settings.json", `{
	  // sample settings
	  "enabledPlugins": {"frontend-design@test": true, "superpowers@test": 1},
	  "hooks": {"UserPromptSubmit": [],},
	}`)
	skills := filepath.Join(home, ".claude", "skills")
	if err := os.Mkdir(skills, 0700); err != nil {
		t.Fatal(err)
	}
	for link, target := range map[string]string{"z": "missing", "a": "missing", "working": "../CLAUDE.md"} {
		if err := os.Symlink(target, filepath.Join(skills, link)); err != nil {
			t.Fatal(err)
		}
	}
	writeHarnessFixture(t, home, ".codex/AGENTS.md", strings.Repeat("x", 6000))
	writeHarnessFixture(t, home, ".codex/config.toml", `
model_provider = "example"
[mcp_servers.z]
command = "/home/person/Downloads/tool"
[mcp_servers.a]
args = ["/home/person/Downloads/tool"]
[mcp_servers.b.env]
PATH = "/home/person/Downloads/tool"
`)
	writeHarnessFixture(t, home, ".codex/hooks.json", `{"hooks": {"UserPromptSubmit": []}}`)
	writeHarnessFixture(t, home, ".config/opencode/AGENTS.md", strings.Repeat("x", 6002))
	writeHarnessFixture(t, home, ".config/opencode/opencode.jsonc", `/* header */
{"mcp":{"servers":{"z":{},"a":{}}, "z":{}, "a":{}}, "plugins":[], "plugin":[["opencode-dcp",{}]],}
`)

	report, err := Harness(home)
	if err != nil {
		t.Fatal(err)
	}
	if !report.Failed() {
		t.Fatal("expected failed report")
	}
	var out strings.Builder
	if err := report.WriteText(&out); err != nil {
		t.Fatal(err)
	}
	want := `Static config checks only. Runtime tool-discovery and KV-cache metrics must be measured separately per harness.

== claude-code (instructions: 6001 B) ==
  SEVERITY  KIND                CHECK               DETAIL
  WARN      static              instruction-size    CLAUDE.md is 6001 bytes (>6000B); candidate for modular slimming (measure runtime impact before applying).
  FAIL      static              broken-symlinks     Broken skill symlinks in .claude/skills: a, z
  INFO      static              aporia-precedence   frontend-design plugin enabled (retain for unrelated projects; enforce upstream aporia-design precedence in Aporia-opted repos).
  WARN      static              workflow-overlap    superpowers plugin overlaps personal 6-skill lifecycle.
  WARN      runtime-unmeasured  prompt-submit-hook  UserPromptSubmit hook configured; measure actual Claude cache_read_input_tokens impact at runtime before concluding cache loss.

== codex (instructions: 6000 B) ==
  SEVERITY  KIND                CHECK                 DETAIL
  FAIL      static              stale-downloads-path  Codex MCP 'a' references a /Downloads/ path.
  FAIL      static              stale-downloads-path  Codex MCP 'b' references a /Downloads/ path.
  FAIL      static              stale-downloads-path  Codex MCP 'z' references a /Downloads/ path.
  INFO      runtime-unmeasured  proxy-cache           Custom model_provider configured; measure actual Responses API cached_tokens ratio at runtime.
  WARN      runtime-unmeasured  prompt-submit-hook    Codex UserPromptSubmit hook present; verify runtime prefix stability separately from Claude Code.

== opencode (instructions: 6002 B) ==
  SEVERITY  KIND                CHECK                    DETAIL
  WARN      static              instruction-size         OpenCode AGENTS.md is 6002 bytes (>6000B).
  FAIL      static              nested-mcp-servers       opencode.jsonc has nested mcp.servers block (overlapping keys: a, z). Verify whether OpenCode ignores or double-spawns it at runtime.
  FAIL      static              dual-plugin-keys         opencode.jsonc defines both 'plugins' (plural) and 'plugin' (singular).
  WARN      runtime-unmeasured  dynamic-context-pruning  opencode-dcp plugin configured; measure runtime KV-cache hit rate impact before judging.

== pi (instructions: 0 B) ==
  PASS: no static anomalies detected

== antigravity (instructions: 0 B) ==
  PASS: no static anomalies detected

== copilot (instructions: 0 B) ==
  PASS: no static anomalies detected

== cursor (instructions: 0 B) ==
  PASS: no static anomalies detected
`
	if out.String() != want {
		t.Fatalf("report text =\n%s\nwant:\n%s", out.String(), want)
	}
	if _, err := os.Lstat(filepath.Join(skills, "a")); err != nil {
		t.Fatalf("broken link changed: %v", err)
	}
}

func TestHarnessEmptyReport(t *testing.T) {
	report, err := Harness(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	if report.Failed() {
		t.Fatal("empty report failed")
	}
	got, err := json.Marshal(report)
	if err != nil {
		t.Fatal(err)
	}
	want := `{"note":"Static config checks only. Runtime tool-discovery and KV-cache metrics must be measured separately per harness.","harnesses":[{"harness":"claude-code","instruction_bytes":0,"findings":[]},{"harness":"codex","instruction_bytes":0,"findings":[]},{"harness":"opencode","instruction_bytes":0,"findings":[]},{"harness":"pi","instruction_bytes":0,"findings":[]},{"harness":"antigravity","instruction_bytes":0,"findings":[]},{"harness":"copilot","instruction_bytes":0,"findings":[]},{"harness":"cursor","instruction_bytes":0,"findings":[]}]}`
	if string(got) != want {
		t.Fatalf("report JSON = %s; want %s", got, want)
	}
	var out strings.Builder
	if err := report.WriteText(&out); err != nil {
		t.Fatal(err)
	}
	if strings.Count(out.String(), "  PASS: no static anomalies detected\n") != 7 {
		t.Fatalf("expected a PASS line for each harness: %s", out.String())
	}
}

func TestHarnessRejectsMalformedConfigWithoutContent(t *testing.T) {
	tests := []struct{ file, config string }{
		{".claude/settings.json", `{"credential":"secret-value", /* secret-value`},
		{".claude/settings.json", `{"enabledPlugins":"secret-value"}`},
		{".codex/config.toml", `credential = "secret-value`},
		{".codex/config.toml", `mcp_servers = "secret-value"`},
		{".codex/config.toml", `mcp_servers.test = "secret-value"`},
		{".codex/config.toml", `mcp_servers.test.env = "secret-value"`},
		{".codex/hooks.json", `["secret-value"]`},
		{".config/opencode/opencode.jsonc", `null`},
	}
	for _, test := range tests {
		t.Run(test.file, func(t *testing.T) {
			home := t.TempDir()
			writeHarnessFixture(t, home, test.file, test.config)
			report, err := Harness(home)
			if err == nil || !strings.Contains(err.Error(), filepath.Join(home, test.file)+":") || strings.Contains(err.Error(), "secret-value") {
				t.Fatalf("error should identify only the invalid config: %v", err)
			}
			if !reflect.DeepEqual(report, HarnessReport{}) {
				t.Fatalf("unexpected partial report: %+v", report)
			}
		})
	}
}

func writeHarnessFixture(t *testing.T, home, relPath, contents string) {
	t.Helper()
	path := filepath.Join(home, relPath)
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(contents), 0600); err != nil {
		t.Fatal(err)
	}
}
