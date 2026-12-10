package install

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func makeSyntheticRepo(t *testing.T) string {
	t.Helper()
	repo := t.TempDir()
	for _, rel := range []struct {
		path    string
		content string
	}{
		{"VERSION", "0.4.0\n"},
		{"rules/core.md", "# Universal Engineering Core Rules\n\nKeep changes small.\n"},
		{"rules/style.md", "# Style\n\nBe concise.\n"},
		{"rules/tools.md", "# Tools\n\nVerify everything.\n"},
		{"contracts/WORKFLOW.md", "# Workflow\n"},
		{"contracts/PLAN-FORMAT.md", "# Plan Format\n"},
		{"hooks/one-way-door-guard.sh", "#!/usr/bin/env bash\nexit 0\n"},
		{"scripts/validate-workflow.py", "#!/usr/bin/env python3\n"},
		{"schemas/handoff.json", "{}\n"},
		{"skills/quick-task/SKILL.md", "---\nname: quick-task\ndescription: Quick task.\n---\n\n# Quick Task\n"},
		{"bin/agent-kit", "#!/bin/sh\n"},
	} {
		full := filepath.Join(repo, filepath.FromSlash(rel.path))
		if err := os.MkdirAll(filepath.Dir(full), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(full, []byte(rel.content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return repo
}

func TestBackupConfidentialityUnderPermissiveUmaskAndModeRestore(t *testing.T) {
	// Umask is process-wide; do not run in parallel.
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	claudeMD := filepath.Join(home, ".claude", "CLAUDE.md")
	codexMD := filepath.Join(home, ".codex", "AGENTS.md")
	for _, f := range []struct {
		path string
		body string
		mode fs.FileMode
	}{
		{claudeMD, "# Claude private\n", 0o644},
		{codexMD, "# Codex private\n", 0o640},
	} {
		if err := os.MkdirAll(filepath.Dir(f.path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(f.path, []byte(f.body), 0o600); err != nil {
			t.Fatal(err)
		}
		if err := os.Chmod(f.path, f.mode); err != nil {
			t.Fatal(err)
		}
	}

	defer setUmaskZero()()

	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{
			Home:     home,
			RepoRoot: repo,
			Only:     []string{"claude-code", "codex"},
		},
		BackupRoot: backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	bdir := filepath.Join(backups, *res.Timestamp)
	filesDir := filepath.Join(bdir, "files")
	ownPath := DefaultOwnershipPath(home)

	for _, dirPath := range []string{backups, bdir, filesDir} {
		info, err := os.Stat(dirPath)
		if err != nil {
			t.Fatal(err)
		}
		if got := unixModeFromFS(info.Mode()); !modeMatches(info.Mode(), 0o700) {
			t.Errorf("%s mode = %04o, want 0700", dirPath, got)
		}
	}

	rawMan, err := os.ReadFile(*res.ManifestPath)
	if err != nil {
		t.Fatal(err)
	}
	var man BackupManifest
	if err := json.Unmarshal(rawMan, &man); err != nil {
		t.Fatal(err)
	}
	for _, fpath := range []string{*res.ManifestPath, ownPath} {
		info, err := os.Stat(fpath)
		if err != nil {
			t.Fatal(err)
		}
		if got := unixModeFromFS(info.Mode()); !modeMatches(info.Mode(), 0o600) {
			t.Errorf("%s mode = %04o, want 0600", fpath, got)
		}
	}
	for _, rec := range man.Files {
		info, err := os.Stat(rec.BackupFile)
		if err != nil {
			t.Fatal(err)
		}
		if got := unixModeFromFS(info.Mode()); !modeMatches(info.Mode(), 0o600) {
			t.Errorf("backup file %s mode = %04o, want 0600", rec.BackupFile, got)
		}
		if rec.ModeBefore == nil {
			t.Errorf("missing mode_before for %s", rec.Target)
		}
	}

	// Mutate live modes, then verify rollback restores exact recorded modes.
	if err := os.Chmod(claudeMD, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(codexMD, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Rollback(backups, *res.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	for path, want := range map[string]uint32{claudeMD: 0o644, codexMD: 0o640} {
		info, err := os.Stat(path)
		if err != nil {
			t.Fatal(err)
		}
		if got := unixModeFromFS(info.Mode()); !modeMatches(info.Mode(), want) {
			t.Errorf("restored %s mode = %04o, want %04o", path, got, want)
		}
	}
}

func TestPrivateDirectoryBackupAndRestoreUnderUmaskZero(t *testing.T) {
	if testWindows {
		t.Skip("backup refuses reparse points and umask is a no-op on Windows; POSIX covers this case")
	}
	root := t.TempDir()
	target := filepath.Join(root, "skill")
	if err := os.MkdirAll(filepath.Join(target, "nested"), 0o755); err != nil {
		t.Fatal(err)
	}
	nestedFile := filepath.Join(target, "nested", "file")
	if err := os.WriteFile(nestedFile, []byte("custom"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := makeDirLink("../../outside", filepath.Join(target, "link")); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(target, 0o751); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(nestedFile, 0o640); err != nil {
		t.Fatal(err)
	}

	restoreUmask := setUmaskZero()
	backupDir := filepath.Join(root, "backup")
	rec, err := createPrivateBackupDirectory(target, backupDir)
	restoreUmask()
	if err != nil {
		t.Fatal(err)
	}

	if info, err := os.Stat(backupDir); err != nil || !modeMatches(info.Mode(), 0o700) {
		t.Fatalf("backupDir mode = %v, err = %v", info.Mode(), err)
	}
	if info, err := os.Stat(filepath.Join(backupDir, "nested", "file")); err != nil || !modeMatches(info.Mode(), 0o600) {
		t.Fatalf("backup file mode = %v, err = %v", info.Mode(), err)
	}

	if err := os.RemoveAll(target); err != nil {
		t.Fatal(err)
	}
	if err := makeDirLink("managed", target); err != nil {
		t.Fatal(err)
	}
	if err := restoreBackupDirectory(rec); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(nestedFile)
	if err != nil || string(data) != "custom" {
		t.Fatalf("restored file = %q, %v", data, err)
	}
	if lt, err := os.Readlink(filepath.Join(target, "link")); err != nil || lt != "../../outside" {
		t.Fatalf("restored link = %q, %v", lt, err)
	}
	if info, err := os.Stat(target); err != nil || !modeMatches(info.Mode(), 0o751) {
		t.Fatalf("restored dir mode = %04o, %v", unixModeFromFS(info.Mode()), err)
	}
	if info, err := os.Stat(nestedFile); err != nil || !modeMatches(info.Mode(), 0o640) {
		t.Fatalf("restored file mode = %04o, %v", unixModeFromFS(info.Mode()), err)
	}
}

func TestRestoreCleansReadOnlyStagingDirectoryAfterFailure(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "skill")
	nested := filepath.Join(target, "nested")
	if err := os.MkdirAll(nested, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(nested, "file"), []byte("custom"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(nested, 0o500); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(target, 0o500); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_ = os.Chmod(target, 0o700)
		_ = os.Chmod(nested, 0o700)
	})

	rec, err := createPrivateBackupDirectory(target, filepath.Join(root, "backup"))
	if err != nil {
		t.Fatal(err)
	}
	_ = os.Chmod(target, 0o700)
	_ = os.Chmod(nested, 0o700)
	if err := os.RemoveAll(target); err != nil {
		t.Fatal(err)
	}

	replacePathHook = func(src, dst string) error {
		return errors.New("simulated rename failure")
	}
	defer func() { replacePathHook = nil }()

	if err := restoreBackupDirectory(rec); err == nil {
		t.Fatal("expected restore failure")
	}
	if pathExistsNoFollow(target) {
		t.Fatal("target should not exist after failed restore")
	}
	matches, _ := filepath.Glob(filepath.Join(root, ".skill.*"))
	if len(matches) != 0 {
		t.Fatalf("staging dirs leaked: %v", matches)
	}
	if data, err := os.ReadFile(filepath.Join(root, "backup", "nested", "file")); err != nil || string(data) != "custom" {
		t.Fatalf("backup damaged: %q, %v", data, err)
	}
}

func TestPreflightRefusesLiveAndDanglingSymlinkedRuleTargets(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	dotfiles := filepath.Join(home, "dotfiles")
	if err := os.MkdirAll(dotfiles, 0o755); err != nil {
		t.Fatal(err)
	}
	dotClaude := filepath.Join(dotfiles, "CLAUDE.md")
	if err := os.WriteFile(dotClaude, []byte("dotfiles rules\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(home, ".claude"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(home, ".codex"), 0o755); err != nil {
		t.Fatal(err)
	}
	cMD := filepath.Join(home, ".claude", "CLAUDE.md")
	xMD := filepath.Join(home, ".codex", "AGENTS.md")
	if err := makeFileLink(dotClaude, cMD); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(xMD, []byte("codex rules\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	}); err == nil {
		t.Fatal("expected refusal for live symlinked rule target")
	}
	if !isSymlink(cMD) {
		t.Fatal("symlink was replaced")
	}
	if pathExistsNoFollow(backups) {
		t.Fatal("backups created despite preflight refusal")
	}

	// Now test dangling symlink on second target.
	_ = os.Remove(cMD)
	_ = os.WriteFile(cMD, []byte("regular claude\n"), 0o644)
	_ = os.Remove(xMD)
	if err := makeFileLink(filepath.Join(dotfiles, "missing.md"), xMD); err != nil {
		t.Fatal(err)
	}
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	}); err == nil {
		t.Fatal("expected refusal for dangling symlinked rule target")
	}
	if !isSymlink(xMD) {
		t.Fatal("dangling symlink modified")
	}
	if data, _ := os.ReadFile(cMD); string(data) != "regular claude\n" {
		t.Fatalf("first target mutated before refusal: %q", data)
	}
	if pathExistsNoFollow(backups) {
		t.Fatal("backups created despite preflight refusal")
	}
}

func TestPreflightBlocksPartialUpdateWhenSecondTargetIsDirectory(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	if err := os.MkdirAll(filepath.Join(home, ".claude"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(home, ".codex", "AGENTS.md"), 0o755); err != nil {
		t.Fatal(err)
	}
	cMD := filepath.Join(home, ".claude", "CLAUDE.md")
	if err := os.WriteFile(cMD, []byte("original claude\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	}); err == nil {
		t.Fatal("expected refusal when second target is directory")
	}
	if data, _ := os.ReadFile(cMD); string(data) != "original claude\n" {
		t.Fatalf("claude file mutated: %q", data)
	}
	if pathExistsNoFollow(backups) {
		t.Fatal("backups created on preflight failure")
	}
}

func TestMidApplyFailureAndCrashBeforeAppliedFlagRollsBackCleanly(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	cMD := filepath.Join(home, ".claude", "CLAUDE.md")
	xMD := filepath.Join(home, ".codex", "AGENTS.md")
	for p, text := range map[string]string{cMD: "orig claude\n", xMD: "orig codex\n"} {
		_ = os.MkdirAll(filepath.Dir(p), 0o755)
		_ = os.WriteFile(p, []byte(text), 0o644)
	}

	writeManifestHook = func(path string, manifest *BackupManifest) error {
		appliedFiles := 0
		for _, f := range manifest.Files {
			if f.Applied {
				appliedFiles++
			}
		}
		if appliedFiles == 1 {
			return errors.New("simulated crash right after first atomic write")
		}
		return writeBackupManifestDirect(path, manifest)
	}
	defer func() { writeManifestHook = nil }()

	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	}); err == nil {
		t.Fatal("expected simulated crash")
	}
	writeManifestHook = nil

	entries, err := os.ReadDir(backups)
	if err != nil || len(entries) != 1 {
		t.Fatalf("expected 1 backup dir, got %v, %v", entries, err)
	}
	ts := entries[0].Name()
	rb, err := Rollback(backups, ts, false, false)
	if err != nil {
		t.Fatal(err)
	}
	if rb.RestoredFiles != 1 {
		t.Fatalf("restored_files = %d, want 1", rb.RestoredFiles)
	}
	if data, _ := os.ReadFile(cMD); string(data) != "orig claude\n" {
		t.Fatalf("claude not restored: %q", data)
	}
	if data, _ := os.ReadFile(xMD); string(data) != "orig codex\n" {
		t.Fatalf("codex changed: %q", data)
	}
	if pathExistsNoFollow(filepath.Join(home, ".agents", "agent-kit", "releases")) {
		t.Fatal("mid-apply rollback must remove newly materialized release store")
	}
}

func TestOutOfOrderRollbackAndForceSemantics(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")

	r1, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	r2, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}

	// Out-of-order rollback refused even with --force.
	for _, force := range []bool{false, true} {
		if _, err := Rollback(backups, *r1.Timestamp, force, false); err == nil || !strings.Contains(err.Error(), *r2.Timestamp) {
			t.Fatalf("force=%v: expected out-of-order error naming %s, got %v", force, *r2.Timestamp, err)
		}
	}

	// Post-install edit blocks rollback without --force, succeeds with --force.
	xMD := filepath.Join(home, ".codex", "AGENTS.md")
	if err := os.WriteFile(xMD, []byte("manual post-install edit\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := Rollback(backups, *r2.Timestamp, false, false); err == nil {
		t.Fatal("expected refusal on modified file without --force")
	}
	if _, err := Rollback(backups, *r2.Timestamp, true, false); err != nil {
		t.Fatalf("rollback with --force failed: %v", err)
	}
	if pathExistsNoFollow(xMD) {
		t.Fatal("created codex rule file was not removed by rollback --force")
	}

	// Rolling back already-rolled-back backup fails.
	if _, err := Rollback(backups, *r2.Timestamp, false, false); err == nil {
		t.Fatal("expected already rolled back refusal")
	}
	// Now r1 rolls back cleanly.
	if _, err := Rollback(backups, *r1.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
}

func TestLegacySplitManifestRollback(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	oldTarget := filepath.Join(home, "old-dir")
	newTarget := filepath.Join(home, "new-dir")
	_ = os.MkdirAll(oldTarget, 0o755)
	_ = os.MkdirAll(newTarget, 0o755)
	link := filepath.Join(home, ".agents", "skills", "quick-task")
	_ = os.MkdirAll(filepath.Dir(link), 0o755)
	_ = makeDirLink(newTarget, link)

	ts := "20260101T000000_000000Z"
	bdir := filepath.Join(backups, ts)
	_ = os.MkdirAll(bdir, 0o700)
	legacyManifest := map[string]any{
		"timestamp":        ts,
		"home":             home,
		"operation":        "install",
		"status":           "completed",
		"files":            []any{},
		"removed_symlinks": []any{map[string]any{"path": link, "link_target": oldTarget, "removed": true}},
		"created_symlinks": []any{map[string]any{"path": link, "link_target": newTarget, "created": true}},
	}
	data, _ := json.Marshal(legacyManifest)
	_ = os.WriteFile(filepath.Join(bdir, "manifest.json"), data, 0o600)

	rb, err := Rollback(backups, ts, false, false)
	if err != nil {
		t.Fatal(err)
	}
	if rb.RestoredSymlinks != 1 || rb.RemovedCreatedSymlinks != 0 {
		t.Fatalf("unexpected rollback counts: %+v", rb)
	}
	if lt, err := os.Readlink(link); err != nil || lt != oldTarget {
		t.Fatalf("link target = %q (%v), want %q", lt, err, oldTarget)
	}
}

func TestMigrationRecoveryAndRetainedDirectoryAndENOTDIRFallback(t *testing.T) {
	repo := makeSyntheticRepo(t)

	t.Run("retained_migration_directories when cleanup fails", func(t *testing.T) {
		home := t.TempDir()
		backups := filepath.Join(home, ".agents", "backups")
		target := filepath.Join(home, ".claude", "skills", "quick-task")
		_ = os.MkdirAll(target, 0o755)
		_ = os.WriteFile(filepath.Join(target, "SKILL.md"), []byte("custom"), 0o644)

		plan, err := PlanMigrate(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}})
		if err != nil {
			t.Fatal(err)
		}
		removeAllStagedHook = func(path string) error {
			return errors.New("simulated cleanup failure")
		}
		res, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}},
			BackupRoot:  backups,
			Migrate:     true,
			ReviewToken: plan.ReviewToken,
		})
		removeAllStagedHook = nil
		if err != nil {
			t.Fatal(err)
		}
		if len(res.RetainedMigrationDirs) != 1 {
			t.Fatalf("expected 1 retained dir, got %v", res.RetainedMigrationDirs)
		}
		if _, err := Rollback(backups, *res.Timestamp, false, false); err != nil {
			t.Fatal(err)
		}
		if data, _ := os.ReadFile(filepath.Join(target, "SKILL.md")); string(data) != "custom" {
			t.Fatalf("restored skill = %q", data)
		}
		if pathExistsNoFollow(res.RetainedMigrationDirs[0]) {
			t.Fatal("staged dir was not moved back during rollback")
		}
	})

	t.Run("ENOTDIR during directory restore preserves symlink on failure", func(t *testing.T) {
		home := t.TempDir()
		backups := filepath.Join(home, ".agents", "backups")
		target := filepath.Join(home, ".claude", "skills", "quick-task")
		_ = os.MkdirAll(target, 0o755)
		_ = os.WriteFile(filepath.Join(target, "SKILL.md"), []byte("original"), 0o644)

		plan, err := PlanMigrate(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}})
		if err != nil {
			t.Fatal(err)
		}
		res, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}},
			BackupRoot:  backups,
			Migrate:     true,
			ReviewToken: plan.ReviewToken,
		})
		if err != nil {
			t.Fatal(err)
		}

		replacePathHook = func(src, dst string) error {
			if dst == target {
				return &os.LinkError{Op: "rename", Old: src, New: dst, Err: notDirErr()}
			}
			return os.Rename(src, dst)
		}
		_, err = Rollback(backups, *res.Timestamp, false, false)
		replacePathHook = nil
		if err == nil {
			t.Fatal("expected simulated ENOTDIR failure")
		}
		if !isSymlink(target) {
			t.Fatal("symlink lost after failed ENOTDIR restore")
		}
		if _, err := Rollback(backups, *res.Timestamp, false, false); err != nil {
			t.Fatalf("retry rollback failed: %v", err)
		}
		if data, _ := os.ReadFile(filepath.Join(target, "SKILL.md")); string(data) != "original" {
			t.Fatalf("skill content = %q", data)
		}
	})

	t.Run("concurrent modification during migration failure recovery is skipped safely", func(t *testing.T) {
		home := t.TempDir()
		backups := filepath.Join(home, ".agents", "backups")
		claude := filepath.Join(home, ".claude", "skills", "quick-task")
		codex := filepath.Join(home, ".agents", "skills", "quick-task")
		for p, body := range map[string]string{claude: "claude orig", codex: "codex orig"} {
			_ = os.MkdirAll(p, 0o755)
			_ = os.WriteFile(filepath.Join(p, "SKILL.md"), []byte(body), 0o644)
		}
		foreign := filepath.Join(home, "foreign-skill")
		_ = os.MkdirAll(foreign, 0o755)
		_ = os.WriteFile(filepath.Join(foreign, "SKILL.md"), []byte("foreign"), 0o644)

		plan, err := PlanMigrate(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code", "codex"}})
		if err != nil {
			t.Fatal(err)
		}
		atomicWriteHook = func(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error {
			if target == filepath.Join(home, ".claude", "CLAUDE.md") {
				_ = os.Remove(codex)
				_ = makeDirLink(foreign, codex)
				return errors.New("simulated rule write failure")
			}
			return atomicWriteBytesDirect(target, data, mode, allowReplaceSymlink)
		}
		_, err = ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code", "codex"}},
			BackupRoot:  backups,
			Migrate:     true,
			ReviewToken: plan.ReviewToken,
		})
		atomicWriteHook = nil
		if err == nil || !strings.Contains(err.Error(), "left concurrently modified targets") {
			t.Fatalf("expected skipped-target recovery error, got %v", err)
		}
		if data, _ := os.ReadFile(filepath.Join(claude, "SKILL.md")); string(data) != "claude orig" {
			t.Fatalf("claude skill not recovered: %q", data)
		}
		if lt, _ := os.Readlink(codex); !readlinkMatches(codex, foreign) {
			t.Fatalf("concurrently modified codex link overwritten: %q", lt)
		}
	})
}

