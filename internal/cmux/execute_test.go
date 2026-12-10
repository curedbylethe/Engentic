//go:build !windows

package cmux

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/unix"
)

func cmuxExecTestGit(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", args...)
	cmd.Dir = dir
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v: %s", args, err, out)
	}
	return strings.TrimSpace(string(out))
}

func cmuxExecTestRepo(t *testing.T) (string, string) {
	t.Helper()
	repo := filepath.Join(t.TempDir(), "repo")
	if err := os.MkdirAll(repo, 0755); err != nil {
		t.Fatal(err)
	}
	cmuxExecTestGit(t, repo, "init", "-q")
	cmuxExecTestGit(t, repo, "config", "user.name", "Tester")
	cmuxExecTestGit(t, repo, "config", "user.email", "t@example.invalid")
	if err := os.WriteFile(filepath.Join(repo, "file.txt"), []byte("one"), 0644); err != nil {
		t.Fatal(err)
	}
	cmuxExecTestGit(t, repo, "add", "file.txt")
	cmuxExecTestGit(t, repo, "commit", "-qm", "root")
	if err := os.WriteFile(filepath.Join(repo, ".gitignore"), []byte(".worktrees/\n"), 0644); err != nil {
		t.Fatal(err)
	}
	cmuxExecTestGit(t, repo, "add", ".gitignore")
	cmuxExecTestGit(t, repo, "commit", "-qm", "ignore worktrees")
	sha := cmuxExecTestGit(t, repo, "rev-parse", "HEAD")
	return repo, sha
}

