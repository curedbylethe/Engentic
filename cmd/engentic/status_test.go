package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/workflow"
)

const statusOrigin = "git@github.com:example/repo.git"

func statusTestRepo(t *testing.T) (repo, head, root, plans string) {
	t.Helper()
	repo, head = reviewTestRepo(t)
	reviewTestGit(t, repo, "branch", "-M", "main")
	reviewTestGit(t, repo, "remote", "add", "origin", statusOrigin)
	root = reviewTestGit(t, repo, "rev-list", "--max-parents=0", head)
	plans = t.TempDir()
	t.Setenv("ENGENTIC_PLAN_DIR", plans)
	return
}

func statusCLI(t *testing.T, code int, repo string, args ...string) (string, string) {
	t.Helper()
	var out, errOut bytes.Buffer
	got := run(append([]string{"status", "--repo-root", repo}, args...), &out, &errOut)
	if got != code {
		t.Fatalf("status %v exited %d, want %d\n%s\n%s", args, got, code, out.String(), errOut.String())
	}
	return out.String(), errOut.String()
}

func statusJSON(t *testing.T, code int, repo string, args ...string) workflow.StatusReport {
	t.Helper()
	out, _ := statusCLI(t, code, repo, args...)
	var report workflow.StatusReport
	if err := json.Unmarshal([]byte(out), &report); err != nil {
		t.Fatalf("%v: %s", err, out)
	}
	return report
}

func statusReviewJSON(t *testing.T, repo string, want map[string]string) {
	t.Helper()
	out, warnings := statusCLI(t, 0, repo, "--json")
	var report struct {
		Review map[string]json.RawMessage `json:"review"`
	}
	if err := json.Unmarshal([]byte(out), &report); err != nil || warnings != "" {
		t.Fatalf("out=%s stderr=%s decode=%v", out, warnings, err)
	}
	for field, value := range want {
		if got := string(report.Review[field]); got != value {
			t.Errorf("review.%s = %q, want %q", field, got, value)
		}
	}
}

func statusPlan(t *testing.T, plans, root, name, branch, issue string) string {
	t.Helper()
	dir := filepath.Join(plans, "repo-"+root[:12], name)
	workflowFile(t, filepath.Join(dir, "README.md"), fmt.Sprintf("Repo-ID: %s\nRepo: %s\nIssue: %s\nPR: #42\n\nGaps: none\nOpen questions: none\n\n- Stage 01\n", root, statusOrigin, issue))
	workflowFile(t, filepath.Join(dir, "STAGE-01-inspect.md"), `# Stage 01 — Inspect

requires: none; required by: none.

## Scope
Inspect status.
## Acceptance criteria covered
The reported branch describes the checkout.
## Dependencies
None.
## Gaps resolved here
None.
## Context
Use the checkout.
## Verification
Inspect status.
## What the agent must not do
Write files.
## Definition of done
The report names the checkout.
## Open questions carried
None.
`)
	if branch != "" {
		workflowFile(t, filepath.Join(dir, "BRANCH"), branch+"\n")
	}
	return dir
}