func TestNewerOwnershipManifestBlocksMutationsButAllowsReadOnly(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	ownPath := DefaultOwnershipPath(home)
	raw, _ := os.ReadFile(ownPath)
	var obj map[string]any
	_ = json.Unmarshal(raw, &obj)
	obj["version"] = 3
	upgraded, _ := json.Marshal(obj)
	_ = os.WriteFile(ownPath, upgraded, 0o600)

	// Read-only commands must still work.
	if _, err := PlanInstall(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}}); err != nil {
		t.Fatalf("PlanInstall (read-only) failed on v3 manifest: %v", err)
	}
	doc, err := RunDoctor(home, repo, []string{"codex"}, "")
	if err != nil || doc.Status != "ok" {
		t.Fatalf("RunDoctor (read-only) failed on v3 manifest: status=%v err=%v checks=%+v", doc.Status, err, doc.Checks)
	}

	// Mutating commands must refuse.
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}},
		BackupRoot:  backups,
	}); err == nil || !strings.Contains(err.Error(), "version 3") {
		t.Fatalf("ApplyInstall should refuse v3 manifest, got %v", err)
	}
	if _, err := ApplyUninstall(home, backups, []string{"codex"}, ""); err == nil || !strings.Contains(err.Error(), "version 3") {
		t.Fatalf("ApplyUninstall should refuse v3 manifest, got %v", err)
	}
	if _, err := Rollback(backups, *res.Timestamp, true, false); err == nil || !strings.Contains(err.Error(), "version 3") {
		t.Fatalf("Rollback --force should refuse v3 manifest, got %v", err)
	}
}

