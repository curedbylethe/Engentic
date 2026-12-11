package audit

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/teststub"
)

func TestMain(m *testing.M) {
	switch strings.TrimSuffix(filepath.Base(os.Args[0]), ".exe") {
	case "git":
		args := os.Args[1:]
		if len(args) != 5 || args[0] != "-C" || !slices.Equal(args[2:], []string{"worktree", "list", "--porcelain"}) {
			os.Exit(1)
		}
		got, err := os.Stat(args[1])
		want, wantErr := os.Stat(os.Getenv("WANT_REPO"))
		if err != nil || wantErr != nil || !os.SameFile(got, want) {
			os.Exit(1)
		}
		fmt.Print("worktree /path has spaces\r\nHEAD abc\nbranch refs/heads/main\n\nworktree /linked\ndetached\nlocked reason with spaces")
		os.Exit(0)
	case "wok":
		switch os.Getenv("MODE") + "/" + os.Args[1] {
		case "offline/status":
			fmt.Fprint(os.Stderr, "failure\r\n")
			fmt.Print("ignored")
			os.Exit(1)
		case "offline/suggestions":
			if err := os.WriteFile(os.Getenv("UNEXPECTED"), nil, 0600); err != nil {
				panic(err)
			}
		case "blank/status":
			os.Exit(1)
		case "failed/status":
			fmt.Print("  healthy  ")
		case "failed/suggestions":
			fmt.Print("ignored")
			fmt.Fprint(os.Stderr, "  suggestions unavailable  ")
			os.Exit(1)
		case "online/status":
			fmt.Print(" healthy\r\nstable ")
		case "online/suggestions":
			fmt.Print(" act now\r\n ")
		}
		os.Exit(0)
	}
	os.Exit(m.Run())
}

func TestEnvironmentWorktrees(t *testing.T) {
	root := t.TempDir()
	repo := filepath.Join(root, "sample")
	bin := teststub.Install(t, "git")
	for _, dir := range []string{bin, repo + "/subdir", repo + "/.worktrees", repo + "/worktrees", repo + "/.claude/worktrees", repo + "/.codegraph"} {
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range []string{".git", ".worktrees/z", ".worktrees/a", ".worktrees/.hidden", "worktrees/b",
		".claude/worktrees/c", ".codegraph/codegraph.db", ".codegraph/.hidden.lock", ".codegraph/writer.pid", ".codegraph/lock.sock"} {
		if err := os.WriteFile(filepath.Join(repo, name), nil, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	alias := filepath.Join(root, "alias")
	if err := os.Symlink(repo+"/subdir", alias); err != nil {
		t.Fatal(err)
	}
	dangling := filepath.Join(root, "dangling")
	if err := os.Symlink("new-target", dangling); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", bin)
	t.Setenv("WANT_REPO", repo)

	report, err := Environment([]string{alias + "/..", dangling})
	if err != nil {
		t.Fatal(err)
	}
	data, err := json.Marshal(report)
	if err != nil {
		t.Fatal(err)
	}
	wantJSON := `{"read_only":true,"wok":{"available":false,"online":false,"status":"wok binary not found on PATH","suggestions":""},"repos":[{"repo":"sample","worktrees":[{"HEAD":"abc","branch":"refs/heads/main","worktree":"/path has spaces"},{"detached":"true","locked":"reason with spaces","worktree":"/linked"}],"extra_worktree_dirs":[{"dir":".worktrees","entries":["a","z"]},{"dir":"worktrees","entries":["b"]},{"dir":".claude/worktrees","entries":["c"]}],"codegraph_index":true,"codegraph_locks":[".hidden.lock","lock.sock","writer.pid"]},{"repo":"new-target","worktrees":[],"extra_worktree_dirs":[],"codegraph_index":false,"codegraph_locks":[]}],"upstream_process_note":"Add new agent/MCP process-role heuristics upstream in watch-out-kitty/crates/syswatch-core/src/service_role.rs."}`
	if string(data) != wantJSON {
		t.Fatalf("JSON mismatch:\ngot  %s\nwant %s", data, wantJSON)
	}
	var out bytes.Buffer
	if err := report.WriteText(&out); err != nil {
		t.Fatal(err)
	}
	wantText := `== watch-out-kitty (wok) :: online=False ==
  status  wok binary not found on PATH

== repo: sample ==
  linked worktrees                2
  worktree dir .worktrees         a, z
  worktree dir worktrees          b
  worktree dir .claude/worktrees  c
  codegraph.db present            True
  locks                           ['.hidden.lock', 'lock.sock', 'writer.pid']

== repo: new-target ==
  linked worktrees      0
  codegraph.db present  False
  locks                 none
`
	if out.String() != wantText {
		t.Fatalf("text mismatch:\ngot  %q\nwant %q", out.String(), wantText)
	}
}

func TestEnvironmentWok(t *testing.T) {
	root := t.TempDir()
	t.Setenv("PATH", teststub.Install(t, "wok"))
	t.Chdir(root)

	marker := filepath.Join(root, "unexpected")
	t.Setenv("UNEXPECTED", marker)
	for _, test := range []struct {
		mode, status, suggestions string
		online                    bool
	}{
		{mode: "offline", status: "failure"},
		{mode: "blank", status: "wok offline"},
		{mode: "failed", status: "healthy", suggestions: "suggestions unavailable", online: true},
		{mode: "online", status: "healthy\nstable", suggestions: "act now", online: true},
	} {
		t.Run(test.mode, func(t *testing.T) {
			t.Setenv("MODE", test.mode)
			report, err := Environment(nil)
			if err != nil {
				t.Fatal(err)
			}
			if !report.Wok.Available || report.Wok.Online != test.online || report.Wok.Status != test.status || report.Wok.Suggestions != test.suggestions {
				t.Fatalf("unexpected wok result: %+v", report.Wok)
			}
			if len(report.Repos) != 1 || report.Repos[0].Repo != filepath.Base(root) {
				t.Fatalf("wrong default repo: %+v", report.Repos)
			}
			var out bytes.Buffer
			if err := report.WriteText(&out); err != nil {
				t.Fatal(err)
			}
			if test.suggestions != "" && (!strings.Contains(out.String(), "  suggestions") || !strings.Contains(out.String(), test.suggestions)) {
				t.Fatalf("missing suggestions in %q", out.String())
			}
		})
	}
	if _, err := os.Stat(marker); !os.IsNotExist(err) {
		t.Fatalf("offline wok suggestions was called: %v", err)
	}
}

func TestEnvironmentNonGit(t *testing.T) {
	root := t.TempDir()
	t.Setenv("PATH", root)
	file := filepath.Join(root, "regular-file")
	for _, name := range []string{file, filepath.Join(root, ".codegraph/codegraph.db"), filepath.Join(root, ".codegraph/lock.pid")} {
		if err := os.MkdirAll(filepath.Dir(name), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(name, nil, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	report, err := Environment([]string{file, root})
	if err != nil {
		t.Fatal(err)
	}
	if len(report.Repos) != 2 || report.Repos[0].Repo != "regular-file" || !report.Repos[1].CodegraphIndex {
		t.Fatalf("unexpected repositories: %+v", report.Repos)
	}
	if len(report.Repos[1].CodegraphLocks) != 0 {
		t.Fatalf("non-Git directory includes lock names: %+v", report.Repos[1].CodegraphLocks)
	}
}
