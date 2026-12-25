package main

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func decide(t *testing.T, status int, args ...string) (string, string) {
	t.Helper()
	var out, stderr bytes.Buffer
	if code := runDecide(args, &out, &stderr); code != status {
		t.Fatalf("decide %v returned %d, want %d: %s%s", args, code, status, out.String(), stderr.String())
	}
	return out.String(), stderr.String()
}

func TestDecideAddListCheck(t *testing.T) {
	repo, _ := reviewTestRepo(t)
	plans := filepath.Join(t.TempDir(), "plans")
	where := []string{"--repo-root", repo, "--plan-root", plans}
	out, _ := decide(t, 0, append([]string{"list"}, where...)...)
	if !strings.Contains(out, "No decisions recorded") {
		t.Fatalf("empty list = %q", out)
	}
	out, _ = decide(t, 0, append([]string{"add", "--title", "Store as JSON lines", "--decision", "one array per line",
		"--date", "2026-12-12"}, where...)...)
	if !strings.HasPrefix(out, "D-1 appended to ") {
		t.Fatalf("add = %q", out)
	}
	log := strings.TrimSpace(strings.TrimPrefix(out, "D-1 appended to "))
	decide(t, 0, append([]string{"add", "--title", "Use SQLite", "--decision", "SQLite", "--supersedes", "D-1",
		"--date", "2026-12-13"}, where...)...)
	_, stderr := decide(t, 1, append([]string{"add", "--title", "Again", "--decision", "x", "--supersedes", "D-1"}, where...)...)
	if !strings.Contains(stderr, "D-1 is not a current decision") {
		t.Fatalf("stderr = %q", stderr)
	}
	decide(t, 2, append([]string{"add", "--supersedes", "one"}, where...)...)

	out, _ = decide(t, 0, append([]string{"list"}, where...)...)
	if strings.Contains(out, "D-1 (") || !strings.Contains(out, "## D-2 (2026-12-13): Use SQLite") {
		t.Fatalf("current list = %q", out)
	}
	out, _ = decide(t, 0, append([]string{"list", "--all"}, where...)...)
	if !strings.Contains(out, "D-1 (") || !strings.Contains(out, "D-2 (") {
		t.Fatalf("full list = %q", out)
	}
	out, _ = decide(t, 0, "check", log)
	if !strings.Contains(out, "PASS") {
		t.Fatalf("check = %q", out)
	}
	if err := os.WriteFile(log, []byte("# Decisions\n\n## D-3 (2026-12-12): Gap\n"), 0644); err != nil {
		t.Fatal(err)
	}
	_, stderr = decide(t, 1, "check", log)
	if !strings.Contains(stderr, "expected D-1") {
		t.Fatalf("check stderr = %q", stderr)
	}
	decide(t, 2, "remove")
	decide(t, 2, "check", log, "extra")
	out, _ = decide(t, 0, "add", "--help")
	if !strings.Contains(out, "--supersedes") {
		t.Fatalf("help = %q", out)
	}
}