func TestStatusResolvesWorktreesAndLanes(t *testing.T) {
	repo, head, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	worker := filepath.Join(t.TempDir(), "worker")
	reviewTestGit(t, repo, "worktree", "add", "-qb", "worker", worker)
	if got := statusJSON(t, 0, worker); got.Task != nil || got.Review != nil || got.Checkout.Head != head {
		t.Fatal(got)
	}
	if got := statusJSON(t, 0, worker, "--issue", "#1"); got.Task == nil || *got.Task.BranchMatches || *got.Task.PR != "#42" ||
		filepath.Base(got.Task.Path) != "issue-1" || got.Task.PlanErrors == nil || len(got.Task.PlanErrors) != 0 {
		t.Fatalf("worker could not inspect the main task: %+v", got.Task)
	}
	note := filepath.Join(filepath.Dir(plan), "FASTLANE", "issue-2.md")
	workflowFile(t, note, fmt.Sprintf("Repo-ID: %s\nRepo: %s\nIssue: example/repo#2\nBranch: worker\n", root, statusOrigin))
	workflowFile(t, filepath.Join(filepath.Dir(note), "issue-2.REVIEW-"+head[:7]+".md"), fmt.Sprintf("---\nrepo: example/repo\nbranch: worker\nhead: %s\nblocking: 0\ncriteria_not_met: 2\n---\n", head))
	workflowFile(t, filepath.Join(filepath.Dir(note), "issue-3.REVIEW-"+head[:7]+".md"), fmt.Sprintf("---\nrepo: example/repo\nbranch: worker\nhead: %s\n---\n", head))
	statusReviewJSON(t, worker, map[string]string{
		"blocking": "0", "criteria_not_met": "2", "recorded_fixes": "0",
		"recorded_not_fixed": "0", "changed_files": "[]", "commits_since": "0",
	})
	workflowFile(t, filepath.Join(filepath.Dir(note), "issue-9.md", "unexpected"), "")
	if got := statusJSON(t, 0, worker); got.Task == nil || got.Task.Lane != "fastlane" || !*got.Task.BranchMatches ||
		got.Task.PlanErrors != nil || got.Review.Reports != 1 || got.Review.Head == nil || *got.Review.Head != head ||
		len(got.Unreadable) != 1 || !strings.Contains(got.Unreadable[0], "issue-9.md") {
		t.Fatal(got)
	}
	if got := statusJSON(t, 0, repo); got.Task == nil || got.Task.Lane != "plan" || got.Review.Reports != 0 ||
		got.Review.Latest != nil || got.Review.RemediationRecorded != nil {
		t.Fatal(got)
	}
	statusReviewJSON(t, repo, map[string]string{
		"blocking": "null", "criteria_not_met": "null", "recorded_fixes": "null",
		"recorded_not_fixed": "null", "changed_files": "null",
	})
	if out, err := statusCLI(t, 0, repo, "--text"); !strings.Contains(strings.Join(strings.Fields(out), " "), "Review none recorded") || err != "" {
		t.Fatalf("out=%s stderr=%s", out, err)
	}
	nested := filepath.Join(repo, "nested")
	if err := os.Mkdir(nested, 0755); err != nil {
		t.Fatal(err)
	}
	stage := filepath.Join(plan, "STAGE-01-inspect.md")
	stageText, err := os.ReadFile(stage)
	if err != nil {
		t.Fatal(err)
	}
	workflowFile(t, stage, strings.Replace(string(stageText), "Use the checkout.", "See `./nested/file.txt`.", 1))
	if got := statusJSON(t, 0, nested); got.Task == nil || len(got.Task.PlanErrors) != 0 {
		t.Fatal(got)
	}
	reviewTestGit(t, worker, "checkout", "--detach", head)
	if got := statusJSON(t, 0, worker); got.Checkout.Branch != nil || got.Task != nil {
		t.Fatal(got)
	}
	if got := statusJSON(t, 0, worker, "--branch", "worker"); got.Task == nil || *got.Task.BranchMatches || got.Review.Head == nil {
		t.Fatal(got)
	}
	statusPlan(t, plans, root, "without-issue", "", "none")
	if got := statusJSON(t, 0, worker, "--slug", "without-issue"); got.Task == nil || got.Task.Issue != nil || got.Task.Branch != nil || got.Task.BranchMatches != nil {
		t.Fatal(got)
	}
}

