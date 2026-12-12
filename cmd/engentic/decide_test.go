package main

import (
	"bytes"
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