func TestDecideExplicitTasksAndFilters(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	statusPlan(t, plans, root, "issue-1", "main", "#1")
	run := func(status int, args ...string) (string, string) {
		t.Helper()
		return decide(t, status, append(args, "--repo-root", repo)...)
	}
	out, stderr := run(0, "add", "--title", "Explicit", "--decision", "choice",
		"--task", "#12", "--task", "https://github.com/Example/Repo/issues/012",
		"--task", "Example/Repo#12", "--task", "12", "--task", "pre-plan", "--task", "ABC-3")
	if stderr != "" {
		t.Fatal(stderr)
	}
	log := strings.TrimSpace(strings.TrimPrefix(out, "D-1 appended to "))
	before, err := os.ReadFile(log)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(before), "\nTask: example/repo#12, pre-plan, ABC-3\nDecision: choice\n") {
		t.Fatalf("log = %s", before)
	}
	for _, selector := range []string{"#12", "https://github.com/example/repo/issues/12", "example/repo#12", "12", "pre-plan", "ABC-3"} {
		out, stderr = run(0, "list", "--task", selector)
		if !strings.Contains(out, "Explicit") || !strings.Contains(stderr, "Current decisions without a recorded task: 0\n") {
			t.Fatalf("%s: stdout = %q, stderr = %q", selector, out, stderr)
		}
	}
	for _, args := range [][]string{
		{"add", "--task", ""},
		{"add", "--task", "../invalid"},
		{"add", "--task", "#0"},
		{"add", "--task", "good\nTask: other"},
		{"add", "--task", "none", "--task", "pre-plan"},
		{"list", "--task", ""},
		{"list", "--task", "issue-12"},
	} {
		out, _ = run(2, args...)
		if out != "" {
			t.Fatalf("%v: stdout = %q", args, out)
		}
	}
	out, stderr = run(0, "add", "--title", "Unassociated", "--decision", "choice",
		"--supersedes", "D-1", "--task", "none")
	if stderr != "" || !strings.HasPrefix(out, "D-2 appended") {
		t.Fatalf("stdout = %q, stderr = %q", out, stderr)
	}
	out, _ = run(0, "list", "--task", "none")
	if !strings.Contains(out, "Supersedes: D-1\nTask: none\n") || strings.Contains(out, "Explicit") {
		t.Fatalf("none = %q", out)
	}
	out, _ = run(0, "list", "--task", "#12")
	if out != "" {
		t.Fatalf("current = %q", out)
	}
	out, _ = run(0, "list", "--task", "#12", "--all")
	if !strings.Contains(out, "Explicit") || strings.Contains(out, "Unassociated") {
		t.Fatalf("all = %q", out)
	}
	decide(t, 0, "check", log)
	after, err := os.ReadFile(log)
	if err != nil || !bytes.HasPrefix(after, before) {
		t.Fatalf("earlier bytes changed: %s (%v)", after, err)
	}
}

func TestDecideForeignForgeTask(t *testing.T) {
	t.Run("SSH port", func(t *testing.T) {
		repo, _, _, _ := statusTestRepo(t)
		reviewTestGit(t, repo, "remote", "set-url", "origin", "ssh://git@git.example.com:2222/o/r.git")
		decide(t, 0, "add", "--repo-root", repo, "--title", "Self-hosted", "--decision", "choice",
			"--task", "https://git.example.com/o/r/issues/12")
		out, _ := decide(t, 0, "list", "--repo-root", repo, "--task", "#12")
		if !strings.Contains(out, "\nTask: o/r#12\n") {
			t.Fatalf("bare issue did not match the same host: %q", out)
		}
	})
	repo, _, _, _ := statusTestRepo(t)
	for _, fixture := range []struct {
		url, stored string
	}{
		{"https://gitlab.com/example/repo/issues/77", "gitlab.com/example/repo#77"},
		{"https://github.com:08443/example/repo/issues/78", "example/repo#78"},
		{"https://github.com:443/example/repo/issues/77", "example/repo#77"},
	} {
		decide(t, 0, "add", "--repo-root", repo, "--title", fixture.stored, "--decision", "choice", "--task", fixture.url)
		out, _ := decide(t, 0, "list", "--repo-root", repo, "--task", fixture.url)
		if strings.Count(out, "\nTask:") != 1 || !strings.Contains(out, "\nTask: "+fixture.stored+"\n") {
			t.Fatalf("%s: %q", fixture.url, out)
		}
	}
	out, _ := decide(t, 0, "list", "--repo-root", repo, "--task", "#77")
	if strings.Count(out, "\nTask:") != 1 || !strings.Contains(out, "\nTask: example/repo#77\n") {
		t.Fatalf("bare issue matched a foreign forge: %q", out)
	}
}

