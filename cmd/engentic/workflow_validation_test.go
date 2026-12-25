package main

import (
	"bytes"
	"encoding/json"
	"net/url"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func validateWorkflow(t *testing.T, status int, args ...string) string {
	t.Helper()
	var out, stderr bytes.Buffer
	if code := runValidate(args, &out, &stderr); code != status {
		t.Fatalf("validate %v returned %d, want %d: %s%s", args, code, status, out.String(), stderr.String())
	}
	if status != 0 && args[0] == "resolve-plan" {
		return stderr.String()
	}
	return out.String()
}

func resolveWorkflow(t *testing.T, plans, repo string, args ...string) map[string]any {
	t.Helper()
	output := validateWorkflow(t, 0, append([]string{"resolve-plan", "--plan-root", plans, "--repo-root", repo}, args...)...)
	var data map[string]any
	if err := json.Unmarshal([]byte(output), &data); err != nil {
		t.Fatal(err, output)
	}
	return data
}

func workflowFile(t *testing.T, path, text string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(text), 0644); err != nil {
		t.Fatal(err)
	}
}

func TestWorkflowCheckPlanResearchWarnings(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "repo-0123456789ab", "issue-1")
	workflowFile(t, filepath.Join(dir, "README.md"), "Repo: none\nIssue: #1\nGaps: none\nOpen questions: none\nResearch: missing-report\n")
	stage := filepath.Join(dir, "STAGE-01-example.md")
	workflowFile(t, stage, `# Stage 01
requires: none
## Scope
## Acceptance criteria covered
## Dependencies
## Gaps resolved here
## Context
## Verification
## What the agent must not do
## Definition of done
## Open questions carried
`)
	var stdout, stderr bytes.Buffer
	if code := runValidate([]string{"check-plan", dir}, &stdout, &stderr); code != 0 {
		t.Fatalf("check-plan returned %d: %s", code, &stderr)
	}
	if got := stdout.String(); got != "check-plan: PASS\n" {
		t.Errorf("stdout = %q", got)
	}
	if got := stderr.String(); got != "WARNING: README.md: no saved report for Research: missing-report\n" {
		t.Errorf("stderr = %q", got)
	}
}

func workflowFileURL(repo string) string {
	// A drive letter belongs in the path, not the authority of a file URL.
	path := "/" + strings.TrimPrefix(filepath.ToSlash(repo), "/")
	return (&url.URL{Scheme: "file", Path: path}).String()
}

func TestWorkflowLocalCloneOrigins(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	root := reviewTestGit(t, repo, "rev-list", "--max-parents=0", "HEAD")
	plans := t.TempDir()
	origins := []string{workflowFileURL(repo)}
	// Drive-letter paths can be interpreted as SCP remotes. Keep the original
	// POSIX path case and exercise unambiguous file URLs everywhere.
	if filepath.VolumeName(repo) == "" {
		origins = append(origins, repo)
	}
	for _, origin := range origins {
		clone := filepath.Join(t.TempDir(), "clone")
		reviewTestGit(t, repo, "clone", "-q", "--no-checkout", origin, clone)
		got := resolveWorkflow(t, plans, clone, "--issue", "#5")
		if got["matches_remote"] != nil || got["identity"].(map[string]any)["repo_id"] != root {
			t.Fatal(got)
		}
		args := []string{"migrate-plans", "--repo-root", clone, "--plan-root", plans}
		if got := validateWorkflow(t, 0, args...); strings.TrimSpace(got) != "[]" {
			t.Fatal(got)
		}
		validateWorkflow(t, 1, append(args, "--remote", origin)...)
		validateWorkflow(t, 1, "resolve-plan", "--repo-root", clone, "--plan-root", plans, "--issue", "#5", "--remote", origin)
	}
}

