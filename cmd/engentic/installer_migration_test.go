//go:build !windows

package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
)

const (
	claudeSkill   = "/.claude/skills/engentic-patch"
	codexSkill    = "/.agents/skills/engentic-patch"
	currentSkill  = "/.agents/engentic/current/skills/engentic-patch"
	ownershipFile = "/.agents/engentic-ownership.json"
)

func migrationCheck(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func migrationWrite(t *testing.T, path, content string) {
	t.Helper()
	migrationCheck(t, os.MkdirAll(filepath.Dir(path), 0755))
	migrationCheck(t, os.WriteFile(path, []byte(content), 0644))
}

func migrationRead(t *testing.T, path string) string {
	t.Helper()
	b, err := os.ReadFile(path)
	migrationCheck(t, err)
	return string(b)
}

func migrationLink(t *testing.T, path string) string {
	t.Helper()
	dest, err := os.Readlink(path)
	migrationCheck(t, err)
	return dest
}

func migrationAbsent(t *testing.T, path string) {
	t.Helper()
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Fatalf("expected %s absent, got %v", path, err)
	}
}

func migrationMode(t *testing.T, path string, want os.FileMode) {
	t.Helper()
	info, err := os.Lstat(path)
	migrationCheck(t, err)
	if info.Mode() != want {
		t.Fatalf("%s mode %v, want %v", path, info.Mode(), want)
	}
}

// Include directory entries, modes, raw link text and file contents without following links.
func migrationSnapshot(t *testing.T, home string) map[string]string {
	t.Helper()
	tree := map[string]string{}
	migrationCheck(t, filepath.Walk(home, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return err
		}
		var data string
		switch {
		case info.Mode().IsRegular():
			data = migrationRead(t, path)
		case info.Mode()&os.ModeSymlink != 0:
			data = migrationLink(t, path)
		}
		tree[path] = info.Mode().String() + data
		return nil
	}))
	return tree
}

func migrationCLI(t *testing.T, home string, want int, args ...string) (string, string) {
	t.Helper()
	var out, stderr strings.Builder
	args = append(args, "--home", home)
	if code := run(args, &out, &stderr); code != want {
		t.Fatalf("%v exit %d, want %d: %s %s", args, code, want, stderr.String(), out.String())
	}
	return out.String(), stderr.String()
}

func migrationRefused(t *testing.T, home, diagnostic string, args ...string) {
	t.Helper()
	before := migrationSnapshot(t, home)
	_, stderr := migrationCLI(t, home, 1, args...)
	if !regexp.MustCompile(diagnostic).MatchString(stderr) {
		t.Fatalf("%v: expected %q in %q", args, diagnostic, stderr)
	}
	if !maps.Equal(before, migrationSnapshot(t, home)) {
		t.Fatalf("%v modified home", args)
	}
}

type migrationResult struct {
	Timestamp      string
	ManifestPath   string `json:"manifest_path"`
	MigratedSkills int    `json:"migrated_skills"`
	ReviewToken    string `json:"review_token"`
	Migrations     []install.MigrationItem
}

func migrationInstall(t *testing.T, home string, args ...string) migrationResult {
	t.Helper()
	stdout, _ := migrationCLI(t, home, 0, append([]string{"install"}, args...)...)
	var result migrationResult
	migrationCheck(t, json.Unmarshal([]byte(stdout), &result))
	return result
}

func migrationPreview(t *testing.T, home string, extra ...string) migrationResult {
	t.Helper()
	return migrationInstall(t, home, append([]string{"--only", "claude-code", "--migrate", "--dry-run"}, extra...)...)
}

func migrationApply(t *testing.T, home, token string, extra ...string) migrationResult {
	t.Helper()
	return migrationInstall(t, home, append([]string{"--only", "claude-code", "--migrate", "--apply", "--review-token", token}, extra...)...)
}

func migrationBackup(t *testing.T, path string) install.BackupManifest {
	t.Helper()
	var backup install.BackupManifest
	migrationCheck(t, json.Unmarshal([]byte(migrationRead(t, path)), &backup))
	return backup
}

