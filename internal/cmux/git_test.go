//go:build !windows

package cmux

import (
	"os"
	"path/filepath"
	"testing"
)

func cmuxGitTestRepo(t *testing.T, dir string) string {
	t.Helper()
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	cmuxExecTestGit(t, dir, "init", "-q")
	cmuxExecTestGit(t, dir, "config", "user.name", "Tester")
	cmuxExecTestGit(t, dir, "config", "user.email", "t@example.invalid")
	if err := os.WriteFile(filepath.Join(dir, "file.txt"), []byte(dir), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, ".gitignore"), []byte(".worktrees/\n"), 0644); err != nil {
		t.Fatal(err)
	}
	cmuxExecTestGit(t, dir, "add", "file.txt", ".gitignore")
	cmuxExecTestGit(t, dir, "commit", "-qm", "root")
	return cmuxExecTestGit(t, dir, "rev-parse", "HEAD")
}

func TestResolvePathSymlinkBeforeDotDot(t *testing.T) {
	root := t.TempDir()
	elsewhere := filepath.Join(root, "elsewhere")
	inner := filepath.Join(elsewhere, "inner")
	elsewhereSHA := cmuxGitTestRepo(t, elsewhere)
	if err := os.MkdirAll(inner, 0755); err != nil {
		t.Fatal(err)
	}
	local := filepath.Join(root, "local")
	cmuxGitTestRepo(t, local)
	if err := os.Symlink(inner, filepath.Join(local, "alias")); err != nil {
		t.Fatal(err)
	}
	aliasRepo := local + "/alias/.."
	if got, want := resolvePath(aliasRepo), resolvePath(filepath.Join(root, "elsewhere")); got != want {
		t.Fatalf("resolvePath(%q) = %q, want %q", aliasRepo, got, want)
	}
	plan, err := BuildDispatchPlan(PlanOptions{Repo: aliasRepo, HeadSHA: elsewhereSHA, ReviewerCmd: "opencode"})
	if err != nil {
		t.Fatal(err)
	}
	if plan.ResolvedSHA != elsewhereSHA {
		t.Fatalf("resolved SHA = %q, want elsewhere HEAD %q", plan.ResolvedSHA, elsewhereSHA)
	}
	if want := resolvePath(filepath.Join(elsewhere, ".git")); plan.GitCommonDir != want {
		t.Fatalf("common dir = %q, want %q", plan.GitCommonDir, want)
	}
	missing := filepath.Join(root, "a") + "/missing/../b"
	if got, want := resolvePath(missing), filepath.Join(resolvePath(root), "a", "b"); got != want {
		t.Fatalf("resolvePath(%q) = %q, want %q", missing, got, want)
	}
}