func TestWorkflowCloneWorktreeMoveAndShallow(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	expected := reviewTestGit(t, repo, "rev-list", "--max-parents=0", "HEAD")
	root := t.TempDir()
	clone, worktree, shallow := filepath.Join(root, "clone"), filepath.Join(root, "worktree"), filepath.Join(root, "shallow")
	reviewTestGit(t, repo, "clone", "-q", repo, clone)
	reviewTestGit(t, repo, "worktree", "add", "-q", worktree)
	reviewTestGit(t, repo, "clone", "-q", "--depth", "1", workflowFileURL(repo), shallow)
	plans := t.TempDir()
	resolve := func(dir string, flags ...string) map[string]any {
		t.Helper()
		got := resolveWorkflow(t, plans, dir, append([]string{"--issue", "#5"}, flags...)...)
		id := got["identity"].(map[string]any)
		if id["repo_id"] != expected {
			t.Fatal(got)
		}
		return got
	}
	path := resolve(clone)["path"].(string)
	if err := os.Mkdir(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if got := resolve(worktree); got["identity"].(map[string]any)["name"] != "repo" || got["path"] != path {
		t.Fatal(got)
	}
	moved := filepath.Join(root, "moved")
	if err := os.Rename(clone, moved); err != nil {
		t.Fatal(err)
	}
	if got := resolve(moved); got["path"] != path {
		t.Fatal(got)
	}
	refused := func(dir, want string) {
		t.Helper()
		got := validateWorkflow(t, 1, "resolve-plan", "--plan-root", plans, "--repo-root", dir, "--issue", "#5")
		if !strings.Contains(got, want) {
			t.Fatalf("want %q in %q", want, got)
		}
	}
	refused(shallow, "unshallow")
	workflowFile(t, filepath.Join(shallow, ".agents", "workflow.md"), "## Identity\n- Repo-ID: "+expected+"\n")
	if got := resolve(shallow); got["identity"].(map[string]any)["source"] != "pinned" || got["path"] != path {
		t.Fatal(got)
	}
	if err := os.Remove(filepath.Dir(path)); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(plans, "repo-000000000000"), 0755); err != nil {
		t.Fatal(err)
	}
	refused(repo, "History root changed")
	if got := resolve(repo, "--new-identity"); filepath.Dir(got["path"].(string)) != filepath.Join(plans, "repo-"+expected[:12]) {
		t.Fatal(got)
	}
}

func TestWorkflowMigrationResearchTarget(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	reports := filepath.Join(plans, "github.com", "o", "r", "RESEARCH")
	good, foreign := filepath.Join(reports, "good.md"), filepath.Join(reports, "foreign.md")
	original := "Target: o/r@" + strings.Repeat("a", 40) + "\n"
	workflowFile(t, good, original)
	workflowFile(t, foreign, strings.Replace(original, "o/r", "other/r", 1))
	migrate := func(status int, flags ...string) []map[string]any {
		t.Helper()
		args := []string{"migrate-plans", "--plan-root", plans, "--repo-root", repo, "--remote", "git@github.com:o/r.git"}
		var items []map[string]any
		if err := json.Unmarshal([]byte(validateWorkflow(t, status, append(args, flags...)...)), &items); err != nil {
			t.Fatal(err)
		}
		return items
	}
	preview := migrate(0)
	if len(preview) != 2 || preview[0]["action"] != "repo-mismatch" || preview[1]["action"] != "move" {
		t.Fatal(preview)
	}
	target := preview[1]["to"].(string)
	if _, err := os.Stat(target); !os.IsNotExist(err) {
		t.Fatalf("preview created %s: %v", target, err)
	}
	preview[1]["action"] = "moved"
	if got := migrate(1, "--apply"); !reflect.DeepEqual(got, preview) {
		t.Fatal(got)
	}
	if _, err := os.Stat(foreign); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(good); !os.IsNotExist(err) {
		t.Fatalf("source retained: %v", err)
	}
	root := reviewTestGit(t, repo, "rev-list", "--max-parents=0", "HEAD")
	if got, err := os.ReadFile(target); err != nil || string(got) != "Repo-ID: "+root+"\n"+original {
		t.Fatalf("%q %v", got, err)
	}
}