func TestInstallerNewerOwnershipBlocksMutations(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	own := home + "/custom-ownership.json"
	migrationWrite(t, own, "{}")
	result := migrationInstall(t, home, "--apply", "--only", "codex", "--ownership-file", own)
	original := migrationRead(t, own)
	var data map[string]any
	migrationCheck(t, json.Unmarshal([]byte(original), &data))
	data["version"] = 3
	newer, err := json.Marshal(data)
	migrationCheck(t, err)
	migrationWrite(t, own, string(newer))
	for _, args := range [][]string{{"install", "--apply"}, {"uninstall"}, {"rollback", result.Timestamp, "--force"}} {
		migrationRefused(t, home, "version 3.*version 2", append(args, "--only", "codex", "--ownership-file", own)...)
	}
	migrationWrite(t, own, original)
	backup := migrationBackup(t, result.ManifestPath)
	migrationWrite(t, backup.OwnershipBackup.BackupFile, string(newer))
	backup.OwnershipBackup.SHA256Before = fmt.Sprintf("%x", sha256.Sum256(newer))
	raw, err := json.Marshal(backup)
	migrationCheck(t, err)
	migrationWrite(t, result.ManifestPath, string(raw))
	migrationRefused(t, home, "version 3", "rollback", result.Timestamp, "--force")
}

func TestInstallerInvalidMigrationOptions(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	const migrate = "--migrate requires --dry-run or --apply"
	const token = "--review-token requires --migrate --apply"
	for _, tc := range []struct {
		args       []string
		diagnostic string
	}{
		{[]string{"doctor", "--migrate"}, migrate},
		{[]string{"uninstall", "--migrate"}, migrate},
		{[]string{"rollback", "unused", "--migrate"}, migrate},
		{[]string{"install", "--apply", "--review-token", "unused"}, token},
		{[]string{"install", "--migrate", "--dry-run", "--review-token", "unused"}, token},
	} {
		out, stderr := migrationCLI(t, home, 1, tc.args...)
		entries, err := os.ReadDir(home)
		migrationCheck(t, err)
		if out != "" || !strings.Contains(stderr, tc.diagnostic) || len(entries) != 0 {
			t.Fatalf("%v: stdout=%q stderr=%q home=%v", tc.args, out, stderr, entries)
		}
	}
}

func TestInstallerRollbackPreflightsChecksumsAndRule(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	migrationInstall(t, home, "--apply", "--only", "claude-code")
	rule := home + "/.codex/AGENTS.md"
	migrationWrite(t, rule, "# User rules\n")
	result := migrationInstall(t, home, "--apply", "--only", "codex")
	backup := migrationBackup(t, result.ManifestPath)
	for path, label := range map[string]string{backup.OwnershipBackup.BackupFile: "ownership backup ", backup.Files[0].BackupFile: ""} {
		original := migrationRead(t, path)
		migrationWrite(t, path, "tampered")
		migrationRefused(t, home, "Backup checksum mismatch for "+label, "rollback", result.Timestamp)
		migrationWrite(t, path, original)
	}
	migrationWrite(t, rule, "# Changed after install\n")
	migrationRefused(t, home, "was modified after install", "rollback", result.Timestamp)
	migrationCheck(t, os.Remove(rule))
	migrationRefused(t, home, "was removed or replaced after install", "rollback", result.Timestamp)
}

func TestInstallerMigrationRollbackDirectoryBackup(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	migrationWrite(t, target+"/nested/local.txt", "local data")
	migrationWrite(t, target+"/SKILL.md", "# User skill")
	result := migrationApply(t, home, migrationPreview(t, home).ReviewToken)
	dir := migrationBackup(t, result.ManifestPath).Directories[0].BackupDir
	migrationCheck(t, os.Rename(dir, dir+"-moved"))
	migrationRefused(t, home, "Directory backup missing", "rollback", result.Timestamp)
	migrationCheck(t, os.Rename(dir+"-moved", dir))
	nested := dir + "/nested"
	migrationCheck(t, os.Rename(nested, nested+"-moved"))
	migrationCheck(t, os.Symlink(nested+"-moved", nested))
	migrationRefused(t, home, "Invalid backup directory", "rollback", result.Timestamp)
}

