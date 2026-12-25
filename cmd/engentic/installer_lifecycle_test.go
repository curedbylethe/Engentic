//go:build !windows

package main

import (
	"encoding/json"
	"maps"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
)

const (
	claudeRule = "/.claude/CLAUDE.md"
	codexRule  = "/.codex/AGENTS.md"
	contracts  = "/.agents/engentic/contracts"
)

func lifecycleCommand[T any](t *testing.T, home string, code int, args ...string) T {
	t.Helper()
	stdout, stderr := migrationCLI(t, home, code, args...)
	if stderr != "" {
		t.Fatalf("%v: unexpected stderr %q", args, stderr)
	}
	var result T
	migrationCheck(t, json.Unmarshal([]byte(stdout), &result))
	return result
}

func lifecycleApply(t *testing.T, home string, args ...string) install.ApplyResult {
	t.Helper()
	result := lifecycleCommand[install.ApplyResult](t, home, 0, append([]string{"install", "--apply"}, args...)...)
	if result.Timestamp == nil || *result.Timestamp == "" {
		t.Fatal("missing install timestamp")
	}
	return result
}

func lifecycleDoctor(t *testing.T, home, status string, args ...string) install.DoctorReport {
	t.Helper()
	code := 0
	if status == "fail" {
		code = 1
	}
	report := lifecycleCommand[install.DoctorReport](t, home, code, append([]string{"doctor"}, args...)...)
	if report.Status != status {
		t.Fatalf("want %s, got %+v", status, report)
	}
	return report
}

func requireDiagnostic(t *testing.T, report install.DoctorReport, severity, name, detail string) {
	t.Helper()
	for _, check := range report.Checks {
		if check.Severity == severity && check.Check == name && strings.Contains(check.Detail, detail) {
			return
		}
	}
	t.Fatalf("missing %s %s %q in %+v", severity, name, detail, report.Checks)
}

func lifecycleFile(t *testing.T, path string) {
	t.Helper()
	info, err := os.Stat(path)
	migrationCheck(t, err)
	if !info.Mode().IsRegular() {
		t.Fatalf("%s is not a regular file", path)
	}
}

func TestInstallerLifecycle(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	type preview struct {
		Writes         []json.RawMessage `json:"writes"`
		CreateSymlinks []json.RawMessage `json:"create_symlinks"`
		Collisions     []json.RawMessage `json:"collisions"`
	}
	plan := lifecycleCommand[preview](t, home, 0, "install", "--dry-run")
	if len(plan.Writes) != 5 || len(plan.CreateSymlinks) == 0 || plan.Collisions == nil || len(plan.Collisions) != 0 {
		t.Fatalf("unexpected plan: %+v", plan)
	}
	migrationAbsent(t, home+"/.claude")
	migrationAbsent(t, home+"/.agents")
	first := lifecycleCommand[map[string]any](t, home, 0, "install", "--apply")
	if first["applied_files"] != 5.0 || first["created_symlinks"].(float64) <= 0 {
		t.Fatalf("install: %+v", first)
	}
	for _, rel := range []string{contracts + "/WORKFLOW.md", "/.agents/engentic/current/RELEASE.json"} {
		lifecycleFile(t, home+rel)
	}
	migrationAbsent(t, home+"/.agents/engentic/hooks")
	migrationAbsent(t, home+"/.agents/engentic/current/hooks")
	expected := migrationRead(t, "../../skills/engentic-engineer/SKILL.md")
	roots := []string{"/.claude/skills", "/.agents/skills", "/.config/opencode/skills", "/.gemini/config/skills", "/.copilot/skills", "/.cursor/skills"}
	for _, root := range roots {
		for _, name := range []string{"engentic-patch", "engentic-init", "engentic-research", "engentic-debug", "engentic-release"} {
			lifecycleFile(t, home+root+"/"+name+"/SKILL.md")
		}
		link := home + root + "/engentic-engineer"
		migrationLink(t, link)
		if migrationRead(t, link+"/SKILL.md") != expected {
			t.Errorf("engentic-engineer content differs at %s", link)
		}
	}
	lifecycleDoctor(t, home, "ok")
	before := migrationSnapshot(t, home)
	second := lifecycleCommand[map[string]any](t, home, 0, "install", "--apply")
	stamp, present := second["timestamp"]
	if second["applied_files"] != 0.0 || second["created_symlinks"] != 0.0 || second["migrated_skills"] != 0.0 || !present || stamp != nil || !maps.Equal(before, migrationSnapshot(t, home)) {
		t.Fatalf("reinstall changed state: %+v", second)
	}
	lifecycleDoctor(t, home, "ok")
	un := lifecycleCommand[map[string]any](t, home, 0, "uninstall")
	if un["removed_files"] != 5.0 || un["removed_symlinks"].(float64) <= 0 {
		t.Fatalf("uninstall: %+v", un)
	}
	for _, rel := range []string{claudeRule, claudeSkill, contracts} {
		migrationAbsent(t, home+rel)
	}
	for _, root := range roots {
		migrationAbsent(t, home+root+"/engentic-engineer")
	}
	lifecycleCommand[install.RollbackResult](t, home, 0, "rollback", un["timestamp"].(string))
	lifecycleFile(t, home+claudeRule)
	migrationLink(t, home+claudeSkill)
	for _, root := range roots {
		lifecycleFile(t, home+root+"/engentic-engineer/SKILL.md")
	}
	rb := lifecycleCommand[map[string]any](t, home, 0, "rollback", first["timestamp"].(string))
	if rb["restored_files"] != 5.0 || rb["removed_created_symlinks"].(float64) <= 0 {
		t.Fatalf("rollback: %+v", rb)
	}
	migrationAbsent(t, home+claudeRule)
	migrationAbsent(t, home+claudeSkill)
	for _, root := range roots {
		migrationAbsent(t, home+root+"/engentic-engineer")
	}
}

