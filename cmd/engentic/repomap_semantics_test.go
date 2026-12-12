package main

import (
	"bytes"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestRepoMapMissingPrerequisites(t *testing.T) {
	t.Chdir(t.TempDir())
	tools := t.TempDir()
	t.Setenv("PATH", tools)
	missing := func(want string) {
		t.Helper()
		var stderr bytes.Buffer
		if status := runRepoMap(nil, io.Discard, &stderr); status != 1 || !strings.Contains(stderr.String(), want) {
			t.Fatalf("repo-map = %d %q, want 1 and %q", status, stderr.String(), want)
		}
	}
	missing("codegraph init")
	if err := os.Mkdir(".codegraph", 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(".codegraph", "codegraph.db"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	missing("Install sqlite3")
	// The prerequisite checks only look up sqlite3. No query should run.
	name := "sqlite3"
	if runtime.GOOS == "windows" {
		name += ".exe"
	}
	if err := os.WriteFile(filepath.Join(tools, name), nil, 0700); err != nil {
		t.Fatal(err)
	}
	missing("Install CodeGraph")
}