func TestPlanMigrateEmitsEmptyMigrationsListOnCleanHome(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	plan, err := PlanMigrate(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}})
	if err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	var obj map[string]any
	if err := json.Unmarshal(raw, &obj); err != nil {
		t.Fatal(err)
	}
	migs, exists := obj["migrations"]
	if !exists {
		t.Fatalf("missing migrations key in JSON: %s", raw)
	}
	list, ok := migs.([]any)
	if !ok || len(list) != 0 {
		t.Fatalf("migrations = %#v, want empty []", migs)
	}
	// Plain PlanInstall omits migrations.
	plain, err := PlanInstall(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}})
	if err != nil {
		t.Fatal(err)
	}
	plainRaw, _ := json.Marshal(plain)
	var plainObj map[string]any
	_ = json.Unmarshal(plainRaw, &plainObj)
	if _, exists := plainObj["migrations"]; exists {
		t.Fatalf("plain PlanInstall should omit migrations key: %s", plainRaw)
	}
}

func TestTrailingSlashOnHomePreservesRollbackOrder(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")

	r1, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home + "/", RepoRoot: repo, Only: []string{"claude-code"}},
		BackupRoot:  backups + "/",
	})
	if err != nil {
		t.Fatal(err)
	}
	r2, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}

	// Simulate an already-persisted manifest with a trailing slash in home.
	raw, err := os.ReadFile(*r1.ManifestPath)
	if err != nil {
		t.Fatal(err)
	}
	var man map[string]any
	_ = json.Unmarshal(raw, &man)
	if man["home"] != filepath.Clean(home) {
		t.Fatalf("manifest recorded uncleaned home %q, want %q", man["home"], filepath.Clean(home))
	}
	man["home"] = home + "/"
	patched, _ := json.Marshal(man)
	if err := os.WriteFile(*r1.ManifestPath, patched, 0o600); err != nil {
		t.Fatal(err)
	}

	if _, err := Rollback(backups, *r1.Timestamp, false, false); err == nil || !strings.Contains(err.Error(), *r2.Timestamp) {
		t.Fatalf("expected out-of-order rollback refusal naming %s, got %v", *r2.Timestamp, err)
	}
}

