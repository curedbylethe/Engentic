//go:build !windows

package main

import (
	"crypto/sha256"
	"fmt"
	"maps"
	"os"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
)

// Pin the on-disk delimiters used by legacy installations.
const (
	legacyRuleStart = "<!-- engentic:managed-rules:start -->"
	legacyRuleEnd   = "<!-- engentic:managed-rules:end -->"
)

func checkRule(t *testing.T, home, want string) {
	t.Helper()
	if got := migrationRead(t, home+codexRule); got != want {
		t.Fatalf("rule = %q, want %q", got, want)
	}
}

func codexUninstall(t *testing.T, home string) string {
	t.Helper()
	result := lifecycleCommand[install.UninstallResult](t, home, 0, "uninstall", "--only", "codex")
	if result.Timestamp == nil {
		t.Fatal("missing uninstall timestamp")
	}
	return *result.Timestamp
}

func codexRollback(t *testing.T, home, timestamp string) {
	t.Helper()
	lifecycleCommand[install.RollbackResult](t, home, 0, "rollback", timestamp, "--only", "codex")
}

func TestPreservationCRLF(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	original := "# Personal instructions\r\n\r\nKeep this text.  \r\n\r\n\r\n"
	migrationWrite(t, home+codexRule, original)
	preview := lifecycleCommand[install.InstallPlan](t, home, 0, "install", "--dry-run", "--only", "codex")
	if len(preview.Writes) == 0 || preview.Writes[0].BeforeSHA256 == nil || *preview.Writes[0].BeforeSHA256 != fmt.Sprintf("%x", sha256.Sum256([]byte(original))) {
		t.Fatalf("incorrect original hash in %+v", preview.Writes)
	}
	checkRule(t, home, original)
	applied := lifecycleApply(t, home, "--only", "codex")
	installed := migrationRead(t, home+codexRule)
	if !strings.HasPrefix(installed, original) || !strings.Contains(installed, legacyRuleStart+"\r\n") || strings.Contains(strings.ReplaceAll(installed, "\r\n", ""), "\n") {
		t.Fatal("install changed user text or line endings")
	}
	again := lifecycleCommand[map[string]any](t, home, 0, "install", "--apply", "--only", "codex")
	if ts, ok := again["timestamp"]; !ok || ts != nil {
		t.Fatalf("expected null timestamp, got %v", again)
	}
	removed := codexUninstall(t, home)
	checkRule(t, home, strings.TrimRight(original, "\r\n")+"\r\n")
	codexRollback(t, home, removed)
	checkRule(t, home, installed)
	codexRollback(t, home, *applied.Timestamp)
	checkRule(t, home, original)
}

func TestPreservationWhitespaceOwnership(t *testing.T) {
	t.Parallel()
	for _, tc := range []struct{ name, original, suffix string }{
		{"missing", "", "\n"}, {"whitespace", "\t \r\n\r\n", ""}, {"empty", "", "\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			home := t.TempDir()
			rule := home + codexRule
			if tc.name != "missing" {
				migrationWrite(t, rule, tc.original)
			}
			lifecycleApply(t, home, "--only", "codex")
			installed := migrationRead(t, rule) + tc.suffix
			migrationWrite(t, rule, installed)
			removed := codexUninstall(t, home)
			if tc.name == "missing" {
				migrationAbsent(t, rule)
			} else {
				checkRule(t, home, tc.original+tc.suffix)
			}
			codexRollback(t, home, removed)
			checkRule(t, home, installed)
		})
	}
}

func TestPreservationCRLFMiddleBlock(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	rule := home + codexRule
	before := "# Personal\u2028instructions\v\f\x1c\x1d\x1e\r\n\r\n\r\n"
	after := "\r\n\r\nKeep\u0085this\u2029paragraph.  \r\n"
	prefix, suffix := before+legacyRuleStart+"\r\n", legacyRuleEnd+"\r\n"+after
	legacy := prefix + "# Old managed rules\r\n" + suffix
	migrationWrite(t, rule, legacy)
	removed := codexUninstall(t, home)
	checkRule(t, home, before+after)
	codexRollback(t, home, removed)
	checkRule(t, home, legacy)
	applied := lifecycleApply(t, home, "--only", "codex")
	installed := checkRuleUpgrade(t, rule, prefix, suffix)
	lifecycleDoctor(t, home, "ok", "--only", "codex")
	removed = codexUninstall(t, home)
	checkRule(t, home, before+after)
	codexRollback(t, home, removed)
	checkRule(t, home, installed)
	codexRollback(t, home, *applied.Timestamp)
	checkRule(t, home, legacy)
}

func checkRuleUpgrade(t *testing.T, rule, prefix, suffix string) string {
	t.Helper()
	installed := migrationRead(t, rule)
	if !strings.HasPrefix(installed, prefix) || !strings.HasSuffix(installed, suffix) || strings.Contains(installed, "# Old managed rules") {
		t.Fatal("upgrade failed to replace only the managed block")
	}
	return installed
}

func TestPreservationUserContent(t *testing.T) {
	t.Parallel()
	home := t.TempDir() + "/home"
	rule := home + codexRule
	before, after := "# Personal instructions\n\n", "\nKeep this paragraph.  \n"
	uninstalled := before + after
	migrationWrite(t, rule, uninstalled)
	migrationCheck(t, os.Chmod(rule, 0640))
	settings := home + "/.codex/config.toml"
	migrationWrite(t, settings, "# User settings\r\n")
	migrationCheck(t, os.Chmod(settings, 0640))
	skill := home + "/my-skill"
	migrationCheck(t, os.Mkdir(skill, 0750))
	migrationWrite(t, skill+"/SKILL.md", "# User-owned skill\n")
	skills := home + "/.agents/skills"
	migrationCheck(t, os.MkdirAll(skills, 0755))
	migrationCheck(t, os.Symlink("../../my-skill", skills+"/custom-skill"))
	migrationCheck(t, os.Symlink("missing-target", skills+"/broken-skill"))
	snapshot := func() map[string]string {
		state := migrationSnapshot(t, skill)
		for _, path := range []string{settings, skills + "/custom-skill", skills + "/broken-skill"} {
			maps.Copy(state, migrationSnapshot(t, path))
		}
		return state
	}
	original := snapshot()
	checkUserState := func() {
		t.Helper()
		migrationMode(t, rule, 0640)
		if !maps.Equal(snapshot(), original) {
			t.Fatal("user settings, skill or links changed")
		}
	}

	first := lifecycleApply(t, home, "--only", "codex")
	checkUserState()
	if !strings.HasPrefix(migrationRead(t, rule), uninstalled) {
		t.Fatal("install changed user text")
	}
	prefix, suffix := before+legacyRuleStart+"\n", legacyRuleEnd+"\n"+after
	legacy := prefix + "# Old managed rules\n" + suffix
	migrationWrite(t, rule, legacy)
	upgraded := lifecycleApply(t, home, "--only", "codex")
	checkUserState()
	if *upgraded.Timestamp == *first.Timestamp {
		t.Fatal("upgrade reused install timestamp")
	}
	installed := checkRuleUpgrade(t, rule, prefix, suffix)
	lifecycleDoctor(t, home, "ok", "--only", "codex")
	checkUserState()
	checkRule(t, home, installed)
	removed := codexUninstall(t, home)
	checkUserState()
	checkRule(t, home, uninstalled)
	codexRollback(t, home, removed)
	checkUserState()
	checkRule(t, home, installed)
	codexRollback(t, home, *upgraded.Timestamp)
	checkUserState()
	checkRule(t, home, legacy)
}
