package workflow

import (
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"
)

func identityTestGit(t *testing.T, args ...string) {
	t.Helper()
	if out, err := exec.Command("git", args...).CombinedOutput(); err != nil {
		t.Fatalf("git %v: %v: %s", args, err, out)
	}
}

func identityTestRepo(t *testing.T) string {
	t.Helper()
	repo := filepath.Join(t.TempDir(), "Checkout")
	identityTestGit(t, "init", "-q", repo)
	identityTestGit(t, "-C", repo, "-c", "user.name=Tester", "-c", "user.email=t@example.invalid",
		"commit", "--allow-empty", "-qm", "root")
	return repo
}

func identityTestWrite(t *testing.T, path, text string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(text), 0640); err != nil {
		t.Fatal(err)
	}
}

func TestResolvePlanIdentity(t *testing.T) {
	repo, plans := identityTestRepo(t), t.TempDir()
	identityTestWrite(t, filepath.Join(repo, ".agents", "workflow.md"),
		"## Unrelated\nRepo-ID: invalid\n## Identity\n\n- Repo-ID: "+strings.Repeat("a", 40)+"\n## Other\nRepo-ID: invalid\n")
	for _, tc := range []struct {
		remote, issue, canonicalID, header, number string
		matchesRemote                              bool
	}{
		{"git@github.com:Owner/Repo.GIT", "#007", "github.com/owner/repo", "owner/repo#7", "7", true},
		{"ssh://git@Github.com:22/Owner/Repo.git", "Owner/Repo#7", "github.com/owner/repo", "owner/repo#7", "7", true},
		{"git://Forge.test:09418/Team/Core/Repo.git", "Team/Core/Repo#8", "forge.test/team/core/repo", "team/core/repo#8", "8", true},
		{"http://forge.test:3000/team/core/repo", "https://forge.test:3000/Team/Core/Repo/-/MERGE_REQUESTS/0009?view=full#notes", "forge.test_3000/team/core/repo", "team/core/repo#9", "9", true},
		{"git@github.com:Owner/Repo.git", "https://github.com/Fork/Repo/pull/99999999999999999999", "github.com/fork/repo", "fork/repo#99999999999999999999", "99999999999999999999", false},
	} {
		t.Run(tc.remote+" "+tc.issue, func(t *testing.T) {
			got, err := ResolvePlan(plans, repo, &tc.remote, tc.issue, "", "plan", "", false, false)
			if err != nil {
				t.Fatal(err)
			}
			identity := got["identity"].(map[string]any)
			wantPath := filepath.Join(plans, "checkout-aaaaaaaaaaaa", "issue-"+tc.number)
			if got["path"] != wantPath || got["canonical_path"] != wantPath || got["issue_header"] != tc.header ||
				got["matches_remote"] != tc.matchesRemote || identity["canonical_id"] != tc.canonicalID ||
				identity["root12"] != "aaaaaaaaaaaa" || identity["repo_id"] != strings.Repeat("a", 40) ||
				identity["source"] != "pinned" {
				t.Fatalf("unexpected result: %#v", got)
			}
		})
	}
	for _, issue := range []string{"#0", "owner/%2f#1", "https://github.com/o/r/pull/%31", "https://github.com/o/../r/issues/1", "owner/\u0130#1"} {
		if got, err := ResolvePlan(plans, repo, nil, issue, "", "plan", "", false, false); err == nil {
			t.Errorf("accepted %q: %#v", issue, got)
		}
	}
	for _, remote := range []string{"https://\u0130.test/team/repo", "https://forge.test/team/\u0130"} {
		if got, err := ResolvePlan(plans, repo, &remote, "#1", "", "plan", "", false, false); err == nil {
			t.Errorf("accepted %q: %#v", remote, got)
		}
	}

}