func TestMigrationRefusesDanglingSymlinkResolvingInsideTarget(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	target := filepath.Join(home, ".claude", "skills", "quick-task")
	if err := os.MkdirAll(target, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(target, "SKILL.md"), []byte("custom"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Dangling symlink outside target whose target resolves inside the migration directory.
	danglingOwn := filepath.Join(home, "outside-own.json")
	if err := makeFileLink(filepath.Join(target, "ownership.json"), danglingOwn); err != nil {
		t.Fatal(err)
	}

	plan, err := PlanMigrate(PlanOptions{
		Home:          home,
		RepoRoot:      repo,
		Only:          []string{"claude-code"},
		OwnershipPath: danglingOwn,
	})
	if err != nil {
		t.Fatal(err)
	}
	_, err = ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{
			Home:          home,
			RepoRoot:      repo,
			Only:          []string{"claude-code"},
			OwnershipPath: danglingOwn,
		},
		BackupRoot:  backups,
		Migrate:     true,
		ReviewToken: plan.ReviewToken,
	})
	if err == nil || !strings.Contains(err.Error(), "ownership manifest resolves inside target") {
		t.Fatalf("expected overlap refusal before backup, got %v", err)
	}
	if pathExistsNoFollow(backups) {
		t.Fatal("backups directory created despite migration overlap refusal")
	}
	if isSymlink(target) {
		t.Fatal("migration target replaced despite overlap refusal")
	}
	if data, _ := os.ReadFile(filepath.Join(target, "SKILL.md")); string(data) != "custom" {
		t.Fatalf("skill file modified: %q", data)
	}
	// Symlink loop does not hang resolveNonStrict.
	loopA := filepath.Join(home, "loop-a")
	loopB := filepath.Join(home, "loop-b")
	_ = makeFileLink(loopB, loopA)
	_ = makeFileLink(loopA, loopB)
	_ = resolveNonStrict(filepath.Join(loopA, "missing"))
}