func TestInstallerUpgradeRefreshesManagedBlock(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	first := lifecycleApply(t, home)
	rule := home + claudeRule
	before := migrationRead(t, rule)
	prefix, _, start := strings.Cut(before, install.ManagedStart)
	_, suffix, end := strings.Cut(before, install.ManagedEnd)
	if !start || !end {
		t.Fatal("missing managed block")
	}
	stale := prefix + install.ManagedStart + "\n# stale managed content\n" + install.ManagedEnd + suffix
	migrationWrite(t, rule, stale)
	second := lifecycleApply(t, home)
	refreshed := migrationRead(t, rule)
	if *first.Timestamp == *second.Timestamp || refreshed != before || strings.Count(refreshed, install.ManagedStart) != 1 || strings.Count(refreshed, install.ManagedEnd) != 1 {
		t.Fatal("upgrade failed to refresh managed block with a new backup")
	}
	dir := home + "/.agents/backups/" + *second.Timestamp
	info, err := os.Stat(dir + "/files")
	migrationCheck(t, err)
	manifest := migrationBackup(t, dir+"/manifest.json")
	matches := 0
	for _, rec := range manifest.Files {
		if rec.Target == rule {
			matches++
			if migrationRead(t, rec.BackupFile) != stale {
				t.Fatal("incorrect rule backup")
			}
		}
	}
	if !info.IsDir() || manifest.Operation != "install" || matches != 1 {
		t.Fatalf("unexpected upgrade backup: %+v", manifest)
	}
}

func TestInstallerDoctorOwnership(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	for i, detail := range []string{"Ownership manifest not found", "invalid character"} {
		if i == 1 {
			migrationWrite(t, home+ownershipFile, "{bad json")
		}
		report := lifecycleDoctor(t, home, "fail")
		if len(report.Checks) != 1 {
			t.Fatalf("checks: %+v", report.Checks)
		}
		requireDiagnostic(t, report, "FAIL", "ownership-manifest", detail)
	}
}

func TestInstallerRuleFailures(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	lifecycleApply(t, home, "--only", "codex")
	rule := home + codexRule
	migrationCheck(t, os.Rename(rule, home+"/user-file"))
	check := func(name string) {
		t.Helper()
		requireDiagnostic(t, lifecycleDoctor(t, home, "fail", "--only", "codex"), "FAIL", name, "")
	}
	check("managed-rule-file")
	migrationCheck(t, os.Symlink(home+"/user-file", rule))
	check("managed-rule-file")
	migrationCheck(t, os.Remove(rule))
	migrationWrite(t, rule, "# user rules\n")
	check("managed-rule-block")
	migrationWrite(t, rule, install.ManagedStart+"\n")
	check("managed-rule-delimiters")
	migrationRefused(t, home, "(?s)Uninstall preflight failed.*Malformed or duplicate engentic delimiters", "uninstall", "--only", "codex")
}

func TestInstallerDoctorSkillDrift(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	lifecycleApply(t, home, "--only", "codex")
	requireDiagnostic(t, lifecycleDoctor(t, home, "fail", "--only", "claude-code"), "FAIL", "harness-not-installed", "")
	migrationCheck(t, os.MkdirAll(home+"/.codex/skills/engentic-patch", 0755))
	broken := home + "/.agents/skills/foreign-skill"
	migrationCheck(t, os.Symlink("missing-target", broken))
	report := lifecycleDoctor(t, home, "ok", "--only", "codex")
	requireDiagnostic(t, report, "WARN", "duplicate-skill-discovery", "engentic-patch")
	requireDiagnostic(t, report, "WARN", "foreign-broken-symlinks", broken)
	if migrationLink(t, broken) != "missing-target" {
		t.Fatal("foreign link changed")
	}
	other := home + "/other-skill"
	migrationWrite(t, other+"/SKILL.md", "---\nname: engentic-patch\ndescription: x\n---\n")
	migrationCheck(t, os.Remove(home+codexSkill))
	migrationCheck(t, os.Symlink(other, home+codexSkill))
	requireDiagnostic(t, lifecycleDoctor(t, home, "fail", "--only", "codex"), "FAIL", "managed-symlink-drift", "")
}

