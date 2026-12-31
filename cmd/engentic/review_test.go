package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/teststub"
)

func reviewTestGit(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", args...)
	cmd.Dir = dir
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v: %s", args, err, out)
	}
	return strings.TrimSpace(string(out))
}

func reviewTestRepo(t *testing.T) (string, string) {
	t.Helper()
	repo := filepath.Join(t.TempDir(), "repo")
	if err := os.MkdirAll(repo, 0755); err != nil {
		t.Fatal(err)
	}
	reviewTestGit(t, repo, "init", "-q")
	reviewTestGit(t, repo, "config", "user.name", "Tester")
	reviewTestGit(t, repo, "config", "user.email", "t@example.invalid")
	if err := os.WriteFile(filepath.Join(repo, "file.txt"), []byte("one"), 0644); err != nil {
		t.Fatal(err)
	}
	reviewTestGit(t, repo, "add", "file.txt")
	reviewTestGit(t, repo, "commit", "-qm", "root")
	if err := os.WriteFile(filepath.Join(repo, ".gitignore"), []byte(".worktrees/\n"), 0644); err != nil {
		t.Fatal(err)
	}
	reviewTestGit(t, repo, "add", ".gitignore")
	reviewTestGit(t, repo, "commit", "-qm", "ignore worktrees")
	return repo, reviewTestGit(t, repo, "rev-parse", "HEAD")
}

func TestMain(m *testing.M) {
	if strings.TrimSuffix(filepath.Base(os.Args[0]), ".exe") == "tokless" {
		os.Exit(fakeSetupTokless())
	}
	if strings.TrimSuffix(filepath.Base(os.Args[0]), ".exe") == "cmux" {
		fmt.Fprint(os.Stdout, os.Getenv("TEST_CMUX_STDOUT"))
		fmt.Fprint(os.Stderr, os.Getenv("TEST_CMUX_STDERR"))
		status, err := strconv.Atoi(os.Getenv("TEST_CMUX_EXIT"))
		if err != nil {
			panic(err)
		}
		os.Exit(status)
	}
	for _, key := range []string{
		"CLAUDE_CONFIG_DIR",
		"CODEX_HOME",
		"OPENCODE_CONFIG_DIR",
		"OPENCODE_CONFIG_DIR_V2",
		"XDG_CONFIG_HOME",
	} {
		_ = os.Unsetenv(key)
	}
	os.Exit(m.Run())
}

func reviewFakeCmux(t *testing.T, exitCode int, stdout, stderrText string) {
	t.Helper()
	dir := teststub.Install(t, "cmux")
	t.Setenv("TEST_CMUX_STDOUT", stdout)
	t.Setenv("TEST_CMUX_STDERR", stderrText)
	t.Setenv("TEST_CMUX_EXIT", strconv.Itoa(exitCode))
	t.Setenv("PATH", dir+string(os.PathListSeparator)+os.Getenv("PATH"))
}

func runReviewCmd(t *testing.T, args ...string) (int, string, string) {
	t.Helper()
	var stdout, stderr bytes.Buffer
	status := runReview(args, &stdout, &stderr)
	return status, stdout.String(), stderr.String()
}

func TestReviewDispatchUsage(t *testing.T) {
	for _, args := range [][]string{nil, {"bogus"}, {"dispatch", "extra"}, {"dispatch", "--bogus"}} {
		if status, _, _ := runReviewCmd(t, args...); status != 2 {
			t.Errorf("runReview(%q) = %d, want 2", args, status)
		}
	}
	if status, stdout, _ := runReviewCmd(t, "dispatch", "-h"); status != 0 || !strings.HasPrefix(stdout, "Usage:") {
		t.Errorf("help = %d %q, want 0 + usage", status, stdout)
	}
	if status, _, stderr := runReviewCmd(t, "dispatch", "--repo", t.TempDir()); status != 2 ||
		!strings.Contains(stderr, "--head-sha is required") {
		t.Errorf("missing head-sha = %d %q, want 2 + message", status, stderr)
	}
	var stdout, stderr bytes.Buffer
	if status := run([]string{"review", "dispatch", "-h"}, &stdout, &stderr); status != 0 {
		t.Errorf("run review dispatch -h = %d, want 0", status)
	}
}

