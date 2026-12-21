package cmux

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"testing"
)

func cmuxTestGit(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", args...)
	cmd.Dir = dir
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v: %s", args, err, out)
	}
	return strings.TrimSpace(string(out))
}

func cmuxTestRepo(t *testing.T) (string, string) {
	t.Helper()
	repo := filepath.Join(t.TempDir(), "repo")
	if err := os.MkdirAll(repo, 0755); err != nil {
		t.Fatal(err)
	}
	cmuxTestGit(t, repo, "init", "-q")
	cmuxTestGit(t, repo, "config", "user.name", "Tester")
	cmuxTestGit(t, repo, "config", "user.email", "t@example.invalid")
	if err := os.WriteFile(filepath.Join(repo, "file.txt"), []byte("one"), 0644); err != nil {
		t.Fatal(err)
	}
	cmuxTestGit(t, repo, "add", "file.txt")
	cmuxTestGit(t, repo, "commit", "-qm", "root")
	sha := cmuxTestGit(t, repo, "rev-parse", "HEAD")
	if len(sha) != 40 {
		t.Fatalf("HEAD = %q, want 40-char SHA", sha)
	}
	return repo, sha
}

func TestResolveCommitSHAFromShort(t *testing.T) {
	repo, sha := cmuxTestRepo(t)
	got, _, err := ResolveCommitSHA(repo, sha[:7])
	if err != nil || got != sha {
		t.Fatalf("ResolveCommitSHA(short) = %q, %v; want %q", got, err, sha)
	}
}

func TestResolveCommitSHAInvalid(t *testing.T) {
	repo, _ := cmuxTestRepo(t)
	for _, ref := range []string{"", "   ", "deadbeef", "no-such-ref-xyz"} {
		if _, _, err := ResolveCommitSHA(repo, ref); err == nil {
			t.Errorf("ResolveCommitSHA(%q) succeeded, want error", ref)
		}
	}
	if _, _, err := ResolveCommitSHA(filepath.Join(t.TempDir(), "missing"), "HEAD"); err == nil {
		t.Error("ResolveCommitSHA in non-repo succeeded, want error")
	}
}

func TestVerifyCheckoutIdentity(t *testing.T) {
	repo, sha := cmuxTestRepo(t)
	_, common, err := ResolveCommitSHA(repo, sha)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := VerifyCheckoutIdentity(repo, common, sha); err != nil {
		t.Fatalf("clean checkout rejected: %v", err)
	}

	other, otherSHA := cmuxTestRepo(t)
	if _, err := VerifyCheckoutIdentity(other, common, sha); err == nil ||
		!strings.Contains(err.Error(), "belongs to a different repository") {
		t.Errorf("unrelated repo err = %v, want different-repository error", err)
	}
	if _, _, err := ResolveCommitSHA(other, otherSHA); err != nil {
		t.Fatal(err)
	}

	cmuxTestGit(t, repo, "commit", "--allow-empty", "-qm", "second")
	sha2 := cmuxTestGit(t, repo, "rev-parse", "HEAD")
	if _, err := VerifyCheckoutIdentity(repo, common, sha); err == nil ||
		!strings.Contains(err.Error(), "HEAD mismatch") {
		t.Errorf("wrong HEAD err = %v, want HEAD mismatch", err)
	}
	_ = sha2

	if err := os.WriteFile(filepath.Join(repo, "dirty.txt"), []byte("x"), 0644); err != nil {
		t.Fatal(err)
	}
	if _, err := VerifyCheckoutIdentity(repo, common, sha2); err == nil ||
		!strings.Contains(err.Error(), "uncommitted or untracked") {
		t.Errorf("dirty checkout err = %v, want uncommitted-changes error", err)
	}
}

func TestDetectWorktreeState(t *testing.T) {
	repo, _ := cmuxTestRepo(t)
	st, err := DetectWorktreeState(repo)
	if err != nil {
		t.Fatal(err)
	}
	if st.InLinkedWorktree || st.IsSubmodule || st.DotWorktreesIgnore {
		t.Fatalf("fresh repo state = %+v, want all false", st)
	}
	if err := os.WriteFile(filepath.Join(repo, ".gitignore"), []byte(".worktrees/\n"), 0644); err != nil {
		t.Fatal(err)
	}
	st, err = DetectWorktreeState(repo)
	if err != nil {
		t.Fatal(err)
	}
	if !st.DotWorktreesIgnore {
		t.Fatalf("ignored state = %+v, want dot_worktrees_ignored", st)
	}
}

