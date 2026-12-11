package main

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"
)

func sessionCommand(t *testing.T, want int, args ...string) map[string]any {
	t.Helper()
	var stdout, stderr bytes.Buffer
	if status := run(append([]string{"session"}, args...), &stdout, &stderr); status != want {
		t.Fatalf("session %v exited %d, want %d: %s %s", args, status, want, stdout.String(), stderr.String())
	}
	var result map[string]any
	if want != 2 && stdout.Len() > 0 && !strings.Contains(stdout.String(), "Usage:") {
		if err := json.Unmarshal(stdout.Bytes(), &result); err != nil {
			t.Fatal(err)
		}
	}
	return result
}

func sessionGit(t *testing.T, args ...string) {
	t.Helper()
	output, err := exec.Command("git", args...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v: %s", args, err, output)
	}
}

func sessionIgnore(t *testing.T, rules string) {
	t.Helper()
	if err := os.WriteFile(".gitignore", []byte(rules), 0600); err != nil {
		t.Fatal(err)
	}
}

func TestSessionExtractAndApprove(t *testing.T) {
	root := t.TempDir()
	t.Chdir(root)
	sessionGit(t, "init", "-q")
	sessionIgnore(t, "/evals/staging/\n")
	input := filepath.Join(root, "events.jsonl")
	// The long record must be read in full, and its literal U+2028 is inside a JSON string.
	data := `{"text":"/alpha` + "\u2028" + `/beta PASSWORD=synthetic-secret ` + strings.Repeat("x", 80<<10) + `"}` + "\n" +
		`{"exit_code":7,"tool":"safe.run","error":"TOKEN=synthetic-error"}`
	if err := os.WriteFile(input, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	output := "evals/staging/nested/digest.json"
	sidecar := output + ".approval.json"
	sessionCommand(t, 0, "extract", input, "-o", output, "--include-excerpts")
	digest, err := os.ReadFile(output)
	if err != nil {
		t.Fatal(err)
	}
	for _, mustAppear := range []string{`"alpha"`, `"beta"`, `"safe.run"`, "<REDACTED_SECRET>"} {
		if !strings.Contains(string(digest), mustAppear) {
			t.Errorf("digest lacks %q", mustAppear)
		}
	}
	if strings.Contains(string(digest), "synthetic-") {
		t.Error("digest contains synthetic secret")
	}
	for path, mode := range map[string]os.FileMode{
		"evals/staging": 0700, "evals/staging/nested": 0700, output: 0600, sidecar: 0600,
	} {
		info, err := os.Stat(path)
		if err != nil {
			t.Fatal(err)
		}
		if runtime.GOOS == "windows" {
			// Windows exposes writability through the read-only attribute.
			if info.Mode().Perm()&0200 == 0 {
				t.Errorf("%s is read-only", path)
			}
		} else if info.Mode().Perm() != mode {
			t.Errorf("%s mode = %o, want %o", path, info.Mode().Perm(), mode)
		}
	}
	if got := sessionCommand(t, 1, "check-approval", output)["status"]; got != "unapproved" {
		t.Errorf("status = %v", got)
	}
	sessionCommand(t, 0, "approve", output)
	sessionCommand(t, 0, "check-approval", output)
	if err := os.WriteFile(output, append(digest, '\n'), 0600); err != nil {
		t.Fatal(err)
	}
	if got := sessionCommand(t, 1, "check-approval", output)["status"]; got != "stale" {
		t.Errorf("status = %v", got)
	}
	sessionCommand(t, 0, "revoke", output)
	sessionCommand(t, 1, "check-approval", output)
	sessionCommand(t, 2, "extract", input)
	sessionCommand(t, 2, "approve")
	sessionCommand(t, 1, "extract", input, "-o", "outside.json")
	sessionCommand(t, 0, input, "--output=outside.json", "--allow-outside-staging")
	defaultDigest, err := os.ReadFile("outside.json")
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(defaultDigest, []byte("excerpts\": [")) {
		t.Error("default digest contains excerpts")
	}
	if err := os.Symlink(root, "evals/staging/escape"); err != nil {
		t.Fatal(err)
	}
	sessionCommand(t, 1, "extract", input, "-o", "evals/staging/escape/refused.json")
	if err := os.Symlink(sidecar, "evals/staging/nested/refused.json"); err != nil {
		t.Fatal(err)
	}
	sessionCommand(t, 1, "extract", input, "-o", "evals/staging/nested/refused.json")
}

func TestSessionPythonManifestInterop(t *testing.T) {
	fixtureDir, err := filepath.Abs(filepath.Join("testdata", "python_session_manifest"))
	if err != nil {
		t.Fatal(err)
	}
	root := t.TempDir()
	t.Chdir(root)
	copyFixture := func(name string) {
		t.Helper()
		data, err := os.ReadFile(filepath.Join(fixtureDir, name))
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(name, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range []string{
		"unapproved.json", "unapproved.json.approval.json",
		"approved.json", "approved.json.approval.json",
	} {
		copyFixture(name)
	}

	if got := sessionCommand(t, 1, "check-approval", "unapproved.json")["status"]; got != "unapproved" {
		t.Errorf("unapproved fixture status = %v, want unapproved", got)
	}
	sessionCommand(t, 0, "approve", "unapproved.json")
	if got := sessionCommand(t, 0, "check-approval", "unapproved.json")["status"]; got != "approved" {
		t.Errorf("after approve status = %v, want approved", got)
	}

	if got := sessionCommand(t, 0, "check-approval", "approved.json")["status"]; got != "approved" {
		t.Errorf("approved fixture status = %v, want approved", got)
	}
	sessionCommand(t, 0, "revoke", "approved.json")
	if got := sessionCommand(t, 1, "check-approval", "approved.json")["status"]; got != "unapproved" {
		t.Errorf("after revoke status = %v, want unapproved", got)
	}

	// Tampered digest bytes must fail approval check even with a valid Python sidecar.
	copyFixture("approved.json.approval.json")
	sessionCommand(t, 0, "check-approval", "approved.json")
	orig, err := os.ReadFile("approved.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile("approved.json", append(orig, ' '), 0600); err != nil {
		t.Fatal(err)
	}
	if got := sessionCommand(t, 1, "check-approval", "approved.json")["status"]; got != "stale" {
		t.Errorf("tampered digest status = %v, want stale", got)
	}
}

func TestSessionExtractArgparseCompatibility(t *testing.T) {
	t.Chdir(t.TempDir())
	args := []string{"extract", "input.jsonl", "--allow-outside-staging", "-o", "out.json"}
	for _, value := range []string{"1_0", "٤٠", "9223372036854775808"} {
		sessionCommand(t, 0, append(slices.Clone(args), "--max-snippets", value)...)
	}
	sessionCommand(t, 2, append(slices.Clone(args), "second.jsonl")...)
	sessionCommand(t, 2, append(slices.Clone(args), "--max-snippets", "1__0")...)
	sessionCommand(t, 2, append(slices.Clone(args), "--max-snippets", "invalid", "--help")...)
	sessionCommand(t, 2, append(slices.Clone(args), "--max-snippets", strings.Repeat("9", 4301))...)
	sessionCommand(t, 0, append(slices.Clone(args), "--help", "--max-snippets", "invalid")...)
	sessionCommand(t, 0, append(slices.Clone(args), "-x", "--help")...)
	sessionCommand(t, 2, append(slices.Clone(args), "-h=foo", "--help")...)
	sessionCommand(t, 0, append(slices.Clone(args), "-hh")...)
	sessionCommand(t, 0, "-hh")
	sessionCommand(t, 2, "-h=foo")
	sessionCommand(t, 0, "approve", "-x", "--help")
}

func TestSessionStagingMustBeGitIgnored(t *testing.T) {
	const digest = "evals/staging/digest.json"
	const manifest = digest + ".approval.json"
	const ignored = "/evals/staging/\n"

	for _, test := range []struct {
		name, rules, tracked       string
		repo, missingGit, override bool
	}{
		{name: "unignored", repo: true},
		{name: "unignored with outside flag", repo: true, override: true},
		{name: "digest only", repo: true, rules: "/" + digest + "\n"},
		{name: "sidecar only", repo: true, rules: "/" + manifest + "\n"},
		{name: "tracked digest", repo: true, rules: ignored, tracked: digest},
		{name: "tracked sidecar", repo: true, rules: ignored, tracked: manifest},
		{name: "no repository"},
		{name: "no Git", repo: true, rules: ignored, missingGit: true},
	} {
		t.Run(test.name, func(t *testing.T) {
			root := t.TempDir()
			t.Chdir(root)
			t.Setenv("GIT_CONFIG_GLOBAL", os.DevNull)
			t.Setenv("GIT_CONFIG_NOSYSTEM", "1")
			t.Setenv("GIT_CEILING_DIRECTORIES", filepath.Dir(root))
			if test.repo {
				sessionGit(t, "init", "-q")
				sessionIgnore(t, test.rules)
			}
			if test.tracked != "" {
				if err := os.MkdirAll(filepath.Dir(test.tracked), 0700); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(test.tracked, []byte("before"), 0600); err != nil {
					t.Fatal(err)
				}
				sessionGit(t, "add", "-f", "--", test.tracked)
			}
			if test.missingGit {
				t.Setenv("PATH", t.TempDir())
			}
			if err := os.WriteFile("input.jsonl", []byte(`{"text":"/alpha"}`), 0600); err != nil {
				t.Fatal(err)
			}
			args := []string{"extract", "input.jsonl", "--include-excerpts", "-o", digest}
			if test.override {
				args = append(args, "--allow-outside-staging")
			}
			sessionCommand(t, 1, args...)
			for _, path := range []string{digest, manifest} {
				data, err := os.ReadFile(path)
				if path == test.tracked {
					if err != nil || string(data) != "before" {
						t.Errorf("tracked file changed: %s", path)
					}
				} else if !os.IsNotExist(err) {
					t.Errorf("expected no file at %s, got %v", path, err)
				}
			}
		})
	}
}