func TestStatusSelectsOnlyApplicableReviews(t *testing.T) {
	t.Setenv("GIT_DEFAULT_HASH", "sha1")
	t.Setenv("GIT_AUTHOR_DATE", "2026-01-01T00:00:00Z")
	t.Setenv("GIT_COMMITTER_DATE", "2026-01-01T00:00:00Z")
	repo, initial, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	writeReview := func(sha, text string) {
		workflowFile(t, filepath.Join(plan, "REVIEW-"+sha[:7]+".md"), text)
	}
	writeReview(root, "Legacy report with no commit metadata.\n")
	writeReview(initial, fmt.Sprintf("---\r\nhead: \"%s\"\r\ndate: \"2029-01-01\"\r\nblocking: 4\r\n---\r\n\r\n## Addressed\r\n", initial))
	if got := statusJSON(t, 0, repo); got.Review.Reports != 2 || got.Review.CommitsSince == nil ||
		*got.Review.CommitsSince != 0 || !*got.Review.RemediationRecorded {
		t.Fatalf("HEAD review: %+v", got.Review)
	}
	reviewTestGit(t, repo, "checkout", "-qb", "rewritten", initial)
	reviewTestGit(t, repo, "commit", "--allow-empty", "-qm", "rewrite")
	rewritten := reviewTestGit(t, repo, "rev-parse", "HEAD")
	writeReview(rewritten, fmt.Sprintf("---\nhead: %s\ndate: 2030-01-01\n---\n", rewritten))
	reviewTestGit(t, repo, "checkout", "main")
	reviewTestGit(t, repo, "commit", "--allow-empty", "-qm", "advance")
	head := reviewTestGit(t, repo, "rev-parse", "HEAD")
	workflowFile(t, filepath.Join(repo, "untracked"), "")
	if got := statusJSON(t, 0, repo); !got.Checkout.Dirty || got.Checkout.Head != head ||
		got.Review.Reports != 3 || got.Review.Head == nil || *got.Review.Head != initial || *got.Review.CommitsSince != 1 {
		t.Fatalf("ancestor review: %+v %+v", got.Checkout, got.Review)
	}
	statusReviewJSON(t, repo, map[string]string{"blocking": "4", "changed_files": "[]"})
	if initial[:7] >= head[:7] {
		t.Fatal("the older review filename must sort first in this fixture")
	}
	writeReview(head, fmt.Sprintf("---\nhead: %s\n---\n", head))
	if got := statusJSON(t, 0, repo); got.Review.Reports != 4 || got.Review.Head == nil ||
		*got.Review.Head != head || *got.Review.CommitsSince != 0 {
		t.Fatalf("nearest of two applicable reviews: %+v", got.Review)
	}
	statusReviewJSON(t, repo, map[string]string{
		"blocking": "null", "criteria_not_met": "null", "commits_since": "0", "changed_files": "[]",
	})
	if out, err := statusCLI(t, 0, repo, "--text"); !strings.Contains(out, "0 commits since review") ||
		!strings.Contains(out, "0 changed files") || err != "" {
		t.Fatalf("out=%s stderr=%s", out, err)
	}
	if err := os.Remove(filepath.Join(plan, "REVIEW-"+head[:7]+".md")); err != nil {
		t.Fatal(err)
	}
	writeReview(initial, fmt.Sprintf("---\nhead: %s\n---\n", head)) // Filename and metadata conflict.
	if got := statusJSON(t, 0, repo); got.Review.Reports != 3 || got.Review.Latest != nil || got.Review.Head != nil ||
		got.Review.CommitsSince != nil || got.Review.RemediationRecorded != nil {
		t.Fatalf("no applicable review: %+v", got.Review)
	}
	statusReviewJSON(t, repo, map[string]string{
		"blocking": "null", "criteria_not_met": "null", "recorded_fixes": "null",
		"recorded_not_fixed": "null", "changed_files": "null",
	})
	if out, err := statusCLI(t, 0, repo, "--text"); !strings.Contains(out, "3 reports, none apply to HEAD") || err != "" {
		t.Fatalf("out=%s stderr=%s", out, err)
	}
	writeReview(head, fmt.Sprintf("---\nhead: %s\n---\n\nNo remediation.\n", head))
	if got := statusJSON(t, 0, repo); got.Review.Head == nil || *got.Review.Head != head || *got.Review.RemediationRecorded {
		t.Fatalf("review without remediation: %+v", got.Review)
	}
}

func TestStatusBranchFile(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	worker := filepath.Join(t.TempDir(), "worker")
	reviewTestGit(t, repo, "worktree", "add", "-qb", "fix/login", worker)
	plan := statusPlan(t, plans, root, "issue-7", "", "example/repo#7")
	path := filepath.Join(plan, "BRANCH")
	for _, tc := range []struct{ name, content, problem string }{
		{"missing", "", ""},
		{"LF", "fix/login\n", ""},
		{"CRLF", "\r\n \tfix/login \r\n\r\n", ""},
		{"no final line break", " fix/login \t", ""},
		{"labelled", "Branch: fix/login\n", "invalid Git branch name"},
		{"two lines", "fix/login\nBase: abc123\n", "multiple non-empty lines"},
		{"two names", "fix/login\r\nfix/other\r\n", "multiple non-empty lines"},
		{"empty", "", "empty"},
		{"blank", " \t\r\n\n", "empty"},
		{"invalid UTF-8", "\xff", "invalid UTF-8"},
		{"control character", "fix/login\x1b[31m", "invalid Git branch name"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			missing := tc.name == "missing"
			if !missing {
				workflowFile(t, path, tc.content)
			}
			byBranch := statusJSON(t, 0, worker)
			byIssue := statusJSON(t, 0, worker, "--issue", "7")
			out, stderr := statusCLI(t, 0, worker, "--issue", "7", "--text")
			valid := !missing && tc.problem == ""
			if (byBranch.Task != nil) != valid || byIssue.Task == nil {
				t.Fatalf("branch lookup: %+v; issue lookup: %+v", byBranch, byIssue)
			}
			task := byIssue.Task
			if valid {
				if task.Branch == nil || *task.Branch != "fix/login" || task.BranchMatches == nil || !*task.BranchMatches ||
					!strings.Contains(out, "fix/login (matches checkout)") {
					t.Fatalf("task %+v; text %q", task, out)
				}
			} else if task.Branch != nil || task.BranchMatches != nil || strings.Contains(out, "differs from checkout") ||
				strings.Contains(out, "Base: abc123") || strings.Contains(out, "Branch: fix/login") ||
				!strings.Contains(out, "none recorded") {
				t.Fatalf("task %+v; text %q", task, out)
			}
			if tc.problem == "" {
				if len(byBranch.Unreadable)+len(byIssue.Unreadable)+len(task.PlanErrors) != 0 || stderr != "" {
					t.Fatalf("unexpected diagnostics: %+v, %+v, %q", byBranch, byIssue, stderr)
				}
			} else {
				for _, diagnostic := range []string{strings.Join(byBranch.Unreadable, "\n"),
					strings.Join(byIssue.Unreadable, "\n"), strings.Join(task.PlanErrors, "\n"), stderr} {
					if !strings.Contains(diagnostic, path) || !strings.Contains(diagnostic, tc.problem) ||
						!strings.Contains(diagnostic, "Write only the branch name on one line.") ||
						strings.Contains(diagnostic, "unreadable") || strings.Contains(diagnostic, "\x1b") {
						t.Errorf("unexpected diagnostic: %q", diagnostic)
					}
				}
			}
			if !missing {
				if got, err := os.ReadFile(path); err != nil || string(got) != tc.content {
					t.Fatalf("BRANCH changed to %q: %v", got, err)
				}
			}
		})
	}
}

