//go:build !windows

package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestCLIMigrationRollbackAndNewerManifest(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	rule, codex := home+"/.claude/CLAUDE.md", home+codexSkill
	claude, opencode := home+claudeSkill, home+"/.config/opencode/skills/engentic-patch"
	migrationWrite(t, rule, "# Personal rules\r\n\r\nKeep me.\r\n")
	migrationCheck(t, os.Chmod(rule, 0640))
	migrationWrite(t, codex+"/SKILL.md", "custom codex skill\n")
	migrationCheck(t, os.Chmod(codex+"/SKILL.md", 0640))
	migrationCheck(t, os.Chmod(codex, 0750))
	migrationCheck(t, os.Symlink("../../outside", codex+"/rel-link"))
	migrationRelativeLink(t, claude, codex)
	foreign := t.TempDir()
	migrationWrite(t, foreign+"/SKILL.md", "abs foreign\n")
	migrationCheck(t, os.MkdirAll(filepath.Dir(opencode), 0755))
	migrationCheck(t, os.Symlink(foreign, opencode))
	before := migrationSnapshot(t, home)
	apply := func() migrationResult {
		preview := migrationInstall(t, home, "--migrate", "--dry-run")
		result := migrationInstall(t, home, "--migrate", "--apply", "--review-token", preview.ReviewToken)
		if result.MigratedSkills != 3 {
			t.Fatalf("migrated %d skills, want 3", result.MigratedSkills)
		}
		return result
	}
	first := apply()
	for _, path := range []string{codex, claude, opencode} {
		migrationLink(t, path)
	}
	invoke := func(args ...string) map[string]any {
		stdout, _ := migrationCLI(t, home, 0, args...)
		var data map[string]any
		migrationCheck(t, json.Unmarshal([]byte(stdout), &data))
		return data
	}
	rollback := invoke("rollback", first.Timestamp)
	if files, _ := rollback["restored_files"].(float64); files <= 0 || rollback["restored_directories"] != float64(1) {
		t.Fatal(rollback)
	}
	after := migrationSnapshot(t, home)
	for path, original := range before {
		if after[path] != original {
			t.Errorf("rollback changed %s: got %q, want %q", path, after[path], original)
		}
	}

	second := apply()
	var own map[string]any
	migrationCheck(t, json.Unmarshal([]byte(migrationRead(t, home+ownershipFile)), &own))
	if own["version"] != float64(2) {
		t.Fatal(own["version"])
	}
	own["version"] = 3
	newer, err := json.Marshal(own)
	migrationCheck(t, err)
	migrationWrite(t, home+ownershipFile, string(newer))
	if dry := invoke("install", "--dry-run"); dry["mode"] != "dry-run" {
		t.Fatal(dry)
	}
	if doc := invoke("doctor"); doc["status"] != "ok" {
		t.Fatal(doc)
	}
	for _, args := range [][]string{{"install", "--apply"}, {"uninstall"}, {"rollback", second.Timestamp, "--force"}} {
		migrationRefused(t, home, "version 3", args...)
	}
}