func TestReviewDispatchDryRunCreatesNothing(t *testing.T) {
	repo, sha := reviewTestRepo(t)
	status, stdout, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--issue", "42")
	if status != 0 {
		t.Fatalf("status = %d, stderr = %q", status, stderr)
	}
	var doc map[string]any
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatal(err)
	}
	if doc["mode"] != "dry-run" || doc["resolved_sha"] != sha || doc["issue"] != "42" {
		t.Fatalf("doc = %v", doc)
	}
	if _, err := os.Stat(filepath.Join(repo, ".worktrees")); !os.IsNotExist(err) {
		t.Fatalf(".worktrees created: %v", err)
	}
	common := reviewTestGit(t, repo, "rev-parse", "--git-common-dir")
	if _, err := os.Stat(filepath.Join(repo, common, "engentic-review-worktrees.json")); !os.IsNotExist(err) {
		t.Fatalf("registry created: %v", err)
	}
	if !strings.HasSuffix(stdout, "}\n") {
		t.Fatal("output missing trailing newline")
	}
}

func TestReviewDispatchExecute(t *testing.T) {
	repo, sha := reviewTestRepo(t)
	if err := os.WriteFile(filepath.Join(repo, "caller-dirty.txt"), []byte("x"), 0644); err != nil {
		t.Fatal(err)
	}
	reviewFakeCmux(t, 0, "sent", "")
	status, stdout, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--execute")
	if status != 0 {
		t.Fatalf("status = %d, stderr = %q", status, stderr)
	}
	var doc map[string]any
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatal(err)
	}
	if doc["mode"] != "executed" || doc["stdout"] != "sent" {
		t.Fatalf("doc mode/stdout = %v", doc)
	}
	verified, _ := doc["verified_checkout"].(map[string]any)
	if verified == nil || verified["head_sha"] != sha || verified["clean"] != true {
		t.Fatalf("verified_checkout = %v", doc["verified_checkout"])
	}
	wt, _ := doc["review_worktree"].(string)
	if wt == "" || reviewTestGit(t, wt, "rev-parse", "HEAD") != sha {
		t.Fatalf("review worktree = %q", wt)
	}
	if _, err := os.Stat(filepath.Join(repo, "caller-dirty.txt")); err != nil {
		t.Fatalf("caller tree touched: %v", err)
	}

	reviewFakeCmux(t, 1, "", "boom")
	status, _, stderr = runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--execute")
	if status != 1 || !strings.Contains(stderr, "ERROR: cmux dispatch failed (exit 1): boom") {
		t.Fatalf("failing cmux = %d %q, want 1 + rollback message", status, stderr)
	}
	common := reviewTestGit(t, repo, "rev-parse", "--git-common-dir")
	regData, err := os.ReadFile(filepath.Join(repo, common, "engentic-review-worktrees.json"))
	if err != nil {
		t.Fatal(err)
	}
	var regEntries []map[string]any
	if err := json.Unmarshal(regData, &regEntries); err != nil {
		t.Fatal(err)
	}
	if len(regEntries) != 1 || regEntries[0]["path"] != wt {
		t.Fatalf("registry after rollback = %v, want exactly the first worktree", regEntries)
	}
	if _, err := os.Stat(wt); err != nil {
		t.Fatalf("registered worktree missing after rollback: %v", err)
	}
	var stdoutBuf bytes.Buffer
	if status := runReview([]string{"dispatch", "--repo", repo, "--cleanup-all"}, &stdoutBuf, &bytes.Buffer{}); status != 0 {
		t.Fatalf("cleanup-all after rollback = %d, want 0 (only the first worktree remains)", status)
	}
}