func TestWorkflowFastlaneBranchAndIssue(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	const remote = "git@github.com:o/r.git"
	const branch = "fix/small-change"
	resolve := func(flag, value string, options ...string) map[string]any {
		t.Helper()
		return resolveWorkflow(t, plans, repo, append([]string{"--remote", remote, "--lane", "fastlane", flag, value}, options...)...)
	}
	refused := func(want string, options ...string) {
		t.Helper()
		args := []string{"resolve-plan", "--plan-root", plans, "--repo-root", repo, "--remote", remote, "--branch", branch}
		got := validateWorkflow(t, 1, append(args, options...)...)
		if !strings.Contains(got, want) {
			t.Fatalf("want %q in %q", want, got)
		}
	}
	issue := resolve("--issue", "#5")
	note := issue["path"].(string)
	id := issue["identity"].(map[string]any)["repo_id"].(string)
	headers := "Repo-ID: " + id + "\nRepo: " + remote + "\nSource: o/r#5\nBranch: " + branch + "\n"
	workflowFile(t, note, "Repo: "+remote+"\nSource: o/r#5\n")
	if got := resolve("--issue", "#5"); got["path"] != note {
		t.Fatal(got)
	}
	if got := validateWorkflow(t, 1, "resolve-plan", "--plan-root", plans, "--repo-root", repo, "--remote", "git@github.com:fork/r.git", "--lane", "fastlane", "--issue", "#5"); !strings.Contains(got, "--slug") {
		t.Fatal(got)
	}
	workflowFile(t, note, headers)
	checkBoth := func(path string) {
		t.Helper()
		for _, got := range []map[string]any{resolve("--branch", branch), resolve("--issue", "#5")} {
			if got["path"] != path {
				t.Fatal(got)
			}
		}
	}
	checkBoth(note)
	refused("No plan directory matches")
	workflowFile(t, filepath.Join(filepath.Dir(note), "issue-5.REVIEW-a1b2c3d.md"), headers)
	if got := resolve("--branch", branch); got["path"] != note {
		t.Fatal(got)
	}
	legacy := filepath.Join(plans, "github.com", "o", "r", "FASTLANE", "PR-5.md")
	workflowFile(t, legacy, strings.Replace(headers, "Branch:", strings.Repeat("Review detail\n", 30)+"Branch:", 1))
	refused("Ambiguous fast-lane notes", "--lane", "fastlane")
	if got := resolve("--branch", branch, "--no-legacy"); got["path"] != note {
		t.Fatal(got)
	}
	workflowFile(t, note, strings.Replace(headers, id, strings.Repeat("0", 40), 1))
	refused("Repo-ID does not match", "--lane", "fastlane")
	workflowFile(t, note, strings.Replace(headers, "o/r#5", "other/r#5", 1))
	refused("issue belongs to another repository", "--lane", "fastlane")
	if err := os.Remove(note); err != nil {
		t.Fatal(err)
	}
	checkBoth(legacy)
	refused("No fast-lane note matches", "--lane", "fastlane", "--no-legacy")
	workflowFile(t, legacy, strings.Replace(headers, remote, "git@github.com:other/r.git", 1))
	refused("No fast-lane note matches", "--lane", "fastlane")
}

