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
	flat := filepath.Join(plans, "PR-demo-7")
	identityTestWrite(t, filepath.Join(flat, "README.md"), content)
	run(false, "target-collision", "target-collision")
	if err := os.RemoveAll(flat); err != nil {
		t.Fatal(err)
	}
	identityTestWrite(t, filepath.Join(target, "retained"), "untouched")
	run(true, "target-exists")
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
	if err := os.Remove(filepath.Dir(target)); err != nil {
		t.Fatal(err)
	}
	run(true, "moved")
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
