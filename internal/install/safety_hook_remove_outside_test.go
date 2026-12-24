package install

import (
	"os"
	"path/filepath"
	"testing"
)

func TestPlanSafetyHookRemovalNonexistentOutsideHomeSkipped(t *testing.T) {
	cleanToklessEnv(t)

	t.Run("xdg outside empty does not block claude", func(t *testing.T) {
		home := t.TempDir()
		outside := t.TempDir()
		t.Setenv("XDG_CONFIG_HOME", outside)
		writeRemovalFixture(t, home, ".claude/settings.json", removalClaudeFixture)
		plan, err := planSafetyHookRemoval(home, []string{"claude-code", "opencode"}, nil)
		if err != nil {
			t.Fatalf("nonexistent outside-home target must not refuse: %v", err)
		}
		if len(plan.Entries) != 1 || plan.Entries[0].Harness != "claude-code" {
			t.Fatalf("plan entries = %+v", plan.Entries)
		}
		if len(plan.Skipped) != 0 {
			t.Fatalf("nonexistent target must not be reported skipped: %+v", plan.Skipped)
		}
		// Uninstall mode: no false warning either.
		plan2, err := planSafetyHookRemovalMode(home, []string{"claude-code", "opencode"}, nil, true)
		if err != nil {
			t.Fatal(err)
		}
		if len(plan2.Skipped) != 0 {
			t.Fatalf("uninstall claimed a skip for a nonexistent file: %+v", plan2.Skipped)
		}
	})

	t.Run("claude config outside without file does not block codex", func(t *testing.T) {
		home := t.TempDir()
		outside := t.TempDir()
		t.Setenv("CLAUDE_CONFIG_DIR", outside)
		writeRemovalFixture(t, home, ".codex/hooks.json",
			`{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic.exe hook one-way-door --decision deny","timeout":5}]}]}}`)
		if _, err := os.Stat(filepath.Join(outside, "settings.json")); !os.IsNotExist(err) {
			t.Fatalf("fixture premise broken: %v", err)
		}
		plan, err := planSafetyHookRemoval(home, []string{"claude-code", "codex"}, nil)
		if err != nil {
			t.Fatalf("nonexistent outside-home claude target must not refuse: %v", err)
		}
		if len(plan.Entries) != 1 || plan.Entries[0].Harness != "codex" {
			t.Fatalf("plan entries = %+v", plan.Entries)
		}
	})

	t.Run("existing outside-home file still refuses", func(t *testing.T) {
		home := t.TempDir()
		outside := t.TempDir()
		t.Setenv("CLAUDE_CONFIG_DIR", outside)
		writeRemovalFixture(t, outside, "settings.json", removalClaudeFixture)
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil); err == nil {
			t.Fatal("existing outside-home file must still refuse")
		}
	})
}