func TestReviewDispatchCleanup(t *testing.T) {
	repo, sha := reviewTestRepo(t)
	reviewFakeCmux(t, 0, "ok", "")
	status, stdout, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--execute")
	if status != 0 {
		t.Fatalf("execute: %d %q", status, stderr)
	}
	var doc map[string]any
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatal(err)
	}
	wt, _ := doc["review_worktree"].(string)

	userWT := filepath.Join(repo, ".worktrees", "user-owned")
	reviewTestGit(t, repo, "worktree", "add", "--detach", userWT, sha)
	if status, _, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--cleanup-worktree", userWT); status != 1 ||
		!strings.Contains(stderr, "is not a registered managed review worktree") {
		t.Fatalf("user worktree cleanup = %d %q", status, stderr)
	}
	if _, err := os.Stat(userWT); err != nil {
		t.Fatalf("user worktree removed: %v", err)
	}

	if err := os.WriteFile(filepath.Join(wt, "note.txt"), []byte("dirty"), 0644); err != nil {
		t.Fatal(err)
	}
	status, stdout, _ = runReviewCmd(t, "dispatch", "--repo", repo, "--cleanup-all")
	if status != 1 {
		t.Fatalf("dirty cleanup = %d, want 1", status)
	}
	var cleanup map[string]any
	if err := json.Unmarshal([]byte(stdout), &cleanup); err != nil {
		t.Fatal(err)
	}
	if _, hasMode := cleanup["mode"]; hasMode {
		t.Fatalf("cleanup doc must not have mode key: %v", cleanup)
	}
	if len(cleanup["skipped_dirty"].([]any)) != 1 || len(cleanup["removed"].([]any)) != 0 {
		t.Fatalf("dirty cleanup = %v", cleanup)
	}
	if err := os.Remove(filepath.Join(wt, "note.txt")); err != nil {
		t.Fatal(err)
	}
	if status, stdout, _ := runReviewCmd(t, "dispatch", "--repo", repo, "--cleanup-worktree", wt); status != 0 {
		t.Fatalf("clean removal = %d, want 0", status)
	} else if err := json.Unmarshal([]byte(stdout), &cleanup); err != nil {
		t.Fatal(err)
	} else if len(cleanup["removed"].([]any)) != 1 || len(cleanup["remaining"].([]any)) != 0 {
		t.Fatalf("clean cleanup = %v", cleanup)
	}
	if _, err := os.Stat(wt); !os.IsNotExist(err) {
		t.Fatalf("worktree survives: %v", err)
	}
	reviewTestGit(t, repo, "worktree", "remove", "--force", userWT)
}

func TestReviewDispatchEmptyCleanupWorktreeRefuses(t *testing.T) {
	repo, sha := reviewTestRepo(t)
	reviewFakeCmux(t, 0, "ok", "")
	status, stdout, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--execute")
	if status != 0 {
		t.Fatalf("execute: %d %q", status, stderr)
	}
	var doc map[string]any
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatal(err)
	}
	wt, _ := doc["review_worktree"].(string)
	if wt == "" {
		t.Fatal("no review worktree in result")
	}
	// Release the cwd before asking Git to remove the worktree on Windows.
	t.Run("empty target", func(t *testing.T) {
		t.Chdir(wt)
		status, _, stderr = runReviewCmd(t, "dispatch", "--repo", repo, "--cleanup-worktree", "", "--cleanup-all")
		if status != 1 {
			t.Fatalf("empty cleanup target = %d, want 1", status)
		}
		if !strings.HasPrefix(stderr, "ERROR:") {
			t.Fatalf("stderr = %q, want ERROR: prefix", stderr)
		}
	})
	if _, err := os.Stat(wt); err != nil {
		t.Fatalf("registered worktree removed: %v", err)
	}
	reviewTestGit(t, repo, "worktree", "remove", "--force", wt)
}

func TestReviewDispatchEmptyOptionalValuesRefused(t *testing.T) {
	repo, sha := reviewTestRepo(t)
	for _, extra := range [][]string{
		{"--branch", ""},
		{"--handoff", ""},
		{"--target-surface", "s1", "--surface-cwd", ""},
		{"--worktree-root", ""},
	} {
		args := append([]string{"dispatch", "--repo", repo, "--head-sha", sha}, extra...)
		status, _, stderr := runReviewCmd(t, args...)
		if status != 1 || !strings.HasPrefix(stderr, "ERROR:") {
			t.Errorf("dispatch %q = %d %q, want 1 + ERROR:", extra, status, stderr)
		}
	}
}

func TestReviewDispatchHandoffPathNormalized(t *testing.T) {
	repo, sha := reviewTestRepo(t)
	status, stdout, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--handoff", "./HANDOFF.md")
	if status != 0 {
		t.Fatalf("status = %d, stderr = %q", status, stderr)
	}
	var doc map[string]any
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatal(err)
	}
	msg, _ := doc["handoff_message"].(string)
	if !strings.Contains(msg, "Current handoff context: HANDOFF.md") || strings.Contains(msg, "./HANDOFF.md") {
		t.Fatalf("handoff_message = %q, want normalized HANDOFF.md", msg)
	}

	status, stdout, stderr = runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", sha, "--handoff", "folder/../note.md")
	if status != 0 {
		t.Fatalf("status = %d, stderr = %q", status, stderr)
	}
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatal(err)
	}
	msg, _ = doc["handoff_message"].(string)
	if !strings.Contains(msg, "Current handoff context: folder/../note.md") {
		t.Fatalf("handoff_message = %q, want preserved folder/../note.md", msg)
	}
}