func TestTOCTOUAbortBetweenPlanAndApplyLeavesNoBackup(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	cMD := filepath.Join(home, ".claude", "CLAUDE.md")
	_ = os.MkdirAll(filepath.Dir(cMD), 0o755)
	_ = os.WriteFile(cMD, []byte("before\n"), 0o644)

	beforeTOCTOUCheckHook = func() {
		_ = os.WriteFile(cMD, []byte("concurrent edit\n"), 0o644)
	}
	defer func() { beforeTOCTOUCheckHook = nil }()

	_, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}},
		BackupRoot:  backups,
	})
	if err == nil || !strings.Contains(err.Error(), "changed between planning and mutation") {
		t.Fatalf("expected TOCTOU refusal, got %v", err)
	}
	if data, _ := os.ReadFile(cMD); string(data) != "concurrent edit\n" {
		t.Fatalf("concurrent edit overwritten: %q", data)
	}
	if pathExistsNoFollow(backups) {
		t.Fatal("backup directory created despite TOCTOU abort")
	}
}

func TestMigrationRechecksReviewTokenAfterBackups(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	target := filepath.Join(home, ".claude", "skills", "quick-task")
	_ = os.MkdirAll(target, 0o755)
	skillFile := filepath.Join(target, "SKILL.md")
	_ = os.WriteFile(skillFile, []byte("original"), 0o644)

	plan, err := PlanMigrate(PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}})
	if err != nil {
		t.Fatal(err)
	}
	firstWrite := true
	writeManifestHook = func(path string, manifest *BackupManifest) error {
		if err := writeBackupManifestDirect(path, manifest); err != nil {
			return err
		}
		if firstWrite {
			firstWrite = false
			_ = os.WriteFile(skillFile, []byte("changed during backup"), 0o644)
		}
		return nil
	}
	defer func() { writeManifestHook = nil }()

	_, err = ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"claude-code"}},
		BackupRoot:  backups,
		Migrate:     true,
		ReviewToken: plan.ReviewToken,
	})
	if err == nil || !strings.Contains(err.Error(), "changed after preview") {
		t.Fatalf("expected post-backup review_token error, got %v", err)
	}
	if isSymlink(target) {
		t.Fatal("target replaced despite post-backup token mismatch")
	}
	if data, _ := os.ReadFile(skillFile); string(data) != "changed during backup" {
		t.Fatalf("skill file = %q", data)
	}
	if pathExistsNoFollow(filepath.Join(home, ".claude", "CLAUDE.md")) {
		t.Fatal("rule file written despite post-backup token mismatch")
	}
}