func TestInstallerMigrationRollbackModesAndOwnership(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	migrationWrite(t, target+"/SKILL.md", "custom")
	migrationCheck(t, os.Chmod(target+"/SKILL.md", 0640))
	migrationCheck(t, os.Symlink("../../outside", target+"/relative-link"))
	original := `{"version":1,"managed_files":{},"managed_symlinks":{}}` + "\n"
	migrationWrite(t, home+ownershipFile, original)
	result := migrationApply(t, home, migrationPreview(t, home).ReviewToken)
	migrationCLI(t, home, 0, "rollback", result.Timestamp)
	migrationMode(t, target+"/SKILL.md", 0640)
	if migrationRead(t, home+ownershipFile) != original || migrationRead(t, target+"/SKILL.md") != "custom" || migrationLink(t, target+"/relative-link") != "../../outside" {
		t.Fatal("rollback changed ownership, skill contents or link text")
	}
}

func TestInstallerReviewTokenBindsModesHarnessesAndLinkText(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	migrationWrite(t, target+"/SKILL.md", "private user content")
	migrationCheck(t, os.Chmod(target+"/SKILL.md", 0644))
	stdout, _ := migrationCLI(t, home, 0, "install", "--migrate", "--dry-run", "--only", "claude-code")
	var first migrationResult
	migrationCheck(t, json.Unmarshal([]byte(stdout), &first))
	if strings.Contains(stdout, "private user content") {
		t.Fatal("preview exposed skill content")
	}
	if first.ReviewToken == migrationPreview(t, home, "--only", "codex").ReviewToken {
		t.Fatal("token ignored harnesses")
	}
	migrationCheck(t, os.Chmod(target+"/SKILL.md", 0600))
	if first.ReviewToken == migrationPreview(t, home).ReviewToken {
		t.Fatal("token ignored mode")
	}
	migrationCheck(t, os.RemoveAll(target))
	migrationCheck(t, os.Symlink("missing-one", target))
	token := migrationPreview(t, home).ReviewToken
	migrationCheck(t, os.Remove(target))
	migrationCheck(t, os.Symlink("missing-two", target))
	if token == migrationPreview(t, home).ReviewToken {
		t.Fatal("token ignored link text")
	}
}

func TestInstallerMigrationRequiresMatchingPreviewToken(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	migrationWrite(t, target+"/SKILL.md", "original")
	token := migrationPreview(t, home).ReviewToken
	if token == "" || token != migrationPreview(t, home).ReviewToken {
		t.Fatal("missing or unstable token")
	}
	reject := func(extra ...string) {
		t.Helper()
		migrationCLI(t, home, 1, append([]string{"install", "--only", "claude-code", "--migrate", "--apply"}, extra...)...)
		migrationAbsent(t, home+"/.agents/backups")
	}
	reject()
	reject("--review-token", "wrong")
	migrationWrite(t, target+"/SKILL.md", "changed")
	reject("--review-token", token)
	if migrationRead(t, target+"/SKILL.md") != "changed" {
		t.Fatal("stale token changed skill")
	}
	migrationApply(t, home, migrationPreview(t, home).ReviewToken)
	migrationLink(t, target)
}

func TestInstallerMigrationRollbackRefusesSymlinkedAncestor(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	skills := home + "/.claude/skills"
	migrationWrite(t, home+claudeSkill+"/SKILL.md", "custom")
	result := migrationApply(t, home, migrationPreview(t, home).ReviewToken)
	migrationCheck(t, os.Rename(skills, home+"/moved"))
	migrationCheck(t, os.Symlink(home+"/moved", skills))
	migrationRefused(t, home, "symlinked ancestor", "rollback", result.Timestamp)
	migrationLink(t, home+"/moved/engentic-patch")
}

func migrationSource(t *testing.T) string {
	t.Helper()
	src, err := filepath.Abs("../../skills/engentic-patch")
	migrationCheck(t, err)
	return src
}

func migrationRelativeLink(t *testing.T, path, dest string) string {
	t.Helper()
	migrationCheck(t, os.MkdirAll(filepath.Dir(path), 0755))
	parent, err := filepath.EvalSymlinks(filepath.Dir(path))
	migrationCheck(t, err)
	realDest, err := filepath.EvalSymlinks(dest)
	migrationCheck(t, err)
	rel, err := filepath.Rel(parent, realDest)
	migrationCheck(t, err)
	migrationCheck(t, os.Symlink(rel, path))
	return rel
}

