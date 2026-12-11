package install

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestSafetyHookBackupPermissionsAndRollback(t *testing.T) {
	opts := safetyHookTestOptions(t, "claude-code", "codex", "opencode")
	settings := filepath.Join(opts.Home, ".claude", "settings.json")
	unrelated := filepath.Join(opts.Home, ".claude", "unrelated.json")
	original := "{\"custom\": true}\n"
	writeSafetyHookFixture(t, settings, original)
	writeSafetyHookFixture(t, unrelated, "{}\n")
	if err := os.Chmod(settings, 0o640); err != nil {
		t.Fatal(err)
	}
	defer setUmaskZero()()

	result, err := ApplyInstall(opts)
	if err != nil {
		t.Fatal(err)
	}
	assertSafetyHookMode(t, settings, 0o640)
	assertSafetyHookMode(t, filepath.Join(opts.Home, ".codex", "hooks.json"), 0o600)
	assertSafetyHookMode(t, filepath.Join(opts.Home, ".config", "opencode", "plugins", "engentic-one-way-door-guard.ts"), 0o600)
	backup := filepath.Join(opts.BackupRoot, *result.Timestamp)
	for _, dir := range []string{opts.BackupRoot, backup, filepath.Join(backup, "files")} {
		assertSafetyHookMode(t, dir, 0o700)
	}
	raw, err := os.ReadFile(*result.ManifestPath)
	if err != nil {
		t.Fatal(err)
	}
	var manifest BackupManifest
	if err := json.Unmarshal(raw, &manifest); err != nil {
		t.Fatal(err)
	}
	var settingsBackup string
	for _, rec := range manifest.Files {
		if samePath(rec.Target, settings) {
			settingsBackup = rec.BackupFile
			break
		}
	}
	if settingsBackup == "" {
		t.Fatal("missing safety hook settings backup")
	}
	assertSafetyHookMode(t, settingsBackup, 0o600)
	if err := os.Chmod(settings, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Rollback(opts.BackupRoot, *result.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	assertSafetyHookMode(t, settings, 0o640)
	assertSafetyHookMode(t, unrelated, 0o600)
	for path, want := range map[string]string{settings: original, unrelated: "{}\n"} {
		if got, err := os.ReadFile(path); err != nil || string(got) != want {
			t.Fatalf("%s changed: %q, %v", path, got, err)
		}
	}
}

func TestSafetyHookRefusesUnsafeTargetsWithoutMutation(t *testing.T) {
	for _, tt := range []struct {
		name, harness, env, body, want string
	}{
		{name: "leaf symlink", harness: "claude-code", want: "symlinked rule target"},
		{name: "symlinked ancestor", harness: "claude-code", want: "symlinked ancestor"},
		{name: "Claude redirect", harness: "claude-code", env: "CLAUDE_CONFIG_DIR", want: "outside the install home"},
		{name: "Codex redirect", harness: "codex", env: "CODEX_HOME", want: "outside the install home"},
		{name: "OpenCode redirect", harness: "opencode", env: "OPENCODE_CONFIG_DIR_V2", want: "outside the install home"},
		{name: "foreign plugin", harness: "opencode", body: "export default {}", want: "refusing to replace existing safety hook plugin"},
		{name: "malformed JSON", harness: "claude-code", body: "{invalid", want: "expected a UTF-8 JSON object"},
		{name: "invalid hooks object", harness: "claude-code", body: `{"hooks":[]}`, want: "expected hooks to be an object"},
		{name: "invalid hook groups", harness: "claude-code", body: `{"hooks":{"PreToolUse":{}}}`, want: "expected PreToolUse to be an array"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			opts := safetyHookTestOptions(t, tt.harness)
			outside := t.TempDir()
			writeSafetyHookFixture(t, filepath.Join(outside, "settings.json"), "{}")
			settings := filepath.Join(opts.Home, ".claude", "settings.json")
			switch tt.name {
			case "leaf symlink":
				if err := os.MkdirAll(filepath.Dir(settings), 0o700); err != nil {
					t.Fatal(err)
				}
				if err := makeFileLink(filepath.Join(outside, "settings.json"), settings); err != nil {
					if testWindows {
						t.Skipf("file symlinks unavailable: %v", err)
					}
					t.Fatal(err)
				}
			case "symlinked ancestor":
				if err := makeDirLink(outside, filepath.Dir(settings)); err != nil {
					t.Fatal(err)
				}
			case "foreign plugin":
				writeSafetyHookFixture(t, filepath.Join(opts.Home, ".config", "opencode", "plugins", "engentic-one-way-door-guard.ts"), tt.body)
			default:
				if tt.env != "" {
					t.Setenv(tt.env, outside)
				} else {
					writeSafetyHookFixture(t, settings, tt.body)
				}
			}
			before := snapshotSafetyHookFiles(t, opts.Home, outside)
			if _, err := ApplyInstall(opts); err == nil || !strings.Contains(err.Error(), tt.want) {
				t.Fatalf("want %q, got %v", tt.want, err)
			}
			if after := snapshotSafetyHookFiles(t, opts.Home, outside); !reflect.DeepEqual(before, after) {
				t.Fatalf("refusal changed fixture: before %v, after %v", before, after)
			}
		})
	}
}

func TestSafetyHookWriteFailureRecoversAndLeavesNoTemporaryFiles(t *testing.T) {
	opts := safetyHookTestOptions(t, "claude-code", "codex")
	claude := filepath.Join(opts.Home, ".claude", "settings.json")
	codexDir := filepath.Join(opts.Home, ".codex")
	codex := filepath.Join(codexDir, "hooks.json")
	writeSafetyHookFixture(t, claude, "{}")
	writeSafetyHookFixture(t, codex, "{}")
	injected := errors.New("simulated safety-hook write failure")
	atomicWriteHook = func(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error {
		if target == codex {
			return injected
		}
		return atomicWriteBytesDirect(target, data, mode, allowReplaceSymlink)
	}
	t.Cleanup(func() { atomicWriteHook = nil })

	if _, err := ApplyInstall(opts); err == nil || !strings.Contains(err.Error(), injected.Error()) {
		t.Fatalf("want injected failure, got %v", err)
	}
	for _, path := range []string{claude, codex} {
		if got, err := os.ReadFile(path); err != nil || string(got) != "{}" {
			t.Fatalf("%s not recovered: %q, %v", path, got, err)
		}
		entries, err := os.ReadDir(filepath.Dir(path))
		if err != nil || len(entries) != 1 || entries[0].Name() != filepath.Base(path) {
			t.Fatalf("unexpected files after rollback: %v, %v", entries, err)
		}
	}
}

func TestSafetyHookRecoveryRefusesRedirectedParent(t *testing.T) {
	opts := safetyHookTestOptions(t, "claude-code", "codex")
	claude := filepath.Join(opts.Home, ".claude", "settings.json")
	codex := filepath.Join(opts.Home, ".codex", "hooks.json")
	writeSafetyHookFixture(t, claude, "{}")
	writeSafetyHookFixture(t, codex, "{}")
	outside := t.TempDir()
	foreign := filepath.Join(outside, "settings.json")
	var hookBytes []byte
	atomicWriteHook = func(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error {
		if target == codex {
			var err error
			hookBytes, err = os.ReadFile(claude)
			if err != nil {
				t.Fatal(err)
			}
			writeSafetyHookFixture(t, foreign, string(hookBytes))
			dir := filepath.Dir(claude)
			if err := os.Rename(dir, dir+"-original"); err != nil {
				t.Fatal(err)
			}
			if err := makeDirLink(outside, dir); err != nil {
				t.Fatal(err)
			}
			return errors.New("simulated later hook write failure")
		}
		return atomicWriteBytesDirect(target, data, mode, allowReplaceSymlink)
	}
	t.Cleanup(func() { atomicWriteHook = nil })

	_, installErr := ApplyInstall(opts)
	got, err := os.ReadFile(foreign)
	if err != nil || string(got) != string(hookBytes) || len(hookBytes) == 0 {
		t.Fatalf("recovery changed the outside file: %q, %v", got, err)
	}
	if installErr == nil || !strings.Contains(installErr.Error(), "Refusing rollback through symlinked ancestor") {
		t.Fatalf("expected rollback path refusal, got %v", installErr)
	}
}

func safetyHookTestOptions(t *testing.T, harnesses ...string) ApplyOptions {
	t.Helper()
	for _, key := range toklessRedirects {
		t.Setenv(key, "")
	}
	home := t.TempDir()
	return ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Only: harnesses, InstallSafetyHooks: true},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	}
}

func writeSafetyHookFixture(t *testing.T, path, body string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
}

func assertSafetyHookMode(t *testing.T, path string, want uint32) {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if !modeMatches(info.Mode(), want) {
		t.Errorf("%s mode = %04o, want %04o", path, unixModeFromFS(info.Mode()), want)
	}
}

func snapshotSafetyHookFiles(t *testing.T, roots ...string) map[string]string {
	t.Helper()
	state := map[string]string{}
	for _, root := range roots {
		err := filepath.WalkDir(root, func(path string, entry fs.DirEntry, err error) error {
			if err != nil {
				return err
			}
			if isSymlink(path) {
				state[path], err = os.Readlink(path)
			} else if entry.IsDir() {
				state[path] = "directory"
			} else {
				var data []byte
				data, err = os.ReadFile(path)
				state[path] = string(data)
			}
			return err
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	return state
}
