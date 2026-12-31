//go:build !windows

package main

import (
	"maps"
	"os"
	"path/filepath"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
)

func TestInstallerHonorsHarnessConfigHomes(t *testing.T) {
	for _, tc := range []struct {
		name       string
		harness    string
		envKey     string
		configRel  string
		siblingRel string
		rulesRel   string
		skillsRel  string
	}{
		{
			name:       "codex home A",
			harness:    "codex",
			envKey:     "CODEX_HOME",
			configRel:  "codex-a",
			siblingRel: "config.toml",
			rulesRel:   "AGENTS.md",
			skillsRel:  "home/.agents/skills",
		},
		{
			name:       "codex home B",
			harness:    "codex",
			envKey:     "CODEX_HOME",
			configRel:  "codex-b",
			siblingRel: "config.toml",
			rulesRel:   "AGENTS.md",
			skillsRel:  "home/.agents/skills",
		},
		{
			name:       "opencode xdg",
			harness:    "opencode",
			envKey:     "XDG_CONFIG_HOME",
			configRel:  "xdg",
			siblingRel: "opencode/opencode.json",
			rulesRel:   "opencode/AGENTS.md",
			skillsRel:  "xdg/opencode/skills",
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			home := filepath.Join(root, "home")
			configHome := filepath.Join(root, tc.configRel)
			sibling := filepath.Join(configHome, filepath.FromSlash(tc.siblingRel))
			siblingData := []byte("{\"theme\":\"keep\"}\n")
			migrationWrite(t, sibling, string(siblingData))
			migrationCheck(t, os.MkdirAll(home, 0o755))

			for _, key := range []string{"CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2", "XDG_CONFIG_HOME"} {
				t.Setenv(key, "")
			}
			t.Setenv(tc.envKey, configHome)
			t.Setenv("HOME", home)
			t.Setenv("USERPROFILE", home)

			defaultRule := filepath.Join(home, ".codex", "AGENTS.md")
			if tc.harness == "opencode" {
				defaultRule = filepath.Join(home, ".config", "opencode", "AGENTS.md")
			}
			rulesPath := filepath.Join(configHome, filepath.FromSlash(tc.rulesRel))
			skillsDir := filepath.Join(root, filepath.FromSlash(tc.skillsRel))

			beforeDryRun := migrationSnapshot(t, root)
			plan := lifecycleCommand[install.InstallPlan](t, home, 0, "install", "--dry-run", "--only", tc.harness)
			if len(plan.Writes) != 1 || plan.Writes[0].Target != rulesPath || plan.Writes[0].Error != "" {
				t.Fatalf("want rules preview at %s, got %+v", rulesPath, plan.Writes)
			}
			skillLinks := 0
			for _, link := range plan.CreateSymlinks {
				if link.Kind != "skill" {
					continue
				}
				skillLinks++
				if filepath.Dir(link.Path) != skillsDir {
					t.Fatalf("skill link %s not under %s", link.Path, skillsDir)
				}
			}
			if skillLinks == 0 {
				t.Fatal("preview planned no skill links")
			}
			if !maps.Equal(beforeDryRun, migrationSnapshot(t, root)) {
				t.Fatal("dry-run modified filesystem")
			}

			applied := lifecycleApply(t, home, "--only", tc.harness)
			if applied.AppliedFiles != 1 || applied.CreatedSymlinks == 0 {
				t.Fatalf("unexpected apply result: %+v", applied)
			}
			lifecycleFile(t, rulesPath)
			migrationAbsent(t, defaultRule)
			lifecycleFile(t, sibling)
			if got := migrationRead(t, sibling); got != string(siblingData) {
				t.Fatalf("sibling config changed: %q", got)
			}
			lifecycleDoctor(t, home, "ok", "--only", tc.harness)

			beforeRepeat := migrationSnapshot(t, root)
			repeated := lifecycleCommand[install.ApplyResult](t, home, 0, "install", "--apply", "--only", tc.harness)
			if repeated.Timestamp != nil || repeated.AppliedFiles != 0 || repeated.CreatedSymlinks != 0 || repeated.UpdatedSymlinks != 0 || repeated.RemovedSymlinks != 0 {
				t.Fatalf("repeat apply wrote state: %+v", repeated)
			}
			if !maps.Equal(beforeRepeat, migrationSnapshot(t, root)) {
				t.Fatal("repeat apply modified filesystem")
			}
			if got := migrationRead(t, sibling); got != string(siblingData) {
				t.Fatalf("sibling config changed after repeat apply: %q", got)
			}
		})
	}
}