func TestInstallerMigrationScopeAndPreviewImmutability(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + codexSkill
	migrationCheck(t, os.CopyFS(target, os.DirFS(migrationSource(t))))
	migrationCheck(t, os.Chmod(target+"/SKILL.md", 0644))
	extra := home + "/.agents/skills/my-custom-skill/SKILL.md"
	migrationWrite(t, extra, "unrelated")
	migrationWrite(t, home+claudeSkill+"/SKILL.md", "claude customization")
	before := migrationSnapshot(t, home)
	preview := migrationInstall(t, home, "--only", "codex", "--migrate", "--dry-run")
	if preview.Migrations[0].Equivalence != "equivalent" || !maps.Equal(before, migrationSnapshot(t, home)) {
		t.Fatal("preview changed home or missed equivalent skill")
	}
	migrationInstall(t, home, "--only", "codex", "--migrate", "--apply", "--review-token", preview.ReviewToken)
	migrationLink(t, target)
	if migrationRead(t, extra) != "unrelated" || migrationRead(t, home+claudeSkill+"/SKILL.md") != "claude customization" {
		t.Fatal("changed out-of-scope skills")
	}
}

func TestInstallerMigrationEquivalenceComparesFileModes(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	migrationCheck(t, os.CopyFS(target, os.DirFS(migrationSource(t))))
	migrationCheck(t, os.Chmod(target+"/SKILL.md", 0600))
	if migrationPreview(t, home).Migrations[0].Equivalence != "different" {
		t.Fatal("preview ignored file mode")
	}
}

func TestInstallerMigrationRefusesSymlinkedSkillParent(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	outside := home + "/outside/engentic-patch/SKILL.md"
	migrationWrite(t, outside, "outside")
	migrationCheck(t, os.Mkdir(home+"/.claude", 0755))
	migrationCheck(t, os.Symlink(home+"/outside", home+"/.claude/skills"))
	migrationRefused(t, home, "symlinked ancestor", "install", "--only", "claude-code", "--migrate", "--apply")
	if migrationRead(t, outside) != "outside" {
		t.Fatal("changed external skill")
	}
}

func TestInstallerMigrationPreviewLinksAndUnsafeTargets(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	rel := migrationRelativeLink(t, target, migrationSource(t))
	preview := migrationPreview(t, home)
	if item := preview.Migrations[0]; item.Type != "relative-symlink" || item.Equivalence != "equivalent" {
		t.Fatalf("unexpected migration %+v", item)
	}
	result := migrationApply(t, home, preview.ReviewToken)
	if migrationLink(t, target) != home+currentSkill {
		t.Fatal("wrong managed skill target")
	}
	migrationCLI(t, home, 0, "rollback", result.Timestamp)
	if migrationLink(t, target) != rel {
		t.Fatal("did not restore relative symlink")
	}
	home = t.TempDir()
	target = home + claudeSkill
	migrationWrite(t, target, "foreign file")
	preview = migrationPreview(t, home)
	if preview.Migrations[0].Type != "file" {
		t.Fatal("preview missed file")
	}
	migrationCLI(t, home, 1, "install", "--migrate", "--apply", "--only", "claude-code", "--review-token", preview.ReviewToken)
	if migrationRead(t, target) != "foreign file" {
		t.Fatal("overwrote foreign file")
	}
}

func migrationOwned(t *testing.T, home string, paths ...string) {
	t.Helper()
	var ownership install.OwnershipManifest
	migrationCheck(t, json.Unmarshal([]byte(migrationRead(t, home+ownershipFile)), &ownership))
	for _, path := range paths {
		if _, ok := ownership.ManagedSymlinks[path]; !ok {
			t.Fatalf("missing ownership of %s", path)
		}
	}
}