func TestStatusFailuresAndLegacyLayout(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	legacy := filepath.Join(plans, "PR-repo-2")
	workflowFile(t, filepath.Join(legacy, "README.md"), "Repo: "+statusOrigin+"\nIssue: example/repo#2\n")
	workflowFile(t, filepath.Join(legacy, "BRANCH"), "legacy\n")
	if got := statusJSON(t, 0, repo, "--issue", "2"); got.Task == nil || filepath.Base(got.Task.Path) != "PR-repo-2" ||
		len(got.Task.PlanErrors) == 0 {
		t.Fatal(got)
	}
	broken := filepath.Join(filepath.Dir(plan), "issue-3", "BRANCH")
	workflowFile(t, broken, "\xff")
	out, warnings := statusCLI(t, 0, repo)
	if !strings.HasPrefix(out, `{"schema_version":1,"checkout":`) || !strings.Contains(warnings, "WARNING: skipped BRANCH file") ||
		!strings.Contains(warnings, broken) {
		t.Fatalf("out=%s stderr=%s", out, warnings)
	}
	if got := statusJSON(t, 0, repo); got.Task == nil || got.Task.Path != plan {
		t.Fatalf("unrelated BRANCH changed the selected task: %+v", got)
	}
	other := statusPlan(t, plans, root, "issue-4", "main", "example/repo#4")
	ambiguous, warnings := statusCLI(t, 1, repo, "--json")
	var got workflow.StatusReport
	if err := json.Unmarshal([]byte(ambiguous), &got); err != nil || len(got.Candidates) != 2 || got.Task != nil ||
		got.Candidates[0] != plan || got.Candidates[1] != other ||
		!strings.Contains(warnings, plan) || !strings.Contains(warnings, other) {
		t.Fatalf("out=%s stderr=%s error=%v", ambiguous, warnings, err)
	}
	if got := statusJSON(t, 0, repo, "--issue", "4"); got.Task == nil || got.Task.BranchMatches == nil || !*got.Task.BranchMatches {
		t.Fatalf("issue selector did not disambiguate: %+v", got)
	}
	if err := os.Remove(filepath.Join(other, "BRANCH")); err != nil {
		t.Fatal(err)
	}
	reviewTestGit(t, repo, "remote", "set-url", "origin", "git@github.com:example/renamed.git")
	if out, err := statusCLI(t, 1, repo); out != "" || !strings.Contains(err, "another repository") {
		t.Fatalf("out=%s stderr=%s", out, err)
	}
	statusCLI(t, 1, repo, "--issue", "#99")
}

func TestStatusUsageAndSafeText(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	for _, args := range [][]string{{"--text", "--json"}, {"--issue", "#1", "--slug", "task"}, {"--issue"},
		{"--branch="}, {"--repo-root="}, {"extra"}, {"--unknown"},
		{"--slug", "../unsafe"}, {"--issue", "not-an-issue"}} {
		statusCLI(t, 2, repo, args...)
	}
	statusCLI(t, 1, t.TempDir())
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	workflowFile(t, filepath.Join(plan, "README.md"), "Repo-ID: "+root+"\nRepo: "+statusOrigin+
		"\nIssue: example/repo#1\nPR: #42\n")
	workflowFile(t, filepath.Join(plan, "BRANCH"), "main\x1b[31m\u202e")
	out, _ := statusCLI(t, 0, repo, "--issue", "1", "--text")
	if strings.ContainsAny(out, "\x1b\u202e") || !strings.Contains(out, "invalid") || !strings.Contains(out, "#42") {
		t.Fatal(out)
	}
}