func TestWorkflowNoOrigin(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	resolve := func(args ...string) string {
		t.Helper()
		return resolveWorkflow(t, plans, repo, args...)["path"].(string)
	}
	issue := resolveWorkflow(t, plans, repo, "--issue", "#5")
	plan := issue["path"].(string)
	if filepath.Base(plan) != "issue-5" || issue["issue_header"] != "#5" {
		t.Fatal(issue)
	}
	for _, tc := range []struct{ lane, flag, value, name string }{
		{"plan", "--slug", "idea", "idea"},
		{"fastlane", "--issue", "#5", "issue-5.md"},
		{"research", "--slug", "idea", "idea.md"},
	} {
		if path := resolve("--lane", tc.lane, tc.flag, tc.value); filepath.Base(path) != tc.name {
			t.Fatal(path)
		}
	}
	id := issue["identity"].(map[string]any)["repo_id"].(string)
	workflowFile(t, filepath.Join(plan, "README.md"), "Repo-ID: "+id+"\nIssue: upstream/repo#5\n")
	workflowFile(t, filepath.Join(plan, "BRANCH"), "feature/test\n")
	if path := resolve("--branch", "feature/test"); path != plan {
		t.Fatal(path)
	}
	fail := func(args ...string) string {
		t.Helper()
		return validateWorkflow(t, 1, append([]string{"resolve-plan", "--plan-root", plans, "--repo-root", repo}, args...)...)
	}
	for _, ref := range [][]string{{"--issue", "#5"}, {"--branch", "feature/test"}} {
		if got := fail(append(ref, "--remote", "git@github.com:fork/repo.git")...); !strings.Contains(got, "--slug") {
			t.Fatal(got)
		}
		if path := resolve(append(ref, "--remote", "git@github.com:upstream/repo.git")...); path != plan {
			t.Fatal(path)
		}
	}
	fail("--slug", "issue-5")
	note := resolve("--issue", "CUR-42", "--lane", "fastlane")
	headers := "Repo-ID: " + id + "\nRepo: none\nSource: CUR-42\nBranch: fix/small\n"
	workflowFile(t, note, headers)
	if path := resolve("--branch", "fix/small", "--lane", "fastlane"); path != note {
		t.Fatal(path)
	}
	workflowFile(t, note, strings.Replace(headers, id, strings.Repeat("0", 40), 1))
	fail("--branch", "fix/small", "--lane", "fastlane")
}

func TestWorkflowBranchClassifiesFullPath(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := filepath.Join(t.TempDir(), "demo")
	for source, path := range map[string]string{"legacy": "PR-demo-1", "legacy-namespaced": "github.com/o/demo/PR-1"} {
		workflowFile(t, filepath.Join(plans, path, "README.md"), "Repo: git@github.com:o/demo.git\n")
		workflowFile(t, filepath.Join(plans, path, "BRANCH"), source+"\n")
		got := resolveWorkflow(t, plans, repo, "--branch", source, "--remote", "git@github.com:o/demo.git")
		if got["source"] != source {
			t.Fatal(got)
		}
	}
}

func TestWorkflowBranchSkipsUnreadableFiles(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	seed := resolveWorkflow(t, plans, repo, "--issue", "#1")
	healthy := seed["path"].(string)
	namespace := filepath.Dir(healthy)
	workflowFile(t, filepath.Join(healthy, "BRANCH"), "fix/healthy\n")
	args := []string{"resolve-plan", "--plan-root", plans, "--repo-root", repo, "--branch"}
	baseline := validateWorkflow(t, 0, append(args, "fix/healthy")...)

	invalid := filepath.Join(namespace, "issue-2", "BRANCH")
	workflowFile(t, invalid, "\xff")
	unreadable := filepath.Join(namespace, "issue-3", "BRANCH")
	if err := os.MkdirAll(unreadable, 0755); err != nil {
		t.Fatal(err)
	}
	workflowFile(t, filepath.Join(namespace, "issue-4", "BRANCH"), "fix/duplicate\n")
	workflowFile(t, filepath.Join(namespace, "issue-5", "BRANCH"), "fix/duplicate\n")
	labelled := filepath.Join(namespace, "issue-6", "BRANCH")
	workflowFile(t, labelled, "Branch: fix/healthy\n")
	multiline := filepath.Join(namespace, "issue-7", "BRANCH")
	workflowFile(t, multiline, "fix/healthy\nBase: abc123\n")
	empty := filepath.Join(namespace, "issue-8", "BRANCH")
	workflowFile(t, empty, "")
	bom := filepath.Join(namespace, "issue-9", "BRANCH")
	workflowFile(t, bom, "\ufefffeat/x\n")
	for _, tc := range []struct {
		name, branch, wantOut, wantError string
		wantCode                         int
	}{
		{name: "healthy match", branch: "fix/healthy", wantOut: baseline},
		{name: "trimmed selector", branch: " fix/healthy ", wantOut: baseline},
		{name: "no match", branch: "fix/missing", wantError: "No plan directory matches branch", wantCode: 1},
		{name: "byte order mark", branch: "feat/x", wantError: "No plan directory matches branch", wantCode: 1},
		{name: "invalid name never matches", branch: "Branch: fix/healthy", wantError: "No plan directory matches branch", wantCode: 1},
		{name: "ambiguous", branch: "fix/duplicate", wantError: "Ambiguous plan directories match branch", wantCode: 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			if code := runValidate(append(args, tc.branch), &stdout, &stderr); code != tc.wantCode || stdout.String() != tc.wantOut {
				t.Fatalf("exit %d, stdout %q, stderr %q", code, stdout.String(), stderr.String())
			}
			for _, want := range []string{invalid, unreadable, "invalid UTF-8", tc.wantError} {
				if !strings.Contains(stderr.String(), want) {
					t.Errorf("stderr %q does not contain %q", stderr.String(), want)
				}
			}
			for _, want := range []string{
				labelled + ": invalid Git branch name. Write only the branch name on one line.",
				multiline + ": multiple non-empty lines. Write only the branch name on one line.",
				empty + ": empty. Write only the branch name on one line.",
				bom + ": leading UTF-8 byte order mark. Write only the branch name on one line.",
			} {
				if !strings.Contains(stderr.String(), want) {
					t.Errorf("stderr %q does not contain %q", stderr.String(), want)
				}
			}
			if tc.name == "ambiguous" {
				for _, name := range []string{"issue-4", "issue-5"} {
					if !strings.Contains(stderr.String(), filepath.Join(namespace, name)) {
						t.Errorf("stderr %q does not name %s", stderr.String(), name)
					}
				}
			}
		})
	}
}