func TestInstallerDoctorBrokenAssets(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	lifecycleApply(t, home, "--only", "codex")
	release := home + "/.agents/engentic/current"
	migrationCheck(t, os.Remove(release+"/skills/engentic-patch/SKILL.md"))
	migrationCheck(t, os.Rename(release+"/contracts", release+"/moved-contracts"))
	report := lifecycleDoctor(t, home, "fail", "--only", "codex")
	for _, name := range []string{"skill-integrity", "shared-contracts"} {
		requireDiagnostic(t, report, "FAIL", name, "")
	}
}

func TestInstallerForeignContent(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	const prior = "# My Personal Claude Instructions\n"
	rule := home + claudeRule
	custom := home + "/.claude/skills/my-custom-skill/SKILL.md"
	dead := home + "/.claude/skills/foreign-dead"
	migrationWrite(t, custom, "# custom\n")
	migrationWrite(t, rule, prior)
	migrationCheck(t, os.Symlink(home+"/does-not-exist", dead))
	migrationWrite(t, home+claudeSkill+"/SKILL.md", "# foreign engentic-patch\n")
	migrationRefused(t, home, "(?s)--migrate --dry-run.*move the existing target manually", "install", "--apply", "--only", "claude-code")
	migrationCheck(t, os.RemoveAll(home+claudeSkill))
	result := lifecycleApply(t, home, "--only", "claude-code")
	if result.AppliedFiles != 1 || !strings.Contains(migrationRead(t, rule), strings.TrimSpace(prior)) {
		t.Fatal("unexpected changes to personal rule")
	}
	migrationAbsent(t, home+codexRule)
	lifecycleFile(t, custom)
	migrationLink(t, dead)
	lifecycleCommand[install.UninstallResult](t, home, 0, "uninstall", "--only", "claude-code")
	if migrationRead(t, rule) != prior {
		t.Fatal("personal instructions changed")
	}
	lifecycleFile(t, custom)
	migrationLink(t, dead)
	migrationAbsent(t, home+claudeSkill)
}

func TestInstallerPartialUninstall(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	lifecycleApply(t, home, "--only", "claude-code", "--only", "codex")
	shared := func(path string) map[string]install.ManagedSymlinkMeta {
		t.Helper()
		var own install.OwnershipManifest
		migrationCheck(t, json.Unmarshal([]byte(migrationRead(t, path)), &own))
		maps.DeleteFunc(own.ManagedSymlinks, func(_ string, meta install.ManagedSymlinkMeta) bool { return meta.Harness != "shared" })
		return own.ManagedSymlinks
	}
	before := shared(home + ownershipFile)
	if len(before) < 4 {
		t.Fatalf("shared links: %v", before)
	}
	un := lifecycleCommand[install.UninstallResult](t, home, 0, "uninstall", "--only", "codex")
	backup := migrationBackup(t, *un.ManifestPath)
	for _, path := range []string{home + ownershipFile, backup.OwnershipBackup.BackupFile} {
		if !reflect.DeepEqual(before, shared(path)) {
			t.Fatalf("changed shared ownership in %s", path)
		}
	}
	lifecycleFile(t, home+contracts+"/WORKFLOW.md")
	lifecycleDoctor(t, home, "ok", "--only", "claude-code")
	lifecycleCommand[install.RollbackResult](t, home, 0, "rollback", *un.Timestamp)
	if !reflect.DeepEqual(before, shared(home+ownershipFile)) {
		t.Fatal("rollback changed shared ownership")
	}
	lifecycleDoctor(t, home, "ok", "--only", "claude-code", "--only", "codex")
	lifecycleCommand[install.UninstallResult](t, home, 0, "uninstall", "--only", "claude-code")
	migrationLink(t, home+contracts)
	lifecycleCommand[install.UninstallResult](t, home, 0, "uninstall", "--only", "codex")
	migrationAbsent(t, home+contracts)
}

