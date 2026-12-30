package install

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func TestToklessExpectationKeepsSelectedToolsPerHarness(t *testing.T) {
	home := t.TempDir()
	path := filepath.Join(home, "ownership.json")
	for _, selection := range []struct{ harness, agent, tool string }{
		{"codex", "codex", "rtk"},
		{"claude-code", "claude", "codegraph"},
		{"codex", "codex", "projectmem"},
		{"codex", "codex", "caveman"},
	} {
		err := RecordToklessExpectation(path, map[string]string{selection.harness: selection.agent}, []string{selection.tool}, "1.0", "applied", "applied")
		if err != nil {
			t.Fatal(err)
		}
	}
	manifest, err := LoadOwnershipManifest(path, "", false)
	if err != nil {
		t.Fatal(err)
	}
	report := inspectTokless(home, manifest.Tokless, []string{"claude-code", "codex"})
	var checks []string
	for _, check := range report.Checks {
		checks = append(checks, check.Harness+":"+check.Tool)
	}
	want := []string{"claude-code:codegraph", "codex:rtk", "codex:projectmem", "codex:caveman"}
	if !slices.Equal(checks, want) {
		t.Fatalf("tool checks: got %v, want %v", checks, want)
	}
}

func TestToklessExpectationScopedUpdatesAndUninstall(t *testing.T) {
	home := t.TempDir()
	path := filepath.Join(home, "ownership.json")
	backups := filepath.Join(home, "backups")
	legacy := `{"version":2,"external":9007199254740995,"integrations":{"foreign":{"large":9007199254740993},"tokless":{"external":9007199254740997,"mode":"with-tools","harnesses":{"claude-code":"claude","opencode":"opencode"},"provider_phase":"failed","engentic_phase":"not-started","harness_phases":{"claude-code":{"provider_phase":"failed","engentic_phase":"not-started","external":9007199254740999}}}}}`
	if err := os.WriteFile(path, []byte(legacy), 0600); err != nil {
		t.Fatal(err)
	}
	load := func() *OwnershipManifest {
		t.Helper()
		m, err := LoadOwnershipManifest(path, "", false)
		if err != nil {
			t.Fatal(err)
		}
		f, err := os.Open(path)
		if err != nil {
			t.Fatal(err)
		}
		defer f.Close()
		dec := json.NewDecoder(f)
		dec.UseNumber()
		var obj map[string]any
		if err := dec.Decode(&obj); err != nil {
			t.Fatal(err)
		}
		if obj["external"] != json.Number("9007199254740995") {
			t.Fatal("external top-level key changed")
		}
		entries := obj["integrations"].(map[string]any)
		if rec, ok := entries["tokless"].(map[string]any); ok {
			if rec["external"] != json.Number("9007199254740997") {
				t.Fatal("external Tokless field changed")
			}
			phases, _ := rec["harness_phases"].(map[string]any)
			claude, _ := phases["claude-code"].(map[string]any)
			if claude["external"] != json.Number("9007199254740999") {
				t.Fatal("external Claude phase field changed")
			}
		}
		if entries["foreign"].(map[string]any)["large"] != json.Number("9007199254740993") {
			t.Fatal("foreign integration changed")
		}
		return m
	}
	for _, core := range []string{"pending", "failed", "applied"} {
		if err := RecordToklessExpectation(path, map[string]string{"codex": "codex"}, []string{"rtk"}, "1.0", "applied", core); err != nil {
			t.Fatal(err)
		}
		rec := load().Tokless
		if provider, phase := rec.Phases("claude-code"); provider != "failed" || phase != "not-started" {
			t.Fatalf("changed legacy phase: %v", rec)
		}
		if provider, phase := rec.Phases("opencode"); provider != "failed" || phase != "not-started" {
			t.Fatalf("changed legacy fallback phase: %v", rec)
		}
		if provider, phase := rec.Phases("codex"); provider != "applied" || phase != core || rec.EngenticPhase != core {
			t.Fatalf("incorrect core phase: %v", rec)
		}
	}
	uninstall := func(h string) *UninstallResult {
		t.Helper()
		r, err := ApplyUninstall(home, backups, []string{h}, path)
		if err != nil {
			t.Fatal(err)
		}
		return r
	}
	uninstall("opencode")
	if uninstall("opencode").Timestamp != nil {
		t.Fatal("unselected expectation caused a backup")
	}
	r := uninstall("codex")
	rec := load().Tokless
	if len(rec.Harnesses) != 1 || rec.Harnesses["claude-code"] != "claude" || len(rec.HarnessPhases) != 1 {
		t.Fatalf("incorrect scoped uninstall: %v", rec)
	}
	if r.Timestamp == nil {
		t.Fatal("missing expectation-only uninstall backup")
	}
	if _, err := Rollback(backups, *r.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	if load().Tokless.Harnesses["codex"] != "codex" {
		t.Fatal("rollback lost expectation")
	}
	uninstall("codex")
	uninstall("claude-code")
	if load().Tokless != nil {
		t.Fatal("last uninstall retained expectation")
	}
}

func TestToklessExpectationNewerSchema(t *testing.T) {
	path := filepath.Join(t.TempDir(), "ownership.json")
	const newer = `{"version":100}`
	if err := os.WriteFile(path, []byte(newer), 0600); err != nil {
		t.Fatal(err)
	}
	if err := RecordToklessExpectation(path, map[string]string{"codex": "codex"}, nil, "", "failed", "not-started"); err == nil {
		t.Fatal("replaced newer manifest")
	}
	data, err := os.ReadFile(path)
	if err != nil || string(data) != newer {
		t.Fatalf("newer manifest changed: %q (%v)", data, err)
	}
}

func TestPlainOwnershipOmitsIntegrations(t *testing.T) {
	path := filepath.Join(t.TempDir(), "ownership.json")
	m, err := LoadOwnershipManifest(path, "", false)
	if err != nil {
		t.Fatal(err)
	}
	if err := SaveOwnershipManifest(path, m); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	const want = "{\n  \"managed_files\": {},\n  \"managed_symlinks\": {},\n  \"version\": 2\n}\n"
	if string(data) != want {
		t.Fatalf("unexpected plain ownership JSON: %s", data)
	}
}