func TestResolvePlanLegacyBranch(t *testing.T) {
	repo, plans := identityTestRepo(t), t.TempDir()
	remote := "https://github.com/team/demo"
	identityTestGit(t, "-C", repo, "remote", "add", "origin", remote)
	legacy := filepath.Join(plans, "github.com", "team", "demo", "PR-7")
	identityTestWrite(t, filepath.Join(legacy, "README.md"), "Repo: "+remote+"\nIssue: #7\n")
	identityTestWrite(t, filepath.Join(legacy, "BRANCH"), "fix/demo\n")
	snapshot := func() []string {
		var paths []string
		if err := filepath.Walk(plans, func(path string, _ os.FileInfo, err error) error { paths = append(paths, path); return err }); err != nil {
			t.Fatal(err)
		}
		return paths
	}
	before := snapshot()
	if got, err := ResolvePlan(plans, repo, &remote, "#7", "", "plan", "", false, false); err != nil || got["source"] != "legacy-namespaced" || got["path"] != legacy || !reflect.DeepEqual(before, snapshot()) {
		t.Fatalf("legacy discovery: %v %v", got, err)
	}
	result, err := ResolvePlan(plans, repo, nil, "", "fix/demo", "plan", "", false, false)
	if err != nil || result["path"] != legacy || result["source"] != "legacy-namespaced" {
		t.Fatalf("branch lookup = %#v, %v", result, err)
	}
	result, err = ResolvePlan(plans, repo, &remote, "#7", "", "plan", "", false, true)
	if err != nil || result["path"] == legacy || result["source"] != "canonical" {
		t.Fatalf("canonical lookup = %#v, %v", result, err)
	}
}

func TestMigratePlansCreateOnly(t *testing.T) {
	repo, plans := identityTestRepo(t), t.TempDir()
	remote := "git@github.com:team/demo"
	legacy := filepath.Join(plans, "github.com", "team", "demo", "PR-7")
	metadata := filepath.Join(legacy, "README.md")
	content := "Repo: " + remote + "\nIssue: #7\n"
	identityTestWrite(t, metadata, content)
	run := func(apply bool, actions ...string) []map[string]any {
		t.Helper()
		got, err := MigratePlans(plans, repo, &remote, apply)
		if err != nil {
			t.Fatal(err)
		}
		var actual []string
		for _, item := range got {
			actual = append(actual, item["action"].(string))
		}
		if !reflect.DeepEqual(actual, actions) {
			t.Fatalf("migration actions = %v, want %v", actual, actions)
		}
		return got
	}
	target := run(false, "move")[0]["to"].(string)
	if !identityDir(legacy) {
		t.Fatal("preview removed source")
	}
	flat := filepath.Join(plans, "PR-demo-7")
	identityTestWrite(t, filepath.Join(flat, "README.md"), content)
	run(false, "target-collision", "target-collision")
	if err := os.RemoveAll(flat); err != nil {
		t.Fatal(err)
	}
	identityTestWrite(t, filepath.Join(target, "retained"), "untouched")
	run(true, "target-exists")
	if !identityDir(legacy) {
		t.Fatal("collision removed source")
	}
	if err := os.RemoveAll(target); err != nil {
		t.Fatal(err)
	}
	outside := t.TempDir()
	if err := os.Remove(filepath.Dir(target)); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Dir(target)); err != nil {
		t.Fatal(err)
	}
	run(true, "symlink-refused")
	if entries, err := os.ReadDir(outside); err != nil || len(entries) != 0 || !identityDir(legacy) {
		t.Fatalf("unsafe migration: %v %v", entries, err)
	}
	if err := os.Remove(filepath.Dir(target)); err != nil {
		t.Fatal(err)
	}
	identityTestWrite(t, filepath.Join(legacy, "BRANCH"), "fix/demo\n")
	if got := run(true, "moved")[0]["to"]; got != target {
		t.Fatal(got)
	}
	fork := "git@github.com:fork/demo.git"
	for _, tc := range []struct {
		issue, branch string
		origin        *string
	}{
		{"#7", "", &remote}, {"", "fix/demo", nil},
	} {
		if got, err := ResolvePlan(plans, repo, tc.origin, tc.issue, tc.branch, "plan", "", false, false); err != nil || got["path"] != target {
			t.Fatalf("%v %v", got, err)
		}
		if _, err := ResolvePlan(plans, repo, &fork, tc.issue, tc.branch, "plan", "", false, false); err == nil || !strings.Contains(err.Error(), "--slug") {
			t.Errorf("fork %v: %v", tc, err)
		}
	}
	moved := filepath.Join(target, "README.md")
	data, err := os.ReadFile(moved)
	if err != nil || !strings.HasPrefix(string(data), "Repo-ID: ") || !strings.HasSuffix(string(data), "\n"+content) {
		t.Fatalf("moved metadata = %q, %v", data, err)
	}
	info, err := os.Stat(moved)
	if err != nil {
		t.Fatal(err)
	}
	wantMode := os.FileMode(0640)
	if runtime.GOOS == "windows" {
		wantMode = 0666
	}
	if info.Mode().Perm() != wantMode {
		t.Fatalf("moved permissions = %o, want %o", info.Mode().Perm(), wantMode)
	}
	if _, err := os.Lstat(legacy); !os.IsNotExist(err) {
		t.Fatalf("legacy directory still exists: %v", err)
	}
	run(true)
}