func TestInstallerRollbackOrder(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	first := lifecycleApply(t, home, "--only", "claude-code")
	second := lifecycleApply(t, home, "--only", "codex")
	migrationLink(t, home+contracts)
	var own install.OwnershipManifest
	migrationCheck(t, json.Unmarshal([]byte(migrationRead(t, home+ownershipFile)), &own))
	codex := false
	for _, meta := range own.ManagedSymlinks {
		codex = codex || meta.Harness == "codex"
	}
	if !codex {
		t.Fatal("missing codex symlink ownership")
	}
	migrationRefused(t, home, *second.Timestamp, "rollback", *first.Timestamp)
	migrationRefused(t, home, *second.Timestamp, "rollback", *first.Timestamp, "--force")
	lifecycleCommand[install.RollbackResult](t, home, 0, "rollback", *second.Timestamp)
	migrationLink(t, home+contracts)
	lifecycleDoctor(t, home, "ok", "--only", "claude-code")
	migrationRefused(t, home, "already", "rollback", *second.Timestamp)
	lifecycleCommand[install.RollbackResult](t, home, 0, "rollback", *first.Timestamp)
	migrationAbsent(t, home+contracts)
	migrationAbsent(t, home+ownershipFile)
}

func TestInstallerPrunesOnlyOwnedObsoleteSkills(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	repo, err := filepath.Abs("../..")
	migrationCheck(t, err)
	retired := home + "/.agents/skills/logo-generator"
	target := repo + "/skills/logo-generator"
	foreign := home + "/.claude/skills/logo-generator"
	custom := home + "/my-custom-logo-skill"
	migrationWrite(t, custom+"/SKILL.md", "---\nname: logo-generator\ndescription: custom\n---\n")
	for link, dest := range map[string]string{retired: target, foreign: custom} {
		migrationCheck(t, os.MkdirAll(filepath.Dir(link), 0755))
		migrationCheck(t, os.Symlink(dest, link))
	}
	raw, err := json.Marshal(install.OwnershipManifest{Version: 1, RepoRoot: repo, ManagedFiles: map[string]install.ManagedFileMeta{}, ManagedSymlinks: map[string]install.ManagedSymlinkMeta{retired: {Harness: "codex", Kind: "skill", LinkTarget: &target}}})
	migrationCheck(t, err)
	migrationWrite(t, home+ownershipFile, string(raw))
	res := lifecycleApply(t, home, "--only", "codex", "--only", "claude-code")
	if res.RemovedSymlinks < 1 || migrationLink(t, foreign) != custom {
		t.Fatal("did not prune only owned obsolete skill")
	}
	migrationAbsent(t, retired)
	migrationAbsent(t, home+"/.agents/engentic/current/skills/logo-generator")
}

func TestUninstallWarnsWhenRemovingLegacyWrapperWithIndirectCaller(t *testing.T) {
	home := t.TempDir()
	t.Setenv("CLAUDE_CONFIG_DIR", "")
	root := filepath.Join(home, ".agents", "engentic")
	hooks := filepath.Join(root, "hooks")
	target := filepath.Join(root, "releases", "old", "hooks")
	wrapper := filepath.Join(hooks, "one-way-door-guard.sh")
	migrationWrite(t, filepath.Join(target, "one-way-door-guard.sh"), "#!/bin/sh\nexit 0\n")
	migrationCheck(t, os.Symlink(target, hooks))
	ownership := &install.OwnershipManifest{
		Version: install.OwnershipSchemaVersion,
		ManagedSymlinks: map[string]install.ManagedSymlinkMeta{
			hooks: {Harness: "shared", Kind: "asset", LinkTarget: &target},
		},
	}
	migrationCheck(t, install.SaveOwnershipManifest(install.DefaultOwnershipPath(home), ownership))

	settings := filepath.Join(home, ".claude", "settings.json")
	const body = `{"hooks":{"PostToolUse":[{"hooks":[{"type":"command","command":"/bin/bash -c 'exec \"$1\"' legacy \"$HOME/.agents/engentic/hooks/one-way-door-guard.sh\""}]}]}}`
	migrationWrite(t, settings, body)
	stdout, stderr := migrationCLI(t, home, 0, "uninstall")
	if !strings.Contains(stderr, wrapper) || !strings.Contains(stderr, "remaining references") {
		t.Errorf("missing manual review warning for removed wrapper: %q", stderr)
	}
	var result install.UninstallResult
	migrationCheck(t, json.Unmarshal([]byte(stdout), &result))
	if result.LegacyHookWrapperRemoved != wrapper || len(result.HookSkipped) != 0 || migrationRead(t, settings) != body {
		t.Fatalf("indirect hook should remain untouched: %+v", result)
	}
	migrationAbsent(t, wrapper)
	stdout, stderr = migrationCLI(t, home, 0, "uninstall")
	if stderr != "" {
		t.Errorf("repeat uninstall warned about a wrapper that was already absent: %q", stderr)
	}
}