func TestResolveSourceBranch(t *testing.T) {
	repo, sha := cmuxTestRepo(t)
	current := cmuxTestGit(t, repo, "branch", "--show-current")
	if current == "" {
		t.Fatal("no current branch in test repo")
	}
	got, err := ResolveSourceBranch(repo, sha, sha, "")
	if err != nil || got != current {
		t.Fatalf("auto branch = %q, %v; want %q", got, err, current)
	}
	got, err = ResolveSourceBranch(repo, current, sha, "")
	if err != nil || got != current {
		t.Fatalf("named-ref branch = %q, %v; want %q", got, err, current)
	}
	got, err = ResolveSourceBranch(repo, sha, sha, current)
	if err != nil || got != current {
		t.Fatalf("explicit branch = %q, %v; want %q", got, err, current)
	}
	if _, err := ResolveSourceBranch(repo, sha, sha, "no-such-branch"); err == nil ||
		!strings.Contains(err.Error(), "does not exist") {
		t.Errorf("missing branch err = %v, want does-not-exist", err)
	}

	cmuxTestGit(t, repo, "branch", "feature")
	cmuxTestGit(t, repo, "commit", "--allow-empty", "-qm", "second")
	sha2 := cmuxTestGit(t, repo, "rev-parse", "HEAD")
	if _, err := ResolveSourceBranch(repo, sha2, sha2, "feature"); err == nil ||
		!strings.Contains(err.Error(), "not reachable") {
		t.Errorf("unreachable branch err = %v, want not-reachable", err)
	}
}

func TestSelectReviewWorktreePath(t *testing.T) {
	repo, sha := cmuxTestRepo(t)
	if settled, err := filepath.EvalSymlinks(repo); err == nil {
		repo = settled
	}
	if _, err := SelectReviewWorktreePath(repo, sha, ""); err == nil ||
		!strings.Contains(err.Error(), "not git-ignored") {
		t.Fatalf("default root without ignore err = %v, want git-ignored error", err)
	}
	if err := os.WriteFile(filepath.Join(repo, ".gitignore"), []byte(".worktrees/\n"), 0644); err != nil {
		t.Fatal(err)
	}
	got, err := SelectReviewWorktreePath(repo, sha, "")
	if err != nil {
		t.Fatal(err)
	}
	matched, _ := regexp.MatchString(regexp.QuoteMeta(filepath.Join(repo, ".worktrees", "review-"+sha[:12]+"-"))+`[0-9a-f]{6}$`, got)
	if !matched {
		t.Fatalf("worktree path = %q, want review-<12>-<6hex> under .worktrees", got)
	}

	inside := filepath.Join(repo, "custom")
	if _, err := SelectReviewWorktreePath(repo, sha, inside); err == nil ||
		!strings.Contains(err.Error(), "not git-ignored") {
		t.Fatalf("inside non-ignored root err = %v, want git-ignored error", err)
	}
	outside := filepath.Join(t.TempDir(), "wt")
	got, err = SelectReviewWorktreePath(repo, sha, outside)
	if err != nil || !strings.HasPrefix(got, resolvePath(outside)) {
		t.Fatalf("outside root = %q, %v; want under %q", got, err, outside)
	}
}

func TestBuildReviewerLaunchCommand(t *testing.T) {
	for _, tc := range []struct{ cmd, msg, want string }{
		{"opencode", "hello world", "opencode --prompt 'hello world'"},
		{"opencode --model x", "hi there", "opencode --model x --prompt 'hi there'"},
		{"opencode run", "hi there", "opencode run 'hi there'"},
		{`opencode --prompt 'old'`, "new msg", "opencode --prompt 'old' 'new msg'"},
		{"/usr/bin/opencode", "hi there", "/usr/bin/opencode --prompt 'hi there'"},
		{"my-agent --flag", "hi there", "my-agent --flag 'hi there'"},
		{"claude --model opus --effort xhigh", "hi there", "claude --model opus --effort xhigh 'hi there'"},
		{"codex -m gpt-6.2-sol -c model_reasoning_effort=high", "hi there", "codex -m gpt-6.2-sol -c model_reasoning_effort=high 'hi there'"},
		{"agent", "it's quoted", "agent 'it'\\''s quoted'"},
		{"agent", "simple", "agent simple"},
	} {
		got, err := BuildReviewerLaunchCommand(tc.cmd, tc.msg)
		if err != nil || got != tc.want {
			t.Errorf("launch(%q, %q) = %q, %v; want %q", tc.cmd, tc.msg, got, err, tc.want)
		}
	}
	if _, err := BuildReviewerLaunchCommand("   ", "msg"); err == nil {
		t.Error("empty reviewer cmd succeeded, want error")
	}
}