func TestStatusDoesNotRunCleanFilters(t *testing.T) {
	repo, _, _, _ := statusTestRepo(t)
	workflowFile(t, filepath.Join(repo, ".gitattributes"), "file.txt filter=probe=driver\n")
	reviewTestGit(t, repo, "add", ".gitattributes")
	reviewTestGit(t, repo, "commit", "-qm", "set attributes")
	reviewTestGit(t, repo, "config", "filter.probe=driver.clean", "touch ./filter-ran && cat")
	reviewTestGit(t, repo, "config", "filter.probe=driver.required", "true")
	workflowFile(t, filepath.Join(repo, "file.txt"), "changed contents\n")
	emptyConfig := filepath.Join(t.TempDir(), "empty.config")
	workflowFile(t, emptyConfig, "")
	t.Setenv("GIT_CONFIG", emptyConfig)
	if got := statusJSON(t, 0, repo); !got.Checkout.Dirty {
		t.Fatal(got)
	}
	if _, err := os.Stat(filepath.Join(repo, "filter-ran")); !os.IsNotExist(err) {
		t.Fatalf("status ran the filter: %v", err)
	}
}

func TestStatusRejectsForeignFastLaneNoteBySelector(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	dir := filepath.Join(plans, "repo-"+root[:12], "FASTLANE")
	for _, fixture := range []struct{ file, issue, option, selector string }{
		{"other-task.md", "none", "--slug", "other-task"},
		{"issue-1.md", "example/repo#1", "--issue", "#1"},
	} {
		workflowFile(t, filepath.Join(dir, fixture.file), fmt.Sprintf(
			"Repo-ID: %s\nRepo: git@github.com:example/foreign.git\nIssue: %s\nBranch: main\n", root, fixture.issue))
		out, diagnostics := statusCLI(t, 1, repo, fixture.option, fixture.selector)
		if out != "" || !strings.Contains(diagnostics, "another repository") {
			t.Fatalf("out=%s stderr=%s", out, diagnostics)
		}
	}
}

func TestStatusIdentityFailureHasNoRecoveryInstructions(t *testing.T) {
	repo, _, _, _ := statusTestRepo(t)
	shallow := filepath.Join(t.TempDir(), "shallow")
	reviewTestGit(t, repo, "clone", "-q", "--depth", "1", workflowFileURL(repo), shallow)
	out, diagnostics := statusCLI(t, 1, shallow)
	if out != "" || diagnostics != "ERROR: Shallow repository\n" {
		t.Fatalf("out=%s stderr=%s", out, diagnostics)
	}
}

func TestStatusWorktreePathEndingInSpace(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Windows does not support paths ending in spaces")
	}
	repo, head, _, _ := statusTestRepo(t)
	spaced := repo + " "
	if err := os.Rename(repo, spaced); err != nil {
		t.Fatal(err)
	}
	if got := statusJSON(t, 0, spaced); got.Checkout.Head != head {
		t.Fatal(got)
	}
}

func TestStatusPreservesSplitIndexContents(t *testing.T) {
	repo, _, _, _ := statusTestRepo(t)
	reviewTestGit(t, repo, "update-index", "--split-index")
	gitDir := filepath.Join(repo, ".git")
	shared, err := filepath.Glob(filepath.Join(gitDir, "sharedindex.*"))
	if err != nil || len(shared) == 0 {
		t.Fatalf("shared index missing: %v", err)
	}
	before := make(map[string][]byte)
	for _, path := range append(shared, filepath.Join(gitDir, "index")) {
		before[path], err = os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
	}
	if got := statusJSON(t, 0, repo); got.Checkout.Dirty {
		t.Fatal("clean split-index worktree reported dirty")
	}
	workflowFile(t, filepath.Join(repo, "file.txt"), "changed contents\n")
	if got := statusJSON(t, 0, repo); !got.Checkout.Dirty {
		t.Fatal("dirty split-index worktree reported clean")
	}
	for path, want := range before {
		got, err := os.ReadFile(path)
		if err != nil || !bytes.Equal(got, want) {
			t.Fatalf("index contents changed at %s: %v", path, err)
		}
	}
}

func TestStatusReportsReferencesWithoutProse(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	note := filepath.Join(plans, "repo-"+root[:12], "FASTLANE", "free-text.md")
	for _, fixture := range []struct{ header, want string }{
		{"#42, head abc. Independent review passed", "#42"},
		{"example/repo#42", "example/repo#42"},
		{"#42. Independent review passed", "#42"},
		{"example/repo#42.", "example/repo#42"},
		{"#42extra", ""},
		{"https://github.com/example/repo/pull/42, ready to merge", "https://github.com/example/repo/pull/42"},
		{"none", ""},
		{"Independent review passed #42", ""},
	} {
		workflowFile(t, note, fmt.Sprintf("Repo-ID: %s\nSource: user request\nBranch: main\nPR: %s\n", root, fixture.header))
		got := statusJSON(t, 0, repo)
		if got.Task == nil || got.Task.Issue != nil {
			t.Errorf("%q: expected a task without an issue, got %+v", fixture.header, got.Task)
		}
		if got.Task == nil || (fixture.want == "" && got.Task.PR != nil) ||
			(fixture.want != "" && (got.Task.PR == nil || *got.Task.PR != fixture.want)) {
			t.Errorf("%q: expected PR %q, got %+v", fixture.header, fixture.want, got.Task)
		}
		text, _ := statusCLI(t, 0, repo, "--text")
		if !strings.Contains(text, "free-text.md") || strings.Contains(text, "review passed") {
			t.Errorf("unexpected text: %s", text)
		}
	}
}