func TestWorkflowBranchWarnsOnDanglingLinks(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	path := resolveWorkflow(t, plans, repo, "--issue", "#1")["path"].(string)
	namespace := filepath.Dir(path)
	workflowFile(t, filepath.Join(path, "BRANCH"), "fix/healthy\n")
	danglingPlan := filepath.Join(namespace, "issue-2")
	danglingBranch := filepath.Join(namespace, "issue-3", "BRANCH")
	if err := os.Mkdir(filepath.Dir(danglingBranch), 0755); err != nil {
		t.Fatal(err)
	}
	for _, link := range []string{danglingPlan, danglingBranch} {
		if err := os.Symlink(filepath.Join(plans, "missing"), link); err != nil {
			t.Skipf("symlinks unavailable: %v", err)
		}
	}
	var stdout, stderr bytes.Buffer
	args := []string{"resolve-plan", "--plan-root", plans, "--repo-root", repo, "--branch", "fix/healthy"}
	if code := runValidate(args, &stdout, &stderr); code != 0 || !json.Valid(stdout.Bytes()) {
		t.Fatalf("exit %d, stdout %q, stderr %q", code, stdout.String(), stderr.String())
	}
	for _, path := range []string{danglingPlan, danglingBranch} {
		if !strings.Contains(stderr.String(), path) {
			t.Errorf("stderr %q does not contain %q", stderr.String(), path)
		}
	}
}