func TestRollbackForceRejectsNewerSavedOwnershipBackup(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	ownPath := filepath.Join(home, "custom-ownership.json")
	_ = os.WriteFile(ownPath, []byte("{}"), 0o600)

	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}, OwnershipPath: ownPath},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	rawMan, err := os.ReadFile(*res.ManifestPath)
	if err != nil {
		t.Fatal(err)
	}
	var man map[string]any
	_ = json.Unmarshal(rawMan, &man)
	ownBakRec := man["ownership_backup"].(map[string]any)
	savedPath := ownBakRec["backup_file"].(string)
	newerBytes := []byte(`{"version":3,"managed_files":{},"managed_symlinks":{}}`)
	_ = os.WriteFile(savedPath, newerBytes, 0o600)
	ownBakRec["sha256_before"] = sha256Bytes(newerBytes)
	patchedMan, _ := json.Marshal(man)
	_ = os.WriteFile(*res.ManifestPath, patchedMan, 0o600)

	rule := filepath.Join(home, ".codex", "AGENTS.md")
	ruleBefore, _ := os.ReadFile(rule)
	if _, err := Rollback(backups, *res.Timestamp, true, false); err == nil || !strings.Contains(err.Error(), "Use a newer agent-kit checkout") {
		t.Fatalf("expected newer manifest refusal on saved ownership backup, got %v", err)
	}
	if ruleAfter, _ := os.ReadFile(rule); string(ruleAfter) != string(ruleBefore) {
		t.Fatal("rule file mutated despite saved ownership backup refusal")
	}
}