func TestDecideInfersTasksForWorktrees(t *testing.T) {
	repo, _, root, _ := statusTestRepo(t)
	plans := t.TempDir()
	plan := statusPlan(t, plans, root, "issue-1", "main", "#1")
	note := filepath.Join(filepath.Dir(plan), "FASTLANE", "note-slug.md")
	worker := filepath.Join(t.TempDir(), "worker")
	reviewTestGit(t, repo, "worktree", "add", "-qb", "worker", worker)
	workflowFile(t, note, fmt.Sprintf("Repo-ID: %s\nRepo: %s\nSource: A free-text request\nBranch: worker\n", root, statusOrigin))
	add := func(checkout, task string) {
		t.Helper()
		added, stderr := decide(t, 0, "add", "--repo-root", checkout, "--plan-root", plans,
			"--title", task, "--decision", "choice")
		out, _ := decide(t, 0, "list", "--repo-root", checkout, "--plan-root", plans, "--task", task)
		id, _, _ := strings.Cut(added, " appended to ")
		if stderr != "" || !strings.Contains(out, "## "+id+" (") || !strings.Contains(out, "Task: "+task+"\n") {
			t.Fatalf("task %q: stdout = %q, stderr = %q", task, out, stderr)
		}
	}
	add(repo, "example/repo#1")
	add(worker, "note-slug")

	planSlug := statusPlan(t, plans, root, "plan-slug", "slug-branch", "")
	slug := filepath.Join(t.TempDir(), "slug")
	reviewTestGit(t, repo, "worktree", "add", "-qb", "slug-branch", slug)
	add(slug, "plan-slug")
	statusPlan(t, plans, root, "plan-slug", "slug-branch", "plan-slug")
	add(slug, "plan-slug")
	workflowFile(t, note, fmt.Sprintf("Repo-ID: %s\nRepo: %s\nIssue: note-slug\nBranch: worker\n", root, statusOrigin))
	add(worker, "note-slug")
	statusPlan(t, plans, root, "plan-slug", "slug-branch", "")
	if err := os.Rename(planSlug, filepath.Join(filepath.Dir(planSlug), "123")); err != nil {
		t.Fatal(err)
	}
	add(slug, "123")

	workflowFile(t, filepath.Join(filepath.Dir(note), "issue-1.md"),
		fmt.Sprintf("Repo-ID: %s\nRepo: %s\nSource: #1\nBranch: main\n", root, statusOrigin))
	add(repo, "example/repo#1")
}

func TestDecideInfersWithSkippedEntries(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "#1")
	namespace := filepath.Dir(plan)
	workflowFile(t, filepath.Join(namespace, "bad", "BRANCH"), "\xff")
	workflowFile(t, filepath.Join(namespace, "FASTLANE", "bad.md", "unexpected"), "")
	out, stderr := decide(t, 0, "add", "--repo-root", repo, "--title", "Match", "--decision", "choice")
	if !strings.HasPrefix(out, "D-1 appended to ") || stderr != "" {
		t.Fatalf("stdout = %q, stderr = %q", out, stderr)
	}
	out, _ = decide(t, 0, "list", "--repo-root", repo, "--task", "#1")
	if !strings.Contains(out, "\nTask: example/repo#1\n") {
		t.Fatalf("missing inferred task: %q", out)
	}
}

func TestDecideInconclusiveInference(t *testing.T) {
	for _, name := range []string{"no match", "ambiguous", "conflicting lanes", "detached", "unreadable BRANCH", "unreadable README", "unreadable note", "malformed issue"} {
		t.Run(name, func(t *testing.T) {
			repo, head, root, plans := statusTestRepo(t)
			var reason, skippedPath string
			switch name {
			case "no match":
				reason = "matches branch"
			case "ambiguous":
				statusPlan(t, plans, root, "issue-1", "main", "#1")
				statusPlan(t, plans, root, "issue-2", "main", "#2")
				reason = "Ambiguous"
			case "conflicting lanes":
				plan := statusPlan(t, plans, root, "issue-1", "main", "#1")
				workflowFile(t, filepath.Join(filepath.Dir(plan), "FASTLANE", "issue-2.md"),
					fmt.Sprintf("Repo-ID: %s\nRepo: %s\nIssue: #2\nBranch: main\n", root, statusOrigin))
				reason = "different tasks"
			case "detached":
				statusPlan(t, plans, root, "issue-1", "main", "#1")
				worker := filepath.Join(t.TempDir(), "detached")
				reviewTestGit(t, repo, "worktree", "add", "--detach", worker, head)
				repo = worker
				reason = "detached"
			case "unreadable BRANCH":
				plan := statusPlan(t, plans, root, "issue-1", "other", "#1")
				skippedPath = filepath.Join(filepath.Dir(plan), "bad", "BRANCH")
				workflowFile(t, skippedPath, "\xff")
				reason = `no plan or fast-lane note matches branch "main" (skipped`
			case "unreadable README":
				plan := filepath.Join(plans, "repo-"+root[:12], "broken")
				workflowFile(t, filepath.Join(plan, "BRANCH"), "main\n")
				workflowFile(t, filepath.Join(plan, "README.md", "unexpected"), "")
				reason = "README.md"
			case "unreadable note":
				plan := statusPlan(t, plans, root, "issue-1", "other", "#1")
				skippedPath = filepath.Join(filepath.Dir(plan), "FASTLANE", "bad.md")
				workflowFile(t, filepath.Join(skippedPath, "unexpected"), "")
				reason = `no plan or fast-lane note matches branch "main" (skipped`
			case "malformed issue":
				statusPlan(t, plans, root, "slug", "main", "invalid issue")
				reason = "invalid issue"
			}
			out, stderr := decide(t, 0, "add", "--repo-root", repo, "--title", name, "--decision", "choice")
			if !strings.HasPrefix(out, "D-1 appended to ") || !strings.Contains(stderr, "no task recorded") ||
				!strings.Contains(stderr, reason) || strings.Count(stderr, "\n") != 1 {
				t.Fatalf("stdout = %q, stderr = %q", out, stderr)
			}
			if skippedPath != "" && !strings.Contains(stderr, skippedPath) {
				t.Fatalf("stderr = %q, want skipped path %q", stderr, skippedPath)
			}
			out, stderr = decide(t, 0, "list", "--repo-root", repo)
			if strings.Contains(out, "\nTask:") || stderr != "" {
				t.Fatalf("stdout = %q, stderr = %q", out, stderr)
			}
		})
	}
}