// writeFakeCmux installs a fake cmux that logs argv, prints stdout to stdout
// and stderrText to stderr, then exits with exitCode.
func writeFakeCmux(t *testing.T, exitCode int, stdout, stderrText string) string {
	t.Helper()
	dir := t.TempDir()
	log := filepath.Join(dir, "argv.log")
	script := fmt.Sprintf("#!/bin/sh\nprintf '<%%s>\\n' \"$@\" >> %s\nprintf '%%s' %s\nprintf '%%s' %s >&2\nexit %d\n",
		quoteShell(log), quoteShell(stdout), quoteShell(stderrText), exitCode)
	path := filepath.Join(dir, "cmux")
	if err := os.WriteFile(path, []byte(script), 0755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", dir+string(os.PathListSeparator)+os.Getenv("PATH"))
	return log
}

func quoteShell(s string) string {
	return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'"
}

func readArgvLog(t *testing.T, log string) string {
	t.Helper()
	data, err := os.ReadFile(log)
	if err != nil {
		t.Fatal(err)
	}
	return string(data)
}

func TestExecuteDispatchDetached(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	if err := os.WriteFile(filepath.Join(repo, "caller-dirty.txt"), []byte("x"), 0644); err != nil {
		t.Fatal(err)
	}
	log := writeFakeCmux(t, 0, "sent", "")
	res, err := ExecuteDispatch(PlanOptions{Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode", Issue: "42"})
	if err != nil {
		t.Fatal(err)
	}
	if res.Stdout != "sent" || res.VerifiedCheckout == nil || !res.VerifiedCheckout.Clean {
		t.Fatalf("result = %+v", res)
	}
	wt := ""
	if res.ReviewWorktree != nil {
		wt = *res.ReviewWorktree
	}
	if wt == "" {
		t.Fatal("no review worktree in result")
	}
	if got := cmuxExecTestGit(t, wt, "rev-parse", "HEAD"); got != sha {
		t.Fatalf("worktree HEAD = %q, want %q", got, sha)
	}
	if out := cmuxExecTestGit(t, wt, "status", "--porcelain"); out != "" {
		t.Fatalf("worktree not clean: %q", out)
	}
	if _, err := os.Stat(filepath.Join(repo, "caller-dirty.txt")); err != nil {
		t.Fatalf("caller tree touched: %v", err)
	}
	argv := readArgvLog(t, log)
	if !strings.Contains(argv, "<new-workspace>") {
		t.Fatalf("cmux argv = %q", argv)
	}
	entries, err := LoadManagedWorktrees(res.GitCommonDir)
	if err != nil || len(entries) != 1 || entries[0].HeadSHA != sha || entries[0].Issue == nil || *entries[0].Issue != "42" {
		t.Fatalf("registry = %+v, %v", entries, err)
	}
	if entries[0].Path != resolvePath(wt) {
		t.Fatalf("registry path = %q, want %q", entries[0].Path, resolvePath(wt))
	}
}

func TestExecuteDispatchCmuxFailureRollsBack(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	writeFakeCmux(t, 1, "", "boom")
	_, common, err := ResolveCommitSHA(repo, sha)
	if err != nil {
		t.Fatal(err)
	}
	_, err = ExecuteDispatch(PlanOptions{Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode"})
	if err == nil || err.Error() != "cmux dispatch failed (exit 1): boom" {
		t.Fatalf("err = %v, want rollback failure message", err)
	}
	entries, err := LoadManagedWorktrees(common)
	if err != nil || len(entries) != 0 {
		t.Fatalf("registry after rollback = %+v, %v; want empty", entries, err)
	}
	list := cmuxExecTestGit(t, repo, "worktree", "list", "--porcelain")
	if strings.Contains(list, "review-") {
		t.Fatalf("worktree still listed: %q", list)
	}
}

func TestExecuteDispatchBlockedByRegistryLock(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	cmuxCleanupManaged(t, repo)
	writeFakeCmux(t, 0, "ok", "")
	common := resolveAgainst(repo, cmuxExecTestGit(t, repo, "rev-parse", "--git-common-dir"))
	lockFile, err := os.OpenFile(filepath.Join(common, "agent-kit-review-worktrees.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		t.Fatal(err)
	}
	if err := unix.Flock(int(lockFile.Fd()), unix.LOCK_EX); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() {
		_, err := ExecuteDispatch(PlanOptions{Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode"})
		done <- err
	}()
	select {
	case err := <-done:
		t.Fatalf("dispatch finished while lock held: %v", err)
	case <-time.After(500 * time.Millisecond):
	}
	if list := cmuxExecTestGit(t, repo, "worktree", "list", "--porcelain"); strings.Contains(list, "review-"+sha[:12]) {
		t.Fatalf("checkout created while lock held: %q", list)
	}
	if err := unix.Flock(int(lockFile.Fd()), unix.LOCK_UN); err != nil {
		t.Fatal(err)
	}
	_ = lockFile.Close()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	entries, err := LoadManagedWorktrees(common)
	if err != nil || len(entries) != 2 {
		t.Fatalf("registry = %+v, %v; want pre-existing + new entry", entries, err)
	}
}

func TestExecuteDispatchMalformedRegistryCreatesNothing(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	writeFakeCmux(t, 0, "ok", "")
	common := resolveAgainst(repo, cmuxExecTestGit(t, repo, "rev-parse", "--git-common-dir"))
	if err := os.WriteFile(filepath.Join(common, RegistryFilename), []byte("{not json"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := ExecuteDispatch(PlanOptions{Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode"}); err == nil {
		t.Fatal("malformed registry dispatch succeeded, want error")
	}
	if list := cmuxExecTestGit(t, repo, "worktree", "list", "--porcelain"); strings.Contains(list, "review-"+sha[:12]) {
		t.Fatalf("checkout created despite malformed registry: %q", list)
	}
}

func TestExecuteDispatchMissingCmux(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	gitPath, err := exec.LookPath("git")
	if err != nil {
		t.Fatal(err)
	}
	bin := t.TempDir()
	if err := os.Symlink(gitPath, filepath.Join(bin, "git")); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", bin)
	_, err = ExecuteDispatch(PlanOptions{Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode"})
	if err == nil || err.Error() != "cmux binary not found on PATH" {
		t.Fatalf("err = %v, want missing-cmux message", err)
	}
}

func TestExecuteDispatchSurface(t *testing.T) {
	repo, sha := cmuxExecTestRepo(t)
	log := writeFakeCmux(t, 0, "ok", "")
	res, err := ExecuteDispatch(PlanOptions{Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode", TargetSurface: "s1", SurfaceCwd: repo})
	if err != nil {
		t.Fatal(err)
	}
	if res.DispatchKind != "existing-surface" || res.VerifiedCheckout == nil {
		t.Fatalf("result = %+v", res)
	}
	if argv := readArgvLog(t, log); !strings.Contains(argv, "<agent>") || !strings.Contains(argv, "<s1>") {
		t.Fatalf("cmux argv = %q", argv)
	}
}
