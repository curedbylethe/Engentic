package install

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestUninstallRemovesLegacySafetyHookAndRollsBack(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	path := writeRemovalFixture(t, home, ".claude/settings.json", removalClaudeFixture)

	res, err := ApplyUninstall(home, "", []string{"claude-code"}, "")
	if err != nil {
		t.Fatal(err)
	}
	if len(res.HookRemovedFiles) != 1 || res.HookRemovedFiles[0] != path {
		t.Fatalf("hook_removed = %v", res.HookRemovedFiles)
	}
	got, _ := os.ReadFile(path)
	if strings.Contains(string(got), "one-way-door-guard.sh") || !strings.Contains(string(got), "user-hook") {
		t.Fatalf("after uninstall:\n%s", got)
	}
	if res.ManifestPath == nil || res.Timestamp == nil {
		t.Fatalf("result lacks manifest: %+v", res)
	}
	manifestBytes, _ := os.ReadFile(*res.ManifestPath)
	if !strings.Contains(string(manifestBytes), `"operation": "uninstall"`) || !strings.Contains(string(manifestBytes), `"safety_hooks": true`) {
		t.Fatalf("manifest missing uninstall/safety hooks:\n%s", manifestBytes)
	}

	second, err := ApplyUninstall(home, "", []string{"claude-code"}, "")
	if err != nil {
		t.Fatal(err)
	}
	if len(second.HookRemovedFiles) != 0 {
		t.Errorf("second uninstall removed hooks again: %v", second.HookRemovedFiles)
	}

	if _, err := Rollback(filepath.Join(home, ".agents", "backups"), *res.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	restored, _ := os.ReadFile(path)
	if string(restored) != removalClaudeFixture {
		t.Fatalf("rollback did not restore hook file:\n%s", restored)
	}
}

func TestUninstallKeepsAmbiguousHookAndReports(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":30}]}]}}`
	path := writeRemovalFixture(t, home, ".claude/settings.json", body)

	res, err := ApplyUninstall(home, "", []string{"claude-code"}, "")
	if err != nil {
		t.Fatal(err)
	}
	if len(res.HookRemovedFiles) != 0 {
		t.Errorf("modified hook removed: %v", res.HookRemovedFiles)
	}
	if len(res.HookSkipped) != 1 || res.HookSkipped[0].Target != path || res.HookSkipped[0].Manual == "" {
		t.Fatalf("skipped = %+v", res.HookSkipped)
	}
	got, _ := os.ReadFile(path)
	if string(got) != body {
		t.Errorf("ambiguous hook file mutated:\n%s", got)
	}
}