func TestBuildDispatchPlanDetached(t *testing.T) {
	repo, sha := cmuxTestRepo(t)
	if err := os.WriteFile(filepath.Join(repo, ".gitignore"), []byte(".worktrees/\n"), 0644); err != nil {
		t.Fatal(err)
	}
	current := cmuxTestGit(t, repo, "branch", "--show-current")
	plan, err := BuildDispatchPlan(PlanOptions{
		Repo: repo, HeadSHA: sha[:7], ReviewerCmd: "opencode",
		Issue: "42", PR: "7", Branch: current, Handoff: "HANDOFF.md",
	})
	if err != nil {
		t.Fatal(err)
	}
	if plan.ResolvedSHA != sha || plan.DispatchKind != "detached-worktree" {
		t.Fatalf("plan kind/sha = %+v", plan)
	}
	wantMsg := "/engentic-review issue 42 PR 7 branch " + current + " at commit " + sha +
		" (detached worktree). Read-only audit only; do not edit code or merge." +
		" Any review comment must cite exact reviewed commit " + sha + "." +
		" Current handoff context: HANDOFF.md"
	if plan.HandoffMessage != wantMsg {
		t.Fatalf("message = %q\nwant %q", plan.HandoffMessage, wantMsg)
	}
	if plan.Branch == nil || *plan.Branch != current || plan.Issue == nil || *plan.Issue != "42" ||
		plan.PR == nil || *plan.PR != "7" {
		t.Fatalf("refs = %+v", plan)
	}
	if plan.ReviewWorktree == nil || plan.WorktreeCommand == nil || plan.VerifiedSurface != nil {
		t.Fatalf("detached linkage = %+v", plan)
	}
	if len(plan.Command) != 8 || plan.Command[0] != "cmux" || plan.Command[1] != "new-workspace" ||
		plan.Command[3] != "review-"+sha[:7] || !strings.HasPrefix(plan.Command[7], "opencode --prompt ") {
		t.Fatalf("command = %q", plan.Command)
	}
	if plan.AuthorizesMerge {
		t.Fatal("authorizes_merge must be false")
	}
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{`"review_worktree":`, `"worktree_command":`} {
		if !strings.Contains(string(raw), key) {
			t.Errorf("plan JSON missing %s: %s", key, raw)
		}
	}
	if strings.Contains(string(raw), `"verified_surface":null`) == false {
		t.Errorf("detached plan must null verified_surface: %s", raw)
	}
}

func TestBuildDispatchPlanExistingSurface(t *testing.T) {
	repo, sha := cmuxTestRepo(t)
	plan, err := BuildDispatchPlan(PlanOptions{
		Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode",
		TargetSurface: "s1", SurfaceCwd: repo,
	})
	if err != nil {
		t.Fatal(err)
	}
	if plan.DispatchKind != "existing-surface" || plan.ReviewWorktree != nil || plan.WorktreeCommand != nil {
		t.Fatalf("surface linkage = %+v", plan)
	}
	if plan.VerifiedSurface == nil || !plan.VerifiedSurface.Clean || plan.VerifiedSurface.HeadSHA != sha {
		t.Fatalf("verified = %+v", plan.VerifiedSurface)
	}
	if strings.Contains(plan.HandoffMessage, "(detached worktree)") {
		t.Fatalf("surface message must not carry detached tag: %q", plan.HandoffMessage)
	}
	wantCmd := []string{"cmux", "agent", "message", "s1", "--from", "implementer", plan.HandoffMessage}
	if strings.Join(plan.Command, "\x00") != strings.Join(wantCmd, "\x00") {
		t.Fatalf("command = %q, want %q", plan.Command, wantCmd)
	}
	if _, err := BuildDispatchPlan(PlanOptions{
		Repo: repo, HeadSHA: sha, ReviewerCmd: "opencode", TargetSurface: "s1",
	}); err == nil || !strings.Contains(err.Error(), "--surface-cwd") {
		t.Errorf("missing surface-cwd err = %v, want --surface-cwd error", err)
	}
}

