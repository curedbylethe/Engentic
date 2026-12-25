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

func TestUninstallSkipsHookWhenClaudeDirSymlinked(t *testing.T) {
	cleanToklessEnv(t)
	if runtime.GOOS == "windows" {
		t.Skip("symlink fixture needs POSIX")
	}
	home := t.TempDir()
	outside := t.TempDir()
	writeRemovalFixture(t, outside, "settings.json", removalClaudeFixture)
	if err := os.Symlink(outside, filepath.Join(home, ".claude")); err != nil {
		t.Fatal(err)
	}
	res, err := ApplyUninstall(home, "", []string{"claude-code"}, "")
	if err != nil {
		t.Fatalf("uninstall must not fail on symlinked config dir: %v", err)
	}
	found := false
	for _, s := range res.HookSkipped {
		if s.Harness == "claude-code" && strings.Contains(s.Target, "settings.json") {
			found = true
		}
	}
	if !found {
		t.Fatalf("expected claude hook skip, got %+v", res.HookSkipped)
	}
	got, _ := os.ReadFile(filepath.Join(outside, "settings.json"))
	if string(got) != removalClaudeFixture {
		t.Error("symlinked outside file mutated")
	}
}

func TestUninstallSkipsHookWhenClaudeConfigOutsideHome(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	outside := t.TempDir()
	t.Setenv("CLAUDE_CONFIG_DIR", outside)
	path := writeRemovalFixture(t, outside, "settings.json", removalClaudeFixture)
	res, err := ApplyUninstall(home, "", []string{"claude-code"}, "")
	if err != nil {
		t.Fatalf("uninstall must not fail on outside-home config: %v", err)
	}
	if len(res.HookSkipped) != 1 || res.HookSkipped[0].Target != path {
		t.Fatalf("expected outside skip, got %+v", res.HookSkipped)
	}
	got, _ := os.ReadFile(path)
	if string(got) != removalClaudeFixture {
		t.Error("outside-home file mutated")
	}
}

func TestUninstallHookWriteFailureAutoRestores(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	claudePath := writeRemovalFixture(t, home, ".claude/settings.json", removalClaudeFixture)
	codexBody := `{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic.exe hook one-way-door --decision deny","timeout":5}]}]}}`
	codexPath := writeRemovalFixture(t, home, ".codex/hooks.json", codexBody)
	injected := errors.New("simulated uninstall hook write failure")
	atomicWriteHook = func(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error {
		if target == codexPath {
			return injected
		}
		return atomicWriteBytesDirect(target, data, mode, allowReplaceSymlink)
	}
	t.Cleanup(func() { atomicWriteHook = nil })

	_, err := ApplyUninstall(home, "", []string{"claude-code", "codex"}, "")
	if err == nil || !strings.Contains(err.Error(), "automatic rollback") || !strings.Contains(err.Error(), "backup:") {
		t.Fatalf("want auto-rollback error naming backup, got %v", err)
	}
	got, _ := os.ReadFile(claudePath)
	if string(got) != removalClaudeFixture {
		t.Fatalf("claude not auto-restored:\n%s", got)
	}
	gotCodex, _ := os.ReadFile(codexPath)
	if string(gotCodex) != codexBody {
		t.Fatalf("codex mutated despite failed write:\n%s", gotCodex)
	}
}

func TestUninstallCleansVerifiedHooksBeforeRemovingSharedWrapper(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("legacy shared shell wrapper is POSIX-only")
	}
	cleanToklessEnv(t)
	home := t.TempDir()
	root := filepath.Join(home, ".agents", "engentic")
	hooks := filepath.Join(root, "hooks")
	target := filepath.Join(root, "current", "hooks")
	writeRemovalFixture(t, target, "one-way-door-guard.sh", "#!/usr/bin/env bash\n")
	if err := os.Symlink(target, hooks); err != nil {
		t.Fatal(err)
	}
	ownership := &OwnershipManifest{
		Version: OwnershipSchemaVersion,
		ManagedSymlinks: map[string]ManagedSymlinkMeta{
			hooks: {Harness: "shared", Kind: "asset", LinkTarget: &target},
		},
	}
	if err := SaveOwnershipManifest(DefaultOwnershipPath(home), ownership); err != nil {
		t.Fatal(err)
	}
	verified := writeRemovalFixture(t, home, ".claude/settings.json", removalClaudeFixture)
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[` + codexCombinedHook + `] }]}}`
	ambiguous := writeRemovalFixture(t, home, ".codex/hooks.json", body)

	checkedOrder := false
	atomicWriteHook = func(path string, data []byte, mode fs.FileMode, replaceSymlink bool) error {
		if path == verified {
			checkedOrder = true
			if !isRegularFileFollow(filepath.Join(hooks, "one-way-door-guard.sh")) {
				return errors.New("shared wrapper removed before verified hook cleanup")
			}
		}
		return atomicWriteBytesDirect(path, data, mode, replaceSymlink)
	}
	t.Cleanup(func() { atomicWriteHook = nil })

	res, err := ApplyUninstall(home, "", nil, "")
	if err != nil {
		t.Fatal(err)
	}
	if !checkedOrder || pathExistsNoFollow(hooks) || len(res.HookRemovedFiles) != 1 || res.HookRemovedFiles[0] != verified {
		t.Fatalf("shared wrapper or verified hook was not cleaned up: %+v", res)
	}
	if len(res.HookSkipped) != 1 || res.HookSkipped[0].Target != ambiguous || res.HookSkipped[0].Manual == "" {
		t.Fatalf("missing manual recovery guidance: %+v", res.HookSkipped)
	}
	if got, err := os.ReadFile(ambiguous); err != nil || string(got) != body {
		t.Fatalf("ambiguous hook changed: %q, %v", got, err)
	}
}
