package install

import (
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

func putToklessConfig(t *testing.T, file, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(file), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(file, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestToklessOpenCodeV2Evidence(t *testing.T) {
	home := t.TempDir()
	v1, v2 := filepath.Join(home, "v1"), filepath.Join(home, "v2")
	t.Setenv("OPENCODE_CONFIG_DIR", v1)
	t.Setenv("OPENCODE_CONFIG_DIR_V2", v2)
	t.Setenv("OPENCODE_CONFIG", filepath.Join(v1, "custom.json"))
	putToklessConfig(t, filepath.Join(v2, "config.json"), `{"mcp":{"codegraph":{}}}`)
	projectmem := filepath.Join(v2, "opencode2.config.json")
	pmCommand := `["/opt/bin/tokless","run-mcp","--tool","projectmem","pjm-mcp"]`
	putToklessConfig(t, projectmem, `{ /* v2 */ "mcp":{"servers":{"projectmem":{"command":`+pmCommand+`},"codegraph":{"disabled":true}}}}`)
	putToklessConfig(t, filepath.Join(v2, "opencode.json"), `{"plugins":["context-mode@1"]}`)
	putToklessConfig(t, filepath.Join(v2, "opencode.jsonc"), `{"plugin":["unrelated-v1-plugin"]}`)
	putToklessConfig(t, filepath.Join(v2, "plugins/projectmem-context-v2.ts"), "plugin")
	putToklessConfig(t, filepath.Join(v1, "plugins/tokless-rtk.ts"), "plugin")
	res, lanes := openCodeEvidence(home)
	if res["codegraph"].found || res["codegraph"].err != nil || res["codegraph"].path != projectmem {
		t.Fatalf("later disabled entry should override enabled one: %+v", res["codegraph"])
	}
	if res["rtk"].found {
		t.Fatal("v1 RTK plugin satisfied v2 doctor")
	}
	for _, tool := range []string{"projectmem", "context-mode"} {
		if !res[tool].found || res[tool].err != nil {
			t.Fatalf("%s: %+v", tool, res[tool])
		}
	}
	if res["projectmem"].path != projectmem || lanes != "opencode2" {
		t.Fatalf("wrong lane or file: %+v %+v", res, lanes)
	}
	earlier := filepath.Join(v2, "config.json")
	putToklessConfig(t, earlier, "{")
	res, _ = openCodeEvidence(home)
	if res["projectmem"].err == nil || res["projectmem"].path != earlier {
		t.Fatalf("later settings hid a malformed configuration: %+v", res["projectmem"])
	}
	putToklessConfig(t, earlier, "{}")
	putToklessConfig(t, projectmem, `{"mcp":{"servers":{"projectmem":{"command":["other"]}}}}`)
	res, _ = openCodeEvidence(home)
	if res["projectmem"].found {
		t.Fatal("unrelated MCP command passed")
	}
	putToklessConfig(t, projectmem, "null")
	res, _ = openCodeEvidence(home)
	if res["projectmem"].err == nil || res["projectmem"].path != projectmem {
		t.Fatalf("lost malformed file: %+v", res["projectmem"])
	}
}

func TestToklessSharedAndLegacyOpenCodePaths(t *testing.T) {
	home := t.TempDir()
	for _, key := range toklessRedirects {
		t.Setenv(key, "")
	}
	dir := filepath.Join(home, ".config", "opencode")
	putToklessConfig(t, filepath.Join(dir, "opencode.jsonc"), `{"mcp":{"projectmem":{"command":["tokless","run-mcp","--tool","projectmem","pjm-mcp"]}}}`)
	putToklessConfig(t, filepath.Join(dir, "plugins/projectmem-context.ts"), "plugin")
	res, lanes := openCodeEvidence(home)
	if !res["projectmem"].found || !strings.Contains(lanes, "shared") {
		t.Fatalf("shared plugins: %+v %+v", res, lanes)
	}
	if err := os.MkdirAll(filepath.Join(home, ".config", "opencode2"), 0o700); err != nil {
		t.Fatal(err)
	}
	legacy := filepath.Join(home, ".opencode2")
	want := filepath.Join(legacy, "opencode2.json")
	putToklessConfig(t, want, "{}")
	if gotDir, gotPath := openCodeConfigPaths(home); gotDir != legacy || gotPath != want {
		t.Fatalf("got %s %s", gotDir, gotPath)
	}
}

func TestToklessDoctorReadOnlyAndSelectedPhase(t *testing.T) {
	home := t.TempDir()
	t.Setenv("CODEX_HOME", filepath.Join(home, "custom"))
	t.Setenv("PATH", t.TempDir())
	bundle := makeBundle("0.5.0", "# Core\n", map[string]string{})
	if _, err := ApplyInstall(ApplyOptions{PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}}}); err != nil {
		t.Fatal(err)
	}
	opts := DoctorOptions{Home: home, Assets: &bundle, Only: []string{"codex"}}
	plain, err := RunDoctorWithOptions(opts)
	if err != nil || plain.Toolchain != nil {
		t.Fatalf("plain doctor: %+v %v", plain, err)
	}
	for _, step := range []struct{ harness, agent, provider, core string }{
		{"codex", "codex", "applied", "applied"}, {"opencode", "opencode", "failed", "not-started"},
	} {
		if err := RecordToklessExpectation(DefaultOwnershipPath(home), map[string]string{step.harness: step.agent}, toklessTools, "1.0.19", step.provider, step.core); err != nil {
			t.Fatal(err)
		}
	}
	config := filepath.Join(home, "custom", "config.toml")
	hooks := filepath.Join(home, "custom", "hooks.json")
	putToklessConfig(t, config, "[mcp_servers.codegraph\n")
	putToklessConfig(t, hooks, `{"hooks":{"PreToolUse":[{"hooks":[{"command":"tokless rtk-hook codex"}]}]}}`)
	snapshot := func() map[string]string {
		out := map[string]string{}
		err := filepath.WalkDir(home, func(path string, e os.DirEntry, err error) error {
			if err != nil {
				return err
			}
			info, err := e.Info()
			if err != nil {
				return err
			}
			value := info.ModTime().String()
			if testWindows && info.IsDir() {
				// Windows probeWritable creates and removes a temp file in
				// probed dirs, bumping dir mtime; file checks still apply.
				value = "dir"
			}
			if info.Mode().IsRegular() {
				b, err := os.ReadFile(path)
				if err != nil {
					return err
				}
				value += sha256Bytes(b)
			}
			out[path] = value
			return nil
		})
		if err != nil {
			t.Fatal(err)
		}
		return out
	}
	before := snapshot()
	doc, err := RunDoctorWithOptions(opts)
	if err != nil {
		t.Fatal(err)
	}
	if doc.Status != "incomplete" || doc.Toolchain.RuntimeProbed || len(doc.Toolchain.Checks) != 4 {
		t.Fatalf("malformed config: %+v", doc)
	}
	if !reflect.DeepEqual(doc.Toolchain.HarnessPhases, map[string]ToklessPhases{"codex": {"applied", "applied"}}) {
		t.Fatalf("wrong scoped phases: %+v", doc.Toolchain)
	}
	for _, c := range doc.Toolchain.Checks {
		if c.Tool == "rtk" && c.Severity == "PASS" {
			continue
		}
		if c.Severity != "UNVERIFIED" || c.Evidence != config {
			t.Fatalf("wrong evidence: %+v", c)
		}
	}
	after := snapshot()
	if !reflect.DeepEqual(before, after) {
		var diff []string
		for path, want := range before {
			if got, ok := after[path]; !ok || got != want {
				diff = append(diff, path)
			}
		}
		for path := range after {
			if _, ok := before[path]; !ok {
				diff = append(diff, path)
			}
		}
		sort.Strings(diff)
		t.Fatalf("doctor changed file contents, mtimes or paths: %v", diff)
	}
	if err := os.Remove(config); err != nil {
		t.Fatal(err)
	}
	doc, err = RunDoctorWithOptions(opts)
	if err != nil || doc.Status != "fail" {
		t.Fatalf("missing config: %+v %v", doc, err)
	}
}

func TestToklessDoctorLegacyOpenCodeExpectation(t *testing.T) {
	rec := &ToklessExpectation{Harnesses: map[string]string{"opencode": "opencode"}, ProviderPhase: "applied", AgentKitPhase: "applied"}
	report := inspectTokless(t.TempDir(), rec, []string{"opencode"})
	if report.Status() != "incomplete" || len(report.Checks) != 1 || !strings.Contains(report.Checks[0].Detail, "OpenCode v2") {
		t.Fatalf("legacy report: %+v", report)
	}
}