func TestStatusFailsWhenPlanDirectoryCannotBeScanned(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	namespace := filepath.Dir(plan)
	if err := os.Rename(namespace, namespace+".saved"); err != nil {
		t.Fatal(err)
	}
	workflowFile(t, namespace, "")
	out, err := statusCLI(t, 1, repo)
	if out != "" || !strings.Contains(err, namespace) {
		t.Fatalf("out=%s stderr=%s", out, err)
	}

	legacy := filepath.Join(plans, "FASTLANE", "repo-fallback.md")
	workflowFile(t, legacy, "Repo: "+statusOrigin+"\nBranch: main\n")
	if got := statusJSON(t, 0, repo); got.Task == nil || filepath.Base(got.Task.Path) != "repo-fallback.md" {
		t.Fatal(got)
	}

	reviewTestGit(t, repo, "remote", "remove", "origin")
	rootFile := filepath.Join(t.TempDir(), "not-a-directory")
	workflowFile(t, rootFile, "")
	t.Setenv("ENGENTIC_PLAN_DIR", rootFile)
	out, err = statusCLI(t, 1, repo)
	if out != "" || !strings.Contains(err, rootFile) {
		t.Fatalf("out=%s stderr=%s", out, err)
	}
}

func TestStatusFailsWhenPlanDirectoryLinkIsDangling(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	namespace := filepath.Join(plans, "repo-"+root[:12])
	for _, fixture := range []struct {
		name, link string
		root       bool
	}{
		{"namespace", namespace, false},
		{"fast lane", filepath.Join(namespace, "FASTLANE"), false},
		{"plan root", filepath.Join(t.TempDir(), "plan-root"), true},
	} {
		t.Run(fixture.name, func(t *testing.T) {
			if err := os.MkdirAll(filepath.Dir(fixture.link), 0755); err != nil {
				t.Fatal(err)
			}
			target := filepath.Join(t.TempDir(), "missing")
			if err := os.Symlink(target, fixture.link); err != nil {
				if runtime.GOOS == "windows" {
					t.Skipf("symlinks unavailable: %v", err)
				}
				t.Fatal(err)
			}
			t.Cleanup(func() {
				if err := os.Remove(fixture.link); err != nil {
					t.Error(err)
				}
			})
			if fixture.root {
				reviewTestGit(t, repo, "remote", "remove", "origin")
				t.Setenv("ENGENTIC_PLAN_DIR", fixture.link)
			}
			out, err := statusCLI(t, 1, repo)
			if out != "" || !strings.Contains(err, fixture.link) {
				t.Fatalf("out=%s stderr=%s", out, err)
			}
		})
	}
	t.Setenv("ENGENTIC_PLAN_DIR", filepath.Join(t.TempDir(), "absent"))
	if got := statusJSON(t, 0, repo); got.Task != nil {
		t.Fatal(got)
	}
}

func TestStatusRequiresOwnershipForLinearSelectors(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	readme := filepath.Join(plans, "PR-PROJ-1", "README.md")
	workflowFile(t, readme, "Issue: PROJ-1\n")
	statusCLI(t, 1, repo, "--issue", "PROJ-1")
	workflowFile(t, readme, "Issue: PROJ-1\nRepo: "+statusOrigin+"\n")
	if got := statusJSON(t, 0, repo, "--issue", "PROJ-1"); got.Task == nil || *got.Task.Issue != "PROJ-1" {
		t.Fatal(got)
	}
	reviewTestGit(t, repo, "remote", "remove", "origin")
	statusCLI(t, 1, repo, "--issue", "PROJ-1")
	workflowFile(t, readme, "Issue: PROJ-1\nRepo-ID: "+root+"\n")
	if got := statusJSON(t, 0, repo, "--issue", "PROJ-1"); got.Task == nil || *got.Task.Issue != "PROJ-1" {
		t.Fatal(got)
	}
}