func TestWorkflowPlanRenameGuidance(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	const oldRemote = "https://github.com/example/original.git"
	const newRemote = "https://github.com/example/renamed.git"
	reviewTestGit(t, repo, "remote", "add", "origin", oldRemote)
	seed := resolveWorkflow(t, plans, repo, "--issue", "#7")
	path := seed["path"].(string)
	repoID := seed["identity"].(map[string]any)["repo_id"].(string)
	workflowFile(t, filepath.Join(path, "BRANCH"), "fix/demo\n")
	reviewTestGit(t, repo, "remote", "set-url", "origin", newRemote)

	for _, tc := range []struct {
		name, repoHeader, issue, id string
		wantHint                    bool
	}{
		{"old remote", oldRemote, "example/original#7", repoID, true},
		{"bare issue", oldRemote, "#7", repoID, true},
		{"no Repo header", "", "example/original#7", repoID, true},
		{"Repo none", "none", "example/original#7", repoID, true},
		{"Repo updated", newRemote, "example/original#7", repoID, true},
		{"issue URL", "", "https://github.com/example/original/issues/7", repoID, true},
		{"no Repo-ID", oldRemote, "example/original#7", "", false},
		{"wrong issue number", oldRemote, "example/original#8", repoID, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			headers := "Issue: " + tc.issue + "\n"
			if tc.repoHeader != "" {
				headers += "Repo: " + tc.repoHeader + "\n"
			}
			if tc.id != "" {
				headers += "Repo-ID: " + tc.id + "\n"
			}
			workflowFile(t, filepath.Join(path, "README.md"), headers)
			for _, selector := range [][]string{{"--issue", "#7"}, {"--branch", "fix/demo"}} {
				args := append([]string{"resolve-plan", "--plan-root", plans, "--repo-root", repo}, selector...)
				err := validateWorkflow(t, 1, args...)
				if !strings.Contains(err, "Plan issue belongs to another repository") || strings.Contains(err, "--remote") != tc.wantHint {
					t.Errorf("%v: want hint %t, got %q", selector, tc.wantHint, err)
				}
				if tc.wantHint {
					if got := resolveWorkflow(t, plans, repo, append(selector, "--remote", oldRemote)...); got["path"] != path {
						t.Fatalf("%v: resolved to %v, want %s", selector, got, path)
					}
				}
			}
		})
	}

	workflowFile(t, filepath.Join(path, "README.md"), "Repo-ID: "+strings.Repeat("0", 40)+"\nRepo: "+oldRemote+"\nIssue: #7\n")
	args := []string{"resolve-plan", "--plan-root", plans, "--repo-root", repo, "--issue", "#7"}
	if err := validateWorkflow(t, 1, append(args, "--remote", oldRemote)...); !strings.Contains(err, "Repo-ID does not match") {
		t.Fatalf("expected Repo-ID refusal with override, got %q", err)
	}
}

func TestWorkflowFastlaneRenameGuidance(t *testing.T) {
	t.Parallel()
	repo, _ := reviewTestRepo(t)
	plans := t.TempDir()
	const oldRemote = "https://github.com/example/original.git"
	const newRemote = "https://github.com/example/renamed.git"
	reviewTestGit(t, repo, "remote", "add", "origin", oldRemote)
	seed := resolveWorkflow(t, plans, repo, "--lane", "fastlane", "--issue", "#7")
	path := seed["path"].(string)
	repoID := seed["identity"].(map[string]any)["repo_id"].(string)
	workflowFile(t, path, "Repo-ID: "+repoID+"\nRepo: "+oldRemote+"\nIssue: example/original#7\nBranch: fix/demo\n")
	reviewTestGit(t, repo, "remote", "set-url", "origin", newRemote)
	for _, selector := range [][]string{{"--issue", "#7"}, {"--branch", "fix/demo"}} {
		flags := append([]string{"--lane", "fastlane"}, selector...)
		args := append([]string{"resolve-plan", "--plan-root", plans, "--repo-root", repo}, flags...)
		if err := validateWorkflow(t, 1, args...); !strings.Contains(err, "--remote") {
			t.Errorf("%v: expected rename guidance, got %q", selector, err)
		}
		if got := resolveWorkflow(t, plans, repo, append(flags, "--remote", oldRemote)...); got["path"] != path {
			t.Fatalf("%v: resolved to %v, want %s", selector, got, path)
		}
	}

	// Fast-lane lookup by branch also requires any recorded Repo to match the override.
	workflowFile(t, path, "Repo-ID: "+repoID+"\nRepo: "+newRemote+"\nIssue: example/original#7\nBranch: fix/demo\n")
	args := []string{"resolve-plan", "--plan-root", plans, "--repo-root", repo, "--lane", "fastlane", "--branch", "fix/demo"}
	if err := validateWorkflow(t, 1, args...); strings.Contains(err, "--remote") {
		t.Fatalf("gave recovery guidance for inconsistent note headers: %q", err)
	}
}
