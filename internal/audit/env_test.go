package audit

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestEnvironmentWorktrees(t *testing.T) {
	root := t.TempDir()
	repo := filepath.Join(root, "sample")
	bin := filepath.Join(root, "bin")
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
	writeEnvTestExecutable(t, bin, "git", `
[ "$1" = -C ] && [ "$2" -ef "$WANT_REPO" ] && [ "$3 $4 $5" = "worktree list --porcelain" ] || exit 1
printf 'worktree /path has spaces\r\nHEAD abc\nbranch refs/heads/main\n\nworktree /linked\ndetached\nlocked reason with spaces'
`)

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
  status: wok binary not found on PATH

== repo: sample ==
  linked worktrees: 2
  worktree dir .worktrees: a, z
  worktree dir worktrees: b
  worktree dir .claude/worktrees: c
  codegraph.db present: True; locks: ['.hidden.lock', 'lock.sock', 'writer.pid']

== repo: new-target ==
  linked worktrees: 0
  codegraph.db present: False; locks: none
`
	if out.String() != wantText {
		t.Fatalf("text mismatch:\ngot  %q\nwant %q", out.String(), wantText)
	}
}

func TestEnvironmentWok(t *testing.T) {
	root := t.TempDir()
	t.Setenv("PATH", root)
	t.Chdir(root)
	writeEnvTestExecutable(t, root, "wok", `
case "$MODE/$1" in
	offline/status) printf 'failure\r\n' >&2; printf 'ignored'; exit 1;;
	offline/suggestions) : > "$UNEXPECTED";;
	blank/status) exit 1;;
	failed/status) printf '  healthy  ';;
	failed/suggestions) printf 'ignored'; printf '  suggestions unavailable  ' >&2; exit 1;;
	online/status) printf ' healthy\r\nstable ';;
	online/suggestions) printf ' act now\r\n ';;
esac
`)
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
			if test.suggestions != "" && !strings.Contains(out.String(), "  suggestions:\n"+test.suggestions+"\n") {
				t.Fatalf("missing suggestions in %q", out.String())
			}
		})
	}
	if _, err := os.Stat(marker); !os.IsNotExist(err) {
		t.Fatalf("offline wok suggestions was called: %v", err)
	}
}

func writeEnvTestExecutable(t *testing.T, dir, name, script string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(dir, name), []byte("#!/bin/sh\n"+script), 0o700); err != nil {
		t.Fatal(err)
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
