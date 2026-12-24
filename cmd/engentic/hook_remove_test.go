package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const cmdHookClaudeFixture = `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5},{"type":"command","command":"user-hook"}]}]}}`

func writeCmdHookFixture(t *testing.T, home string) string {
	t.Helper()
	for _, k := range []string{"CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2", "XDG_CONFIG_HOME"} {
		t.Setenv(k, "")
	}
	path := filepath.Join(home, ".claude", "settings.json")
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(cmdHookClaudeFixture), 0o640); err != nil {
		t.Fatal(err)
	}
	return path
}

func runHookRemoveCmd(t *testing.T, args ...string) (int, string, string) {
	t.Helper()
	var outBuf, errBuf bytes.Buffer
	code := runHook(args, &outBuf, &errBuf)
	return code, outBuf.String(), errBuf.String()
}

func TestHookRemoveDryRunWritesNothing(t *testing.T) {
	home := t.TempDir()
	path := writeCmdHookFixture(t, home)

	code, out, _ := runHookRemoveCmd(t, "remove", "--home", home, "--only", "claude-code")
	if code != 0 {
		t.Fatalf("exit = %d, out=%s", code, out)
	}
	got, _ := os.ReadFile(path)
	if string(got) != cmdHookClaudeFixture {
		t.Errorf("dry-run mutated file:\n%s", got)
	}
	if _, err := os.Stat(filepath.Join(home, ".agents", "backups")); !os.IsNotExist(err) {
		t.Errorf("dry-run created backups dir: %v", err)
	}
	if !strings.Contains(out, "DRY-RUN") {
		t.Errorf("output missing dry-run marker: %s", out)
	}
	if !strings.Contains(out, "would remove legacy safety hook: "+path) {
		t.Errorf("dry-run must say would remove:\n%s", out)
	}
	if strings.Contains(out, "\nremoved legacy safety hook:") {
		t.Errorf("dry-run must not claim removal:\n%s", out)
	}
}

func TestHookRemoveApplyAndIdempotency(t *testing.T) {
	home := t.TempDir()
	path := writeCmdHookFixture(t, home)

	code, out, _ := runHookRemoveCmd(t, "remove", "--home", home, "--only", "claude-code", "--apply")
	if code != 0 {
		t.Fatalf("apply exit = %d out=%s", code, out)
	}
	got, _ := os.ReadFile(path)
	if strings.Contains(string(got), "one-way-door-guard.sh") || !strings.Contains(string(got), "user-hook") {
		t.Fatalf("after apply:\n%s", got)
	}
	if !strings.Contains(out, "Restore with: engentic rollback ") {
		t.Errorf("apply output missing rollback command: %s", out)
	}
	if _, err := os.Stat(filepath.Join(home, ".agents", "backups")); err != nil {
		t.Fatalf("apply created no backup: %v", err)
	}
	if !strings.Contains(out, "removed legacy safety hook: "+path) || strings.Contains(out, "would remove") {
		t.Errorf("apply must say removed:\n%s", out)
	}

	code, out, _ = runHookRemoveCmd(t, "remove", "--home", home, "--only", "claude-code", "--apply")
	if code != 0 {
		t.Fatalf("second apply exit = %d out=%s", code, out)
	}
	if !strings.Contains(out, "0 file(s)") {
		t.Errorf("second run output = %s", out)
	}
}

func TestHookRemoveRestoreLineIncludesHomeAndBackupRoot(t *testing.T) {
	home := t.TempDir()
	writeCmdHookFixture(t, home)
	backupRoot := filepath.Join(home, "custom-backups")

	code, out, errOut := runHookRemoveCmd(t, "remove", "--home", home, "--only", "claude-code", "--backup-root", backupRoot, "--apply")
	if code != 0 {
		t.Fatalf("exit = %d out=%s err=%s", code, out, errOut)
	}
	want := "Restore with: engentic rollback"
	if !strings.Contains(out, want) {
		t.Fatalf("missing restore line:\n%s", out)
	}
	if !strings.Contains(out, "--home "+home) {
		t.Errorf("restore line lacks --home:\n%s", out)
	}
	if !strings.Contains(out, "--backup-root "+backupRoot) {
		t.Errorf("restore line lacks --backup-root:\n%s", out)
	}
}

func TestHookRemoveJSONAndFlagConflicts(t *testing.T) {
	home := t.TempDir()
	writeCmdHookFixture(t, home)

	code, out, _ := runHookRemoveCmd(t, "remove", "--home", home, "--only", "claude-code", "--json")
	if code != 0 {
		t.Fatalf("json exit = %d out=%s", code, out)
	}
	var decoded map[string]any
	if err := json.Unmarshal([]byte(out), &decoded); err != nil {
		t.Fatalf("invalid JSON %q: %v", out, err)
	}
	if decoded["dry_run"] != true {
		t.Errorf("dry_run missing/false: %+v", decoded)
	}

	if code, _, _ := runHookRemoveCmd(t, "remove", "--home", home, "--apply", "--dry-run"); code != 2 {
		t.Errorf("conflict flags exit = %d, want 2", code)
	}
	if code, _, _ := runHookRemoveCmd(t, "remove", "--home", home, "--json", "--text"); code != 2 {
		t.Errorf("json+text exit = %d, want 2", code)
	}
	if code, _, _ := runHookRemoveCmd(t, "remove", "--home", home, "extra"); code != 2 {
		t.Errorf("positional exit = %d, want 2", code)
	}
}

func TestHookOneWayDoorFailsafeUnchanged(t *testing.T) {
	old := stdin
	stdin = strings.NewReader("")
	t.Cleanup(func() { stdin = old })
	var outBuf, errBuf bytes.Buffer
	if code := runHook([]string{"one-way-door", "--bogus"}, &outBuf, &errBuf); code != 0 {
		t.Fatalf("one-way-door unknown arg exit = %d, want 0", code)
	}
	// Unknown argument selects deny; empty payload is unparseable, so the
	// guard must print a deny decision (fail-safe), never stay silent.
	if !strings.Contains(outBuf.String(), `"permissionDecision"`) || !strings.Contains(outBuf.String(), "deny") {
		t.Fatalf("unknown arg must print deny decision, got %q", outBuf.String())
	}
}

func TestHookRemoveHelp(t *testing.T) {
	var outBuf, errBuf bytes.Buffer
	if code := runHook([]string{"remove", "--help"}, &outBuf, &errBuf); code != 0 {
		t.Fatalf("hook remove --help exit = %d, want 0; stderr=%s", code, errBuf.String())
	}
	if !strings.Contains(outBuf.String(), "hook remove") {
		t.Fatalf("help must print usage to stdout, got %q", outBuf.String())
	}
	if errBuf.Len() != 0 {
		t.Fatalf("help must not write stderr, got %q", errBuf.String())
	}
}