func TestPlanPathKeepsRootAnchor(t *testing.T) {
	for _, tc := range []struct{ root, path string }{
		{"/", "/repo/issue-1"},
		{"//", "//repo/issue-1"},
		{"///", "/repo/issue-1"},
		{".", "repo/issue-1"},
		{"./../plans", "../plans/repo/issue-1"},
	} {
		if runtime.GOOS == "windows" && strings.HasPrefix(tc.root, "//") {
			continue // A double slash denotes a UNC path on Windows.
		}
		got := joinPlanPath(tc.root, "repo", "issue-1")
		if got != filepath.FromSlash(tc.path) || planParent(planParent(got)) != joinPlanPath(tc.root) {
			t.Errorf("path rooted at %q = %q, want %q", tc.root, got, tc.path)
		}
	}
}

func TestWindowsPlanPathKeepsVolume(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("Windows path syntax")
	}
	for _, root := range []string{`C:\`, `\\server\share\`, `\\server\share`} {
		got := joinPlanPath(root, "plans", "issue-1")
		if want := filepath.Join(root, "plans", "issue-1"); got != want {
			t.Errorf("joinPlanPath(%q) = %q, want %q", root, got, want)
		}
		if parent := planParent(planParent(got)); parent != joinPlanPath(root) {
			t.Errorf("root of %q = %q, want %q", got, parent, joinPlanPath(root))
		}
	}
}

func TestRootIdentityAndPin(t *testing.T) {
	t.Parallel()
	repo := t.TempDir()
	identityTestGit(t, "init", "-q", repo)
	overlay := filepath.Join(repo, ".agents", "workflow.md")
	checkInvalid := func() {
		t.Helper()
		if _, err := readGitIdentity(repo); err == nil || !strings.Contains(err.Error(), "Repo-ID") {
			t.Fatalf("expected Repo-ID error, got %v", err)
		}
	}
	checkPin := func() {
		t.Helper()
		pin := strings.Repeat("a", 40)
		identityTestWrite(t, overlay, "## Identity\n- Repo-ID: "+pin+"\n")
		if id, err := readGitIdentity(repo); err != nil || id.id != pin {
			t.Fatalf("identity = %v, %v", id, err)
		}
	}
	checkInvalid()
	checkPin()
	if err := os.Remove(overlay); err != nil {
		t.Fatal(err)
	}
	identityTestGit(t, "-C", repo, "-c", "user.name=Tester", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "root")
	if id, err := readGitIdentity(repo); err != nil || len(id.id) != 40 || id.source != "git" {
		t.Fatalf("identity = %v, %v", id, err)
	}
	checkPin()
	identityTestWrite(t, overlay, "## Identity\n- Repo-ID: invalid\n")
	checkInvalid()
}

func TestPlanNamespaceRepositoryName(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	id, err := readGitIdentity(repo)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(plans, id.name+"-tools-bbbbbbbbbbbb"), 0755); err != nil {
		t.Fatal(err)
	}
	check := func(name string) {
		t.Helper()
		got, err := ResolvePlan(plans, repo, nil, "#1", "", "plan", "", false, false)
		if err != nil || filepath.Dir(got["path"].(string)) != filepath.Join(plans, name+"-"+id.root12()) {
			t.Fatalf("plan = %v, %v", got, err)
		}
	}
	check(id.name)
	if err := os.Mkdir(filepath.Join(plans, "oldname-"+id.root12()), 0755); err != nil {
		t.Fatal(err)
	}
	check("oldname")
}

func TestPlanReferences(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	id, err := readGitIdentity(repo)
	if err != nil {
		t.Fatal(err)
	}
	namespace := filepath.Join(plans, id.name+"-"+id.root12())
	const remote = "git@github.com:curedbylethe/cmux.git"
	const fork = "https://github.com/another-owner/cmux/issues/42"
	const custom = "https://git.corp.example:3000/team/sub/cmux.git"
	for _, tc := range []struct {
		origin, issue, number, canonical string
		match                            any
	}{
		{remote, "#42", "42", "github.com/curedbylethe/cmux", true},
		{"https://github.com/CuredByLethe/cmux/", "#42", "42", "github.com/curedbylethe/cmux", true},
		{"ssh://git@github.com:22/curedbylethe/cmux.git", "#42", "42", "github.com/curedbylethe/cmux", true},
		{"https://github.com/another-owner/cmux.git", "#42", "42", "github.com/another-owner/cmux", true},
		{"https://github.com/CuredByLethe/cmux.git", "curedbylethe/cmux#42", "42", "github.com/curedbylethe/cmux", true},
		{remote, "another-owner/cmux#42", "42", "github.com/another-owner/cmux", false},
		{remote, fork, "42", "github.com/another-owner/cmux", false},
		{"", fork, "42", "github.com/another-owner/cmux", nil},
		{custom, "https://git.corp.example:3000/team/sub/cmux/issues/7", "7", "git.corp.example_3000/team/sub/cmux", true},
		{"https://git.corp.example:3000/other/app.git", "team/sub/cmux#7", "7", "git.corp.example_3000/team/sub/cmux", false},
		{"", "https://git.corp.example:3000/team/sub/cmux/pull/9", "9", "git.corp.example_3000/team/sub/cmux", nil},
	} {
		var origin *string
		if tc.origin != "" {
			origin = &tc.origin
		}
		got, err := ResolvePlan(plans, repo, origin, tc.issue, "", "plan", "", false, false)
		_, owner, _ := strings.Cut(tc.canonical, "/")
		if err != nil || got["path"] != filepath.Join(namespace, "issue-"+tc.number) || got["matches_remote"] != tc.match ||
			got["identity"].(map[string]any)["canonical_id"] != tc.canonical || got["issue_header"] != owner+"#"+tc.number {
			t.Errorf("%+v: %v, %v", tc, got, err)
		}
	}
	if _, err := ResolvePlan(plans, repo, nil, "another-owner/cmux#42", "", "plan", "", false, false); err == nil {
		t.Error("accepted qualified issue without forge")
	}
	if got, err := ResolvePlan(plans, repo, nil, "CUR-42", "", "plan", "", false, false); err != nil || got["path"] != filepath.Join(plans, "PR-CUR-42") {
		t.Fatalf("%v %v", got, err)
	}
	if got, err := ResolvePlan(plans, repo, new(remote), "", "", "fastlane", "fix-parser", false, false); err != nil || got["path"] != filepath.Join(namespace, "FASTLANE", "fix-parser.md") {
		t.Fatalf("%v %v", got, err)
	}
}

func TestResearchReportPath(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	id, err := readGitIdentity(repo)
	if err != nil {
		t.Fatal(err)
	}
	remote := "git@github.com:curedbylethe/cmux.git"
	identityTestWrite(t, filepath.Join(plans, "FASTLANE", "cmux-retry-policy.md"), "Repo: "+remote+"\n")
	want := filepath.Join(plans, id.name+"-"+id.root12(), "RESEARCH", "retry-policy.md")
	got, err := ResolvePlan(plans, repo, &remote, "", "", "research", "retry-policy", false, false)
	if err != nil || got["path"] != want || got["canonical_path"] != want || got["kind"] != "forge-research" || got["lane"] != "research" || got["source"] != "canonical" || got["identity"].(map[string]any)["canonical_id"] != "github.com/curedbylethe/cmux" {
		t.Fatalf("%v %v", got, err)
	}
	if _, err := os.Stat(filepath.Dir(want)); !os.IsNotExist(err) {
		t.Fatalf("created directory: %v", err)
	}
	for _, tc := range []struct{ origin, lane, slug string }{
		{remote, "research", "../x"}, {remote, "research", "Retry-policy"}, {remote, "research", ""}, {"not-a-remote", "research", "retry-policy"}, {remote, "fastlane", "../escape"},
	} {
		if _, err := ResolvePlan(plans, repo, &tc.origin, "", "", tc.lane, tc.slug, false, false); err == nil {
			t.Errorf("accepted %+v", tc)
		}
	}
	for _, issue := range []string{"#42", "CUR-42"} {
		_, err := ResolvePlan(plans, repo, &remote, issue, "", "research", "retry-policy", false, false)
		if err == nil || !strings.Contains(err.Error(), "Standalone research uses --lane research --slug") || !strings.Contains(err.Error(), "issue-<N>/RESEARCH.md") {
			t.Errorf("%s: %v", issue, err)
		}
	}
}

func TestInvalidPlanInputs(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	remote := "git@github.com:curedbylethe/cmux.git"

	for _, bad := range []string{
		"",
		"not-a-remote",
		"https://github.com/onlyowner",
		"https://github.com/../evil/repo.git",
		"git@github.com:owner/../../etc.git",
		"ftp://github.com/owner/repo.git",
		"https://github.com/owner/repo\nnewline.git",
	} {
		if _, err := ResolvePlan(plans, repo, &bad, "#1", "", "plan", "", false, false); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
	for _, bad := range []string{
		"../evil/repo#42",
		"owner/../evil#42",
		"singleword#42",
		"/owner/repo#42",
		"owner//repo#42",
		"owner/repo#0",
		"owner/repo#abc",
		"ftp://github.com/o/r/issues/42",
		"not-a-url/issues/42",
		"https://github.com/../evil/repo/issues/42",
		"https://github.com/onlyowner/issues/42",
		"https://github.com/o/r/issues/42/extra",
		"https://evil..host/o/r/issues/42",
	} {
		if _, err := ResolvePlan(plans, repo, &remote, bad, "", "plan", "", false, false); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}

func TestIdentityURLCorpus(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	for _, tc := range []struct {
		remote, issue string
		valid         bool
	}{
		{"git@github.com:Owner/Repo.git", "#3", true},
		{"https://GITHUB.COM:443/OWNER/REPO.git", "OWNER/REPO#0003", true},
		{"ssh://git@git.example:2222/owner/team/repo.git", "owner/team/repo#3", true},
		{"git@git.example:owner/team/repo.git", "https://git.example/owner/team/repo/issues/3", true},
		{"https://git.example/owner/team/repo", "https://git.example/owner/team/repo/-/issues/3", true},
		{"https://git.example/Owner/Repo", "https://git.example/other/repo/issues/3", true},
		{"https://github.com/o/r?param=yes#fragment", "#3", true},
		{"https://github.com/o/r%2Egit", "#3", false},
		{"git@github.com:o/../r.git", "#3", false},
		{"https://[::1]:80/o/r", "#3", false},
		{"https://user[foo@github.com/o/r", "#3", false},
		{"https://user／foo@github.com/o/r", "#3", false},
		{"https://user℀foo@github.com/o/r", "#3", false},
		{"https://user%2Ffoo@github.com/o/r", "#3", true},
		{"https://github.com/o/r", "https://user]foo@github.com/o/r/issues/3", false},
		{"https://github.com/o/r", "https://user＠foo@github.com/o/r/issues/3", false},
		{"ssh://git@git.example/o/r.git", "https://git.example/o/r/issues/3?query=yes#comment", true},
		{"https://github.com/o/r", "https://api.github.com/repos/o/r/issues/3", true},
		{"https://github.com/o/r", "https://github.com/o/r/pull/3", true},
		{"https://github.com/o/r", "CUR-42", true},
	} {
		if _, err := ResolvePlan(plans, repo, &tc.remote, tc.issue, "", "plan", "", false, false); (err == nil) != tc.valid {
			t.Errorf("%+v: %v", tc, err)
		}
	}
}

func TestLegacyFlatPlan(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	id, err := readGitIdentity(repo)
	if err != nil {
		t.Fatal(err)
	}
	remote := "git@github.com:curedbylethe/cmux.git"
	legacy := filepath.Join(plans, "PR-cmux-42")
	readme := filepath.Join(legacy, "README.md")
	const header = "Repo: https://github.com/curedbylethe/cmux.git\nIssue: "
	identityTestWrite(t, readme, header+"#42\n")
	got, err := ResolvePlan(plans, repo, &remote, "#42", "", "plan", "", false, false)
	if err != nil || got["source"] != "legacy" || got["path"] != legacy || got["canonical_path"] != filepath.Join(plans, id.name+"-"+id.root12(), "issue-42") {
		t.Fatalf("%v %v", got, err)
	}
	fork := "git@github.com:other-owner/cmux.git"
	if _, err := ResolvePlan(plans, repo, &fork, "#42", "", "plan", "", false, false); err == nil {
		t.Error("accepted foreign fork")
	}
	identityTestWrite(t, filepath.Join(legacy, "BRANCH"), "fix/demo\n")
	if got, err := ResolvePlan(plans, repo, &remote, "", "fix/demo", "plan", "", false, false); err != nil || got["path"] != legacy {
		t.Fatalf("%v %v", got, err)
	}
	identityTestWrite(t, readme, header+"another-owner/cmux#42\n")
	if _, err := ResolvePlan(plans, repo, &remote, "#42", "", "plan", "", false, false); err == nil {
		t.Error("accepted foreign issue")
	}
	identityTestWrite(t, readme, header+"#42\n")
	other := filepath.Join(plans, "github.com", "curedbylethe", "cmux", "PR-42")
	identityTestWrite(t, filepath.Join(other, "README.md"), "Repo: "+remote+"\nIssue: #42\n")
	identityTestWrite(t, filepath.Join(other, "BRANCH"), "fix/demo\n")
	if _, err := ResolvePlan(plans, repo, &remote, "", "fix/demo", "plan", "", false, false); err == nil {
		t.Error("accepted ambiguous branch")
	}
}

func TestReadPlanBranchMatchesGit(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "BRANCH")
	for _, name := range []string{
		"fix/login", "release/1.0+x", "user@host", "fix/café", "fix./login", "fix/\ufefflogin",
		"@", "head", "fix/HEAD", "fix/.hidden", "-fix", "fix/-login", "fix..login",
		"fix.lock", "fix.lock/login", "fix.LOCK", "fix@{login", "@{-1}", "HEAD",
		"fix//login", "/fix", "fix.", "fix/", "fix login", "fix:login",
		"fix\x1blogin", "fix\x7flogin", "fix\\login", "fix~login", "fix^login",
		"fix?login", "fix*login", "fix[login",
	} {
		t.Run(name, func(t *testing.T) {
			cmd := exec.Command("git", "check-ref-format", "--branch", name)
			cmd.Dir = dir
			output, err := cmd.CombinedOutput()
			if err != nil {
				if exit, ok := err.(*exec.ExitError); !ok || exit.ExitCode() != 128 {
					t.Fatalf("check-ref-format: %v: %s", err, output)
				}
			}
			gitAccepts := err == nil
			identityTestWrite(t, path, name)
			got, err := readPlanBranch(path)
			if (err == nil) != gitAccepts || gitAccepts && got != name {
				t.Fatalf("Git accepts %q: %t; reader returned %q, %v", name, gitAccepts, got, err)
			}
		})
	}
}

func TestBranchSkipsForeignLegacyPlans(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	remote := "git@github.com:o/r.git"
	wrongID := "\nRepo-ID: " + strings.Repeat("b", 40)
	for name, metadata := range map[string]string{
		"PR-other-4": "Repo: none", "PR-CUR-42": "Repo: none",
		"PR-r-5":    "Repo: git@github.com:other/r.git" + wrongID,
		"PR-CUR-43": "Repo: " + remote + wrongID, "PR-r-6": "Repo: " + remote,
	} {
		identityTestWrite(t, filepath.Join(plans, name, "README.md"), metadata+"\n")
		identityTestWrite(t, filepath.Join(plans, name, "BRANCH"), "fix/demo\n")
	}
	if got, err := ResolvePlan(plans, repo, &remote, "", "fix/demo", "plan", "", false, false); err != nil || got["path"] != filepath.Join(plans, "PR-r-6") {
		t.Fatalf("%v %v", got, err)
	}
}

func TestMigratePlansSkipsReportsAndForeignItems(t *testing.T) {
	t.Parallel()
	repo, plans := identityTestRepo(t), t.TempDir()
	remote := "git@github.com:o/r.git"
	old := filepath.Join(plans, "github.com", "o", "r")
	lane := filepath.Join(old, "FASTLANE")
	review := filepath.Join(lane, "REVIEW-abcdef0.md")
	gaps := filepath.Join(lane, "GAPS.md")
	content := "---\nhead: abcdef0\n---\n\n# Review\nRepo: " + remote + "\n"
	identityTestWrite(t, review, content)
	identityTestWrite(t, gaps, "# Gaps\n")
	note := filepath.Join(lane, "refactor.md")
	identityTestWrite(t, note, "Repo: "+remote+"\nSource: refactor\n")
	for _, apply := range []bool{false, true} {
		items, err := MigratePlans(plans, repo, &remote, apply)
		if err != nil || len(items) != 1 || items[0]["from"] != note || apply && items[0]["action"] != "moved" {
			t.Fatalf("%v %v", items, err)
		}
		for path, want := range map[string]string{review: content, gaps: "# Gaps\n"} {
			if got, err := os.ReadFile(path); err != nil || string(got) != want {
				t.Fatalf("%s: %q %v", path, got, err)
			}
		}
	}
	foreignPlan := filepath.Join(plans, "PR-r-3")
	foreignNote := filepath.Join(plans, "FASTLANE", "r-3.md")
	for path, owner := range map[string]string{
		filepath.Join(old, "PR-3", "README.md"): "o", filepath.Join(lane, "PR-3.md"): "o",
		filepath.Join(foreignPlan, "README.md"): "other", foreignNote: "other",
	} {
		identityTestWrite(t, path, "Repo: git@github.com:"+owner+"/r.git\nIssue: #3\n")
	}
	for _, apply := range []bool{false, true} {
		items, err := MigratePlans(plans, repo, &remote, apply)
		want := "move"
		if apply {
			want = "moved"
		}
		if err != nil || len(items) != 2 || items[0]["action"] != want || items[1]["action"] != want {
			t.Fatalf("%v %v", items, err)
		}
	}
	if !identityDir(foreignPlan) || !identityFile(foreignNote) {
		t.Error("foreign items removed")
	}
	if items, err := MigratePlans(plans, repo, &remote, true); err != nil || len(items) != 0 {
		t.Fatalf("%v %v", items, err)
	}
}