func TestDecideLegacyLogAndSupersedeWithoutTask(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	reviewTestGit(t, repo, "remote", "remove", "origin")
	log := filepath.Join(plans, "repo-"+root[:12], "DECISIONS.md")
	old := "# Decisions\r\n\r\n## D-1 (2026-12-12): Legacy\r\n\r\nDecision: old\r\nTask: none"
	workflowFile(t, log, old)
	decide(t, 0, "check", log)
	out, stderr := decide(t, 0, "add", "--repo-root", repo, "--title", "Bare issue", "--decision", "choice",
		"--task", "#0012", "--supersedes", "D-1")
	if !strings.HasPrefix(out, "D-2 appended") || stderr != "" {
		t.Fatalf("stdout = %q, stderr = %q", out, stderr)
	}
	out, stderr = decide(t, 0, "add", "--repo-root", repo, "--title", "Without task", "--decision", "choice",
		"--supersedes", "D-2")
	if !strings.HasPrefix(out, "D-3 appended") || !strings.Contains(stderr, "no task recorded") {
		t.Fatalf("stdout = %q, stderr = %q", out, stderr)
	}
	for _, selector := range []string{"12", "none"} {
		out, stderr := decide(t, 0, "list", "--repo-root", repo, "--task", selector)
		if out != "" || !strings.Contains(stderr, "Current decisions without a recorded task: 1\n") {
			t.Fatalf("%s: stdout = %q, stderr = %q", selector, out, stderr)
		}
	}
	out, stderr = decide(t, 0, "list", "--repo-root", repo, "--all", "--task", "#12")
	if !strings.Contains(out, "Task: #12\n") || strings.Contains(out, "Without task") ||
		strings.Contains(out, "Legacy") || !strings.Contains(stderr, "Current decisions without a recorded task: 1\n") {
		t.Fatalf("stdout = %q, stderr = %q", out, stderr)
	}
	out, _ = decide(t, 0, "list", "--repo-root", repo, "--all", "--task", "none")
	if out != "" {
		t.Fatalf("legacy body was treated as task metadata: %q", out)
	}
	decide(t, 0, "check", log)
	after, err := os.ReadFile(log)
	if err != nil || !bytes.HasPrefix(after, []byte(old)) {
		t.Fatalf("legacy log changed: %s (%v)", after, err)
	}
	out, stderr = decide(t, 1, "add", "--repo-root", repo, "--title", "Duplicate supersede", "--decision", "choice",
		"--supersedes", "D-2")
	if out != "" || strings.Contains(stderr, "no task recorded") || !strings.Contains(stderr, "not a current decision") {
		t.Fatalf("stdout = %q, stderr = %q", out, stderr)
	}
}