func TestRegistryNonASCIIAndAmpersandBytes(t *testing.T) {
	dir := t.TempDir()
	path := "/tmp/réview & tests/wt"
	entries := []RegistryEntry{{Path: path, HeadSHA: strings.Repeat("a", 40), CreatedAt: "2024-01-02T03:04:05Z"}}
	if err := SaveManagedWorktrees(dir, entries); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(filepath.Join(dir, RegistryFilename))
	if err != nil {
		t.Fatal(err)
	}
	s := string(raw)
	if !strings.Contains(s, `r\u00e9view & tests`) {
		t.Fatalf("registry bytes = %q, want literal \\u00e9 and &", s)
	}
	if strings.Contains(s, `\u0026`) || strings.Contains(s, "é") {
		t.Fatalf("registry bytes = %q, want escaped non-ASCII and literal &", s)
	}
	if !strings.HasPrefix(s, "[\n  {\n") || !strings.HasSuffix(s, "]\n") || strings.HasSuffix(s, "\n\n") {
		t.Fatalf("registry bytes = %q, want 2-space indent and one trailing newline", s)
	}
	loaded, err := LoadManagedWorktrees(dir)
	if err != nil || len(loaded) != 1 || loaded[0].Path != path {
		t.Fatalf("loaded = %+v, %v; want path %q", loaded, err, path)
	}
}

func TestRegistryRoundTripByteShape(t *testing.T) {
	dir := t.TempDir()
	branch, pr := "main", "7"
	entries := []RegistryEntry{{
		Path: "/tmp/wt", HeadSHA: strings.Repeat("a", 40),
		Branch: &branch, Issue: nil, PR: &pr, CreatedAt: "2024-01-02T03:04:05Z",
	}}
	if err := SaveManagedWorktrees(dir, entries); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(filepath.Join(dir, RegistryFilename))
	if err != nil {
		t.Fatal(err)
	}
	want := "[\n  {\n    \"path\": \"/tmp/wt\",\n    \"head_sha\": \"" + strings.Repeat("a", 40) +
		"\",\n    \"branch\": \"main\",\n    \"issue\": null,\n    \"pr\": \"7\",\n" +
		"    \"created_at\": \"2024-01-02T03:04:05Z\"\n  }\n]\n"
	if string(raw) != want {
		t.Fatalf("registry bytes = %q\nwant %q", raw, want)
	}
	// Windows has no observable 0600 mode (Go honors only the read-only bit;
	// files inherit the directory ACLs, see internal/fsx), so the exact-mode
	// assertion is POSIX-only.
	if runtime.GOOS != "windows" {
		if info, err := os.Stat(filepath.Join(dir, RegistryFilename)); err != nil || info.Mode().Perm() != 0600 {
			t.Fatalf("registry mode = %v, %v; want 0600", info, err)
		}
	}
	loaded, err := LoadManagedWorktrees(dir)
	if err != nil {
		t.Fatal(err)
	}
	if len(loaded) != 1 || loaded[0].Path != "/tmp/wt" || loaded[0].Issue != nil ||
		loaded[0].Branch == nil || *loaded[0].Branch != "main" {
		t.Fatalf("loaded = %+v", loaded)
	}
	if got, err := LoadManagedWorktrees(t.TempDir()); err != nil || len(got) != 0 {
		t.Fatalf("missing registry = %+v, %v; want []", got, err)
	}
	if err := os.WriteFile(filepath.Join(dir, RegistryFilename), []byte(`{"a":1}`), 0600); err != nil {
		t.Fatal(err)
	}
	if got, err := LoadManagedWorktrees(dir); err != nil || len(got) != 0 {
		t.Fatalf("non-list registry = %+v, %v; want []", got, err)
	}
}
