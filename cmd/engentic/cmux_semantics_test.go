package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func TestReviewDispatchVerification(t *testing.T) {
	repo, head := reviewTestRepo(t)
	base := reviewTestGit(t, repo, "rev-parse", "HEAD^")
	type plan struct {
		Branch, Issue, PR string
		Message           string `json:"handoff_message"`
		Command           []string
		Surface           struct {
			Head string `json:"head_sha"`
		} `json:"verified_surface"`
	}
	dispatch := func(want int, args ...string) plan {
		t.Helper()
		status, out, stderr := runReviewCmd(t, append([]string{"dispatch", "--repo", repo}, args...)...)
		if status != want || (want == 1 && !strings.HasPrefix(stderr, "ERROR:")) {
			t.Fatalf("dispatch %q = %d, want %d: %s", args, status, want, stderr)
		}
		var p plan
		if want == 0 {
			if err := json.Unmarshal([]byte(out), &p); err != nil {
				t.Fatal(err)
			}
		}
		return p
	}

	if reviewTestGit(t, repo, "rev-parse", "--git-dir") != reviewTestGit(t, repo, "rev-parse", "--git-common-dir") ||
		reviewTestGit(t, repo, "rev-parse", "--show-superproject-working-tree") != "" {
		t.Fatal("expected standalone checkout")
	}
	if err := os.Remove(filepath.Join(repo, ".gitignore")); err != nil {
		t.Fatal(err)
	}
	status, _, stderr := runReviewCmd(t, "dispatch", "--repo", repo, "--head-sha", head)
	reviewTestGit(t, repo, "restore", ".gitignore")
	if status != 1 || !strings.Contains(stderr, "not git-ignored") {
		t.Fatalf("unignored root = %d %s", status, stderr)
	}
	if p := dispatch(0, "--head-sha", head); !strings.Contains(p.Message, "/engentic-review") || !strings.Contains(p.Message, head) {
		t.Fatal(p.Message)
	}

	dispatch(2)
	dispatch(1, "--head-sha", strings.Repeat("deadbeef", 5))
	surface := func(want int, args ...string) plan {
		t.Helper()
		return dispatch(want, append([]string{"--head-sha", base, "--reviewer-cmd", "codex", "--target-surface", "surface:2"}, args...)...)
	}
	surface(1)
	surface(1, "--surface-cwd", repo)
	// Same commit, different Git common directory.
	other := t.TempDir()
	reviewTestGit(t, repo, "clone", "-q", "--local", repo, other)
	reviewTestGit(t, other, "checkout", "-q", "--detach", base)
	surface(1, "--surface-cwd", other)
	clean := filepath.Join(t.TempDir(), "clean-surface")
	reviewTestGit(t, repo, "worktree", "add", "--detach", clean, base)
	p := surface(0, "--surface-cwd", clean, "--handoff", "HANDOFF.md")
	if len(p.Command) < 4 || !slices.Equal(p.Command[:4], []string{"cmux", "agent", "message", "surface:2"}) || p.Surface.Head != base {
		t.Fatalf("surface plan = %+v", p)
	}
	if err := os.WriteFile(filepath.Join(clean, "extra.txt"), []byte("dirty"), 0600); err != nil {
		t.Fatal(err)
	}
	surface(1, "--surface-cwd", clean)

	const branch = "fix/review-compat"
	reviewTestGit(t, repo, "remote", "add", "origin", "git@github.com:curedbylethe/demo.git")
	reviewTestGit(t, repo, "checkout", "-qb", "feat/other", base)
	reviewTestGit(t, repo, "commit", "--allow-empty", "-qm", "other commit")
	reviewTestGit(t, repo, "checkout", "-qb", branch, head)
	auto := dispatch(0, "--head-sha", base, "--reviewer-cmd", "claude")
	if auto.Branch != branch || !strings.Contains(auto.Message, "branch "+branch) || !strings.Contains(strings.ToLower(auto.Message), "detached") {
		t.Fatalf("inferred branch = %+v", auto)
	}
	explicit := dispatch(0, "--head-sha", head, "--reviewer-cmd", "claude", "--issue", "#14", "--pr", "#14", "--branch", branch)
	if explicit.Issue != "#14" || explicit.PR != "#14" || explicit.Branch != branch {
		t.Fatalf("explicit context = %+v", explicit)
	}
	for _, want := range []string{"issue #14", "PR #14", "branch " + branch, head} {
		if !strings.Contains(explicit.Message, want) {
			t.Errorf("missing %q in %q", want, explicit.Message)
		}
	}
	for _, invalid := range []string{"feat/other", "no-such-branch"} {
		dispatch(1, "--head-sha", head, "--reviewer-cmd", "claude", "--branch", invalid)
	}
}