func TestStatusShowsLegacyRemediationAndChangedFile(t *testing.T) {
	repo, reviewed, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	path := "tests/test_tool_guidance_eval.py"
	workflowFile(t, filepath.Join(repo, path), "test update\n")
	reviewTestGit(t, repo, "add", path)
	reviewTestGit(t, repo, "commit", "-qm", "fix review finding")
	workflowFile(t, filepath.Join(plan, "REVIEW-"+reviewed[:7]+".md"), fmt.Sprintf(`---
head: %s
---

| Criterion | Verdict |
| :-- | :-- |
| CI passes | unmet |

1. **[blocking] The check fails.**
   - Status: fixed in 76ff866

## Addressed
`, reviewed))
	statusReviewJSON(t, repo, map[string]string{
		"commits_since": "1", "blocking": "null", "criteria_not_met": "null",
		"remediation_recorded": "true", "recorded_fixes": "1", "recorded_not_fixed": "0",
		"changed_files": `["tests/test_tool_guidance_eval.py"]`,
	})
	out, err := statusCLI(t, 0, repo, "--text")
	for _, clause := range []string{"1 commit since review", "remediation recorded", "Blocking",
		"1 fix recorded by the author, not confirmed by a later review", "1 changed file", path} {
		if !strings.Contains(out, clause) {
			t.Errorf("text missing %q:\n%s", clause, out)
		}
	}
	if !strings.Contains(strings.Join(strings.Fields(out), " "), "Criteria not recorded") {
		t.Errorf("text missing Criteria row:\n%s", out)
	}
	if err != "" || strings.Count(out, "not recorded") != 2 {
		t.Fatalf("out=%s stderr=%s", out, err)
	}
	for _, clause := range []string{"approved", "verified", "correct", "ready", "Stage", "CI passes", "no fix recorded"} {
		if strings.Contains(out, clause) {
			t.Errorf("text contains %q:\n%s", clause, out)
		}
	}

	before, _ := statusCLI(t, 0, repo, "--json")
	tree := reviewTestGit(t, repo, "rev-parse", reviewed+"^{tree}")
	if err := os.Remove(filepath.Join(repo, ".git", "objects", tree[:2], tree[2:])); err != nil {
		t.Fatal(err)
	}
	diagnostic := "could not list changed files since review REVIEW-" + reviewed[:7] + ".md"
	wantJSON := strings.Replace(before, `"changed_files":["tests/test_tool_guidance_eval.py"]`, `"changed_files":null`, 1)
	wantJSON = strings.Replace(wantJSON, `"unreadable":[]`, `"unreadable":["`+diagnostic+`"]`, 1)
	if got, err := statusCLI(t, 0, repo, "--json"); got != wantJSON || err != "WARNING: "+diagnostic+"\n" {
		t.Fatalf("out=%s stderr=%s", got, err)
	}
	if got, err := statusCLI(t, 0, repo, "--text"); !strings.Contains(strings.Join(strings.Fields(got), " "), "Since review not available") ||
		!strings.Contains(got, "1 fix recorded by the author") || err != "WARNING: "+diagnostic+"\n" {
		t.Fatalf("out=%s stderr=%s", got, err)
	}
}

func TestStatusCountsRecordedOutcomes(t *testing.T) {
	repo, head, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	workflowFile(t, filepath.Join(plan, "REVIEW-"+head[:7]+".md"), fmt.Sprintf("---\nhead: %s\nblocking: 1\ncriteria_not_met: 3\n---\n", head)+
		"Status: FIXED in `abc1234` (author note)\n"+
		"  * **Status:** already fixed in abc1234\n"+
		"    Status: verified in working tree (uncommitted)\n"+
		"  - Status: DEFERRED\n"+
		"1. Status: disagreed with the finding\n"+
		"```inline example```\n"+
		"__Status__: not reproducible\n"+
		"Status: investigating\n"+
		"- Details: Status: fixed in abc1234\n"+
		"````markdown\n```\nStatus: fixed\n````\n"+
		"~~~text\nStatus: deferred\n~~~\n")
	statusReviewJSON(t, repo, map[string]string{
		"blocking": "1", "criteria_not_met": "3", "recorded_fixes": "3",
		"recorded_not_fixed": "3", "remediation_recorded": "false",
	})
	out, err := statusCLI(t, 0, repo, "--text")
	for _, clause := range []string{"1 blocking at the reviewed commit", "3 criteria not marked as met at the reviewed commit",
		"3 fixes recorded by the author, not confirmed by a later review", "3 findings recorded as deferred, disagreed, or not reproducible"} {
		if !strings.Contains(out, clause) {
			t.Errorf("text missing %q:\n%s", clause, out)
		}
	}
	if err != "" {
		t.Fatal(err)
	}
}

