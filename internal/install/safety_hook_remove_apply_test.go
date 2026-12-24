package install

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

const removalClaudeFixture = `{
  "other": 1.50,
  "hooks": {
    "PreToolUse": [
      {"matcher": "Bash|Write|Edit|MultiEdit", "hooks": [
        {"type": "command", "command": "$HOME/.agents/engentic/hooks/one-way-door-guard.sh", "timeout": 5},
        {"type": "command", "command": "user-hook", "timeout": 9}
      ]}
    ]
  },
  "zzz": "last"
}
`

func cleanToklessEnv(t *testing.T) {
	t.Helper()
	for _, key := range toklessRedirects {
		t.Setenv(key, "")
	}
}

func countBackupDirs(t *testing.T, home string) int {
	t.Helper()
	entries, err := os.ReadDir(filepath.Join(home, ".agents", "backups"))
	if err != nil {
		if os.IsNotExist(err) {
			return 0
		}
		t.Fatal(err)
	}
	return len(entries)
}

func TestApplySafetyHookRemovalAndRollback(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	path := writeRemovalFixture(t, home, ".claude/settings.json", removalClaudeFixture)

	result, err := ApplySafetyHookRemoval(HookRemoveOptions{Home: home, Only: []string{"claude-code"}})
	if err != nil {
		t.Fatal(err)
	}
	if result.DryRun || len(result.ChangedFiles) != 1 || result.ManifestPath == nil || result.Timestamp == nil {
		t.Fatalf("result = %+v", result)
	}
	got, _ := os.ReadFile(path)
	if strings.Contains(string(got), "one-way-door-guard.sh") || !strings.Contains(string(got), "user-hook") || !strings.Contains(string(got), "1.50") {
		t.Fatalf("after = %s", got)
	}
	if runtime.GOOS != "windows" {
		info, _ := os.Stat(path)
		if info.Mode().Perm() != 0o640 {
			t.Errorf("mode = %o, want 640", info.Mode().Perm())
		}
		backupDir := filepath.Dir(*result.ManifestPath)
		binfo, _ := os.Stat(filepath.Join(backupDir, "files"))
		if binfo.Mode().Perm() != 0o700 {
			t.Errorf("backup files dir mode = %o, want 700", binfo.Mode().Perm())
		}
		backupFile := filepath.Join(backupDir, "files", "000_settings.json")
		if _, err := os.Stat(backupFile); err != nil {
			t.Fatal(err)
		}
		bf, _ := os.Stat(backupFile)
		if bf.Mode().Perm() != 0o600 {
			t.Errorf("backup file mode = %o, want 600", bf.Mode().Perm())
		}
	}

	// Idempotent second run: zero changes, no new backup.
	before := countBackupDirs(t, home)
	second, err := ApplySafetyHookRemoval(HookRemoveOptions{Home: home, Only: []string{"claude-code"}})
	if err != nil {
		t.Fatal(err)
	}
	if len(second.ChangedFiles) != 0 || len(second.DeletedFiles) != 0 {
		t.Fatalf("second run changed files: %+v", second)
	}
	if got := countBackupDirs(t, home); got != before {
		t.Errorf("second run created backup: %d != %d", got, before)
	}

	// Rollback restores the original bytes.
	backupRoot := filepath.Join(home, ".agents", "backups")
	if _, err := Rollback(backupRoot, *result.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	restored, _ := os.ReadFile(path)
	if string(restored) != removalClaudeFixture {
		t.Fatalf("rollback did not restore:\n%s", restored)
	}
}

func TestApplySafetyHookRemovalFailureLeavesNoTempFiles(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	writeRemovalFixture(t, home, ".claude/settings.json", removalClaudeFixture)
	writeRemovalFixture(t, home, ".codex/hooks.json",
		`{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic.exe hook one-way-door --decision deny","timeout":5}]}]}}`)

	injected := errors.New("simulated hook-remove write failure")
	codexPath := filepath.Join(home, ".codex", "hooks.json")
	atomicWriteHook = func(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error {
		if target == codexPath {
			return injected
		}
		return atomicWriteBytesDirect(target, data, mode, allowReplaceSymlink)
	}
	t.Cleanup(func() { atomicWriteHook = nil })

	result, err := ApplySafetyHookRemoval(HookRemoveOptions{Home: home})
	if err == nil || !strings.Contains(err.Error(), injected.Error()) {
		t.Fatalf("want injected failure, got result=%+v err=%v", result, err)
	}
	if !strings.Contains(err.Error(), "automatic rollback") {
		t.Fatalf("error must report automatic rollback, got %v", err)
	}
	if result == nil || result.ManifestPath == nil {
		t.Fatalf("failure must return manifest path, got %+v", result)
	}
	manifestBytes, _ := os.ReadFile(*result.ManifestPath)
	if !strings.Contains(string(manifestBytes), `"rolled_back"`) {
		t.Fatalf("manifest must be rolled_back after automatic rollback:\n%s", manifestBytes)
	}
	// Claude was applied first; auto-rollback must already have restored it.
	gotEarly, _ := os.ReadFile(filepath.Join(home, ".claude", "settings.json"))
	if string(gotEarly) != removalClaudeFixture {
		t.Fatalf("automatic rollback did not restore claude:\n%s", gotEarly)
	}
	// No temp files anywhere under home.
	err = filepath.Walk(home, func(p string, info os.FileInfo, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if strings.HasPrefix(info.Name(), ".engentic-") && strings.HasSuffix(info.Name(), ".tmp") {
			t.Errorf("leftover temp file: %s", p)
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	// Codex was never written and keeps its original bytes.
	gotCodex, _ := os.ReadFile(codexPath)
	if !strings.Contains(string(gotCodex), "one-way-door-guard.sh") {
		t.Fatalf("codex file changed despite failed write:\n%s", gotCodex)
	}
}

func TestApplySafetyHookRemovalRefusalWritesNothing(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	outside := t.TempDir()
	t.Setenv("CLAUDE_CONFIG_DIR", outside)
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}]}}`
	writeRemovalFixture(t, outside, "settings.json", body)

	result, err := ApplySafetyHookRemoval(HookRemoveOptions{Home: home, Only: []string{"claude-code"}})
	if err == nil {
		t.Fatalf("want refusal, got %+v", result)
	}
	if got := countBackupDirs(t, home); got != 0 {
		t.Errorf("refusal created backups: %d", got)
	}
	got, _ := os.ReadFile(filepath.Join(outside, "settings.json"))
	if string(got) != body {
		t.Errorf("refusal mutated outside file")
	}
}