func TestInstallerMigrationPreservesCustomSkill(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	target := home + claudeSkill
	foreign := home + "/.claude/skills/my-custom-skill/SKILL.md"
	dead := home + "/.claude/skills/dead-skill"
	migrationWrite(t, target+"/SKILL.md", "custom content")
	migrationWrite(t, foreign, "unrelated")
	migrationCheck(t, os.Symlink("missing-target", dead))
	checkForeign := func() {
		t.Helper()
		if migrationRead(t, foreign) != "unrelated" || migrationLink(t, dead) != "missing-target" {
			t.Fatal("modified unrelated skills")
		}
	}
	preview := migrationPreview(t, home)
	if item := preview.Migrations[0]; item.Path != target || item.Type != "directory" || item.Equivalence != "different" {
		t.Fatalf("unexpected migration %+v", item)
	}
	if migrationRead(t, target+"/SKILL.md") != "custom content" {
		t.Fatal("preview changed skill")
	}
	result := migrationApply(t, home, preview.ReviewToken)
	migrationLink(t, target)
	migrationOwned(t, home, target)
	checkForeign()
	migrationCLI(t, home, 0, "rollback", result.Timestamp)
	info, err := os.Lstat(target)
	migrationCheck(t, err)
	if !info.IsDir() || migrationRead(t, target+"/SKILL.md") != "custom content" {
		t.Fatal("custom skill not restored")
	}
	checkForeign()
}

func TestInstallerMigrationRefusesProtectedOwnershipPath(t *testing.T) {
	t.Parallel()
	for _, symlink := range []bool{false, true} {
		home := t.TempDir()
		target := home + claudeSkill
		migrationWrite(t, target+"/SKILL.md", "custom")
		own := target + "/ownership.json"
		outside := home + "/outside-ownership.json"
		diagnostic := "ownership manifest.*engentic-patch"
		if symlink {
			migrationCheck(t, os.Symlink(outside, own))
			diagnostic = "ownership manifest path is inside target"
		}
		preview := migrationPreview(t, home, "--ownership-file", own)
		migrationRefused(t, home, diagnostic, "install", "--only", "claude-code", "--migrate", "--apply", "--review-token", preview.ReviewToken, "--ownership-file", own)
		migrationAbsent(t, outside)
		migrationAbsent(t, home+"/.agents/backups")
		info, err := os.Lstat(target)
		migrationCheck(t, err)
		if !info.IsDir() || migrationRead(t, target+"/SKILL.md") != "custom" {
			t.Fatal("refusal changed skill")
		}
		if !symlink {
			migrationCheck(t, os.RemoveAll(target))
			migrationRelativeLink(t, target, migrationSource(t))
			result := migrationApply(t, home, migrationPreview(t, home).ReviewToken)
			if result.MigratedSkills != 1 || migrationLink(t, target) != home+currentSkill {
				t.Fatal("failed to migrate relative link")
			}
		}
	}
}

func TestInstallerMigrationCrossHarness(t *testing.T) {
	t.Parallel()
	home := t.TempDir()
	codex, claude := home+codexSkill, home+claudeSkill
	file := codex + "/SKILL.md"
	migrationWrite(t, file, "codex original")
	migrationCheck(t, os.Chmod(file, 0640))
	migrationCheck(t, os.Chmod(codex, 0750))
	relative := migrationRelativeLink(t, claude, codex)
	claudeExtra := home + "/.claude/skills/my-claude-skill/SKILL.md"
	codexExtra := home + "/.agents/skills/my-codex-skill/SKILL.md"
	migrationWrite(t, claudeExtra, "claude extra")
	migrationWrite(t, codexExtra, "codex extra")
	checkExtras := func() {
		t.Helper()
		if migrationRead(t, claudeExtra) != "claude extra" || migrationRead(t, codexExtra) != "codex extra" {
			t.Fatal("modified unrelated skills")
		}
	}
	preview := migrationPreview(t, home, "--only", "codex")
	result := migrationApply(t, home, preview.ReviewToken, "--only", "codex")
	if result.MigratedSkills != 2 || migrationLink(t, claude) != home+currentSkill || migrationLink(t, codex) != home+currentSkill {
		t.Fatal("expected two managed skill links")
	}
	checkExtras()
	migrationOwned(t, home, claude, codex)
	migrationCLI(t, home, 0, "rollback", result.Timestamp)
	if migrationLink(t, claude) != relative || migrationRead(t, file) != "codex original" {
		t.Fatal("rollback changed link text or file contents")
	}
	migrationMode(t, file, 0640)
	migrationMode(t, codex, os.ModeDir|0750)
	checkExtras()
}