func TestTempCleanupOnSymlinkReplaceAndForcedWriteFailure(t *testing.T) {
	dir := t.TempDir()
	link := filepath.Join(dir, "skill-link")
	_ = makeFileLink("old-target", link)

	replacePathHook = func(src, dst string) error {
		return errors.New("simulated rename error")
	}
	defer func() { replacePathHook = nil }()

	if err := atomicSymlinkReplace(link, "new-target"); err == nil {
		t.Fatal("expected atomicSymlinkReplace failure")
	}
	if lt, _ := os.Readlink(link); lt != "old-target" {
		t.Fatalf("symlink changed: %q", lt)
	}
	if err := atomicWriteBytesDirect(link, []byte("forced"), 0o600, true); err == nil {
		t.Fatal("expected forced symlink-replace failure")
	}
	if lt, _ := os.Readlink(link); lt != "old-target" {
		t.Fatalf("symlink changed after forced write failure: %q", lt)
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != 1 || entries[0].Name() != "skill-link" {
		t.Fatalf("temp files leaked in %s: %v", dir, entries)
	}
}

func TestRollbackIgnoresUnrelatedSiblingManifestWithUnknownFilesSchema(t *testing.T) {
	repo := makeSyntheticRepo(t)
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")

	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, RepoRoot: repo, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	// Sibling backup for another home with an incompatible "files" field shape.
	siblingDir := filepath.Join(backups, "20990101T000000_000000Z")
	_ = os.MkdirAll(siblingDir, 0o700)
	_ = os.WriteFile(
		filepath.Join(siblingDir, "manifest.json"),
		[]byte(`{"timestamp":"20990101T000000_000000Z","home":"/other/home","status":"completed","files":"future-shape"}`),
		0o600,
	)

	if _, err := Rollback(backups, *res.Timestamp, false, false); err != nil {
		t.Fatalf("rollback failed due to unrelated sibling manifest schema: %v", err)
	}
}
