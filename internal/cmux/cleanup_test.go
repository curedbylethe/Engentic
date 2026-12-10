//go:build !windows

package cmux

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func cmuxCleanupManaged(t *testing.T, repo string) string {
	t.Helper()
	sha := cmuxExecTestGit(t, repo, "rev-parse", "HEAD")
	wtRel := filepath.Join(repo, ".worktrees", "review-managed")
	cmuxExecTestGit(t, repo, "worktree", "add", "--detach", wtRel, sha)
	wt := resolvePath(wtRel)
	branch := "main"
	common := resolveAgainst(repo, cmuxExecTestGit(t, repo, "rev-parse", "--git-common-dir"))
	saved, err := LoadManagedWorktrees(common)
	if err != nil {
		t.Fatal(err)
	}
	saved = append(saved, RegistryEntry{Path: wt, HeadSHA: sha, Branch: &branch, CreatedAt: "2024-01-02T03:04:05Z"})
	if err := SaveManagedWorktrees(common, saved); err != nil {
		t.Fatal(err)
	}
	return wt
}

func TestCleanupSymlinkSwapSkipsAndRetains(t *testing.T) {
	repo, _ := cmuxExecTestRepo(t)
	wt := cmuxCleanupManaged(t, repo)
	cmuxExecTestGit(t, repo, "worktree", "remove", wt)
	other := filepath.Join(repo, ".worktrees", "other-live")
	cmuxExecTestGit(t, repo, "worktree", "add", "--detach", other, "HEAD")
	other = resolvePath(other)
	link := filepath.Join(repo, ".worktrees", "review-managed")
	if err := os.Symlink(other, link); err != nil {
		t.Fatal(err)
	}
	res, err := CleanupManagedWorktrees(repo, "", true)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.SkippedDirty) != 1 || res.SkippedDirty[0] != wt || len(res.Remaining) != 1 || res.Remaining[0] != wt || len(res.Removed) != 0 {
		t.Fatalf("result = %+v, want skipped+retained %q", res, wt)
	}
	if _, err := os.Stat(other); err != nil {
		t.Fatalf("target worktree removed: %v", err)
	}
}

func TestCleanupIgnoredFileSkipped(t *testing.T) {
	repo, _ := cmuxExecTestRepo(t)
	gi := filepath.Join(repo, ".gitignore")
	data, err := os.ReadFile(gi)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(gi, append(data, []byte("ignored.txt\n")...), 0644); err != nil {
		t.Fatal(err)
	}
	cmuxExecTestGit(t, repo, "add", ".gitignore")
	cmuxExecTestGit(t, repo, "commit", "-qm", "ignore ignored.txt")
	wt := cmuxCleanupManaged(t, repo)
	if err := os.WriteFile(filepath.Join(wt, "ignored.txt"), []byte("x"), 0644); err != nil {
		t.Fatal(err)
	}
	res, err := CleanupManagedWorktrees(repo, "", true)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.SkippedDirty) != 1 || len(res.Remaining) != 1 || len(res.Removed) != 0 {
		t.Fatalf("result = %+v, want skipped with ignored file", res)
	}
	if _, err := os.Stat(filepath.Join(wt, "ignored.txt")); err != nil {
		t.Fatalf("ignored file removed: %v", err)
	}
}

func TestCleanupStatPermissionErrorSkips(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("root ignores permission bits")
	}
	repo, _ := cmuxExecTestRepo(t)
	wt := cmuxCleanupManaged(t, repo)
	parent := filepath.Dir(wt)
	if err := os.Chmod(parent, 0000); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Chmod(parent, 0755) })
	res, err := CleanupManagedWorktrees(repo, "", true)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.SkippedDirty) != 1 || len(res.Remaining) != 1 || len(res.Removed) != 0 {
		t.Fatalf("result = %+v, want skipped on stat error", res)
	}
}

func TestCleanupRefusesUnregistered(t *testing.T) {
	repo, _ := cmuxExecTestRepo(t)
	stranger := filepath.Join(t.TempDir(), "stranger")
	if err := os.MkdirAll(stranger, 0755); err != nil {
		t.Fatal(err)
	}
	if _, err := CleanupManagedWorktrees(repo, stranger, false); err == nil ||
		!strings.Contains(err.Error(), "is not a registered managed review worktree") {
		t.Fatalf("err = %v, want refusal", err)
	}
	if _, err := os.Stat(stranger); err != nil {
		t.Fatalf("unregistered dir removed: %v", err)
	}

	userWT := filepath.Join(repo, ".worktrees", "user-owned")
	cmuxExecTestGit(t, repo, "worktree", "add", "--detach", userWT, "HEAD")
	if _, err := CleanupManagedWorktrees(repo, userWT, false); err == nil ||
		!strings.Contains(err.Error(), "Refusing cleanup:") {
		t.Fatalf("err = %v, want refusal for user worktree", err)
	}
	if _, err := os.Stat(userWT); err != nil {
		t.Fatalf("user worktree removed: %v", err)
	}
	if _, err := CleanupManagedWorktrees(repo, "", false); err == nil {
		t.Fatal("empty cleanup succeeded, want error")
	}
}

func TestCleanupMissingCountsAsRemoved(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	common := resolveAgainst(repo, cmuxExecTestGit(t, repo, "rev-parse", "--git-common-dir"))
	ghost := resolvePath(filepath.Join(repo, ".worktrees", "ghost"))
	if err := SaveManagedWorktrees(common, []RegistryEntry{{Path: ghost, HeadSHA: sha, CreatedAt: "2024-01-02T03:04:05Z"}}); err != nil {
		t.Fatal(err)
	}
	res, err := CleanupManagedWorktrees(repo, "", true)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Removed) != 1 || res.Removed[0] != ghost || len(res.SkippedDirty) != 0 || len(res.Remaining) != 0 {
		t.Fatalf("result = %+v", res)
	}
}

func TestCleanupDirtySkippedThenRemoved(t *testing.T) {
	repo, _ := cmuxExecTestRepo(t)
	wt := cmuxCleanupManaged(t, repo)
	if err := os.WriteFile(filepath.Join(wt, "note.txt"), []byte("dirty"), 0644); err != nil {
		t.Fatal(err)
	}
	res, err := CleanupManagedWorktrees(repo, "", true)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.SkippedDirty) != 1 || len(res.Remaining) != 1 || len(res.Removed) != 0 {
		t.Fatalf("dirty result = %+v", res)
	}
	if _, err := os.Stat(wt); err != nil {
		t.Fatalf("dirty worktree removed: %v", err)
	}
	if err := os.Remove(filepath.Join(wt, "note.txt")); err != nil {
		t.Fatal(err)
	}
	res, err = CleanupManagedWorktrees(repo, wt, false)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Removed) != 1 || len(res.Remaining) != 0 {
		t.Fatalf("clean result = %+v", res)
	}
	if _, err := os.Stat(wt); !os.IsNotExist(err) {
		t.Fatalf("worktree survives: %v", err)
	}
	list := cmuxExecTestGit(t, repo, "worktree", "list", "--porcelain")
	if strings.Contains(list, "review-managed") {
		t.Fatalf("worktree still listed: %q", list)
	}
}