// Each outcome the workflow contract offers must be counted, and none may clear a blocker.
func TestStatusCountsContractOutcomesWithoutClearingBlockers(t *testing.T) {
	contract, err := os.ReadFile(filepath.Join("..", "..", "contracts", "WORKFLOW.md"))
	if err != nil {
		t.Fatal(err)
	}
	_, rule, _ := strings.Cut(string(contract), "**Open review findings:**")
	rule, _, _ = strings.Cut(rule, "\n## ")
	outcomes := regexp.MustCompile("`(deferred — [^`]+)`").FindAllStringSubmatch(rule, -1)
	repo, head, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	body := fmt.Sprintf("---\nhead: %s\nblocking: 1\ncriteria_not_met: 1\n---\nStatus: fixed in abc1234\n", head)
	for _, outcome := range outcomes {
		body += "Status: " + outcome[1] + "\n"
	}
	// A new session has only the report, so the two decisions need different records.
	for _, decision := range []string{"accepted", "downgraded"} {
		if form := "Status: deferred — " + decision + " by the maintainer: "; strings.Count(body, form) != 1 {
			t.Fatalf("contract outcomes = %q, want one %q", outcomes, form)
		}
	}
	workflowFile(t, filepath.Join(plan, "REVIEW-"+head[:7]+".md"), body)
	statusReviewJSON(t, repo, map[string]string{
		"blocking": "1", "criteria_not_met": "1", "recorded_fixes": "1", "recorded_not_fixed": fmt.Sprint(len(outcomes)),
	})
}

func TestStatusRejectsInvalidReviewCounts(t *testing.T) {
	repo, head, root, plans := statusTestRepo(t)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	for _, invalid := range []string{"", "'2'", "\"2\"", "-1", "+1", "1.5", "2x", "99999999999999999999999999"} {
		t.Run(fmt.Sprintf("%q", invalid), func(t *testing.T) {
			workflowFile(t, filepath.Join(plan, "REVIEW-"+head[:7]+".md"), fmt.Sprintf(
				"---\nhead: %s\nblocking: %s\ncriteria_not_met: %s\n---\n", head, invalid, invalid))
			statusReviewJSON(t, repo, map[string]string{"blocking": "null", "criteria_not_met": "null"})
			if out, err := statusCLI(t, 0, repo, "--text"); strings.Count(out, "not recorded") != 2 || err != "" {
				t.Fatalf("out=%s stderr=%s", out, err)
			}
		})
	}
}

func TestStatusListsChangedPathsSafely(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	workflowFile(t, filepath.Join(repo, ".gitmodules"), "[submodule \"module\"]\n\tpath = module\n\turl = ../module\n")
	reviewTestGit(t, repo, "add", ".gitmodules")
	reviewTestGit(t, repo, "commit", "-qm", "register module path")
	reviewed := reviewTestGit(t, repo, "rev-parse", "HEAD")
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	workflowFile(t, filepath.Join(plan, "REVIEW-"+reviewed[:7]+".md"), fmt.Sprintf("---\nhead: %s\n---\n", reviewed))
	reviewTestGit(t, repo, "mv", "file.txt", "a-renamed.txt")
	path, displayPath := "b-space.txt", "b-space.txt"
	if runtime.GOOS != "windows" {
		path = " b-line\nbreak\x1b\u202e "
		displayPath = " b-linebreak "
	}
	for _, file := range []string{path, "c.txt", "d.txt", "z-hidden.txt"} {
		workflowFile(t, filepath.Join(repo, file), "")
	}
	reviewTestGit(t, repo, "add", ".")
	reviewTestGit(t, repo, "update-index", "--add", "--cacheinfo", "160000,"+root+",module")
	reviewTestGit(t, repo, "commit", "-qm", "change several paths")
	reviewTestGit(t, repo, "config", "diff.renames", "true")
	reviewTestGit(t, repo, "config", "submodule.module.ignore", "all")
	orderFile := filepath.Join(t.TempDir(), "order")
	workflowFile(t, orderFile, "z-hidden.txt\n")
	reviewTestGit(t, repo, "config", "diff.orderFile", orderFile)
	reviewTestGit(t, repo, "config", "diff.external", "false")
	paths := []string{"a-renamed.txt", path, "c.txt", "d.txt", "file.txt", "module", "z-hidden.txt"}
	if runtime.GOOS != "windows" {
		paths[0], paths[1] = paths[1], paths[0]
	}
	want, err := json.Marshal(paths)
	if err != nil {
		t.Fatal(err)
	}
	statusReviewJSON(t, repo, map[string]string{"changed_files": string(want)})
	out, warnings := statusCLI(t, 0, repo, "--text")
	for _, clause := range []string{"7 changed files", "a-renamed.txt", displayPath, "c.txt", "d.txt", "file.txt", "2 more"} {
		if !strings.Contains(out, clause) {
			t.Errorf("text missing %q:\n%s", clause, out)
		}
	}
	if warnings != "" || strings.ContainsAny(out, "\x1b\u202e") ||
		strings.Contains(out, "line\nbreak") || strings.Contains(out, "z-hidden.txt") || strings.Contains(out, "module") {
		t.Fatalf("out=%s stderr=%s", out, warnings)
	}
}
