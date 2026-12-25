package main

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
)

func TestLegacyHookBinaryUpgrade(t *testing.T) {
	root := t.TempDir()
	binary := filepath.Join(root, "engentic")
	if runtime.GOOS == "windows" {
		binary += ".exe"
	}
	build := exec.Command("go", "build", "-o", binary, ".")
	if out, err := build.CombinedOutput(); err != nil {
		t.Fatalf("build candidate CLI: %v\n%s", err, out)
	}

	for _, version := range []string{"v0.7.1", "v0.7.2"} {
		t.Run(version, func(t *testing.T) {
			home := t.TempDir()
			for key, value := range map[string]string{
				"HOME": home, "USERPROFILE": home, "XDG_CONFIG_HOME": filepath.Join(home, ".config"),
				"CLAUDE_CONFIG_DIR": filepath.Join(home, ".claude"), "CODEX_HOME": filepath.Join(home, ".codex"),
				"OPENCODE_CONFIG_DIR": filepath.Join(home, ".config", "opencode"), "OPENCODE_CONFIG_DIR_V2": "",
				"PATH": root + string(os.PathListSeparator) + os.Getenv("PATH"),
			} {
				t.Setenv(key, value)
			}
			claudeFixture := "claude-posix.json"
			if runtime.GOOS == "windows" {
				claudeFixture = "claude-windows.json"
			}
			fixtures := map[string]string{
				".claude/settings.json": claudeFixture,
				".codex/hooks.json":     "codex.json",
				".config/opencode/plugins/engentic-one-way-door-guard.ts": "opencode-" + version + ".ts",
			}
			if runtime.GOOS != "windows" {
				fixtures[".agents/engentic/hooks/one-way-door-guard.sh"] = "guard-posix.sh"
			}
			original := make(map[string][]byte, len(fixtures))
			for rel, fixture := range fixtures {
				data, err := os.ReadFile(filepath.Join("..", "..", "tests", "testdata", "legacy-hooks", fixture))
				if err != nil {
					t.Fatal(err)
				}
				path := filepath.Join(home, rel)
				if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(path, data, 0755); err != nil {
					t.Fatal(err)
				}
				original[path] = data
			}

			// Only the binary on PATH is new. No install or repair runs before
			// the historical commands and doctor see these on-disk files.
			run := func(cmd *exec.Cmd) []byte {
				t.Helper()
				var stderr bytes.Buffer
				cmd.Stderr = &stderr
				out, err := cmd.Output()
				if err != nil || stderr.Len() != 0 {
					t.Fatalf("%v: %v; stdout=%s; stderr=%s", cmd.Args, err, out, &stderr)
				}
				return out
			}
			for _, harness := range []string{"claude-code", "codex"} {
				var cmd *exec.Cmd
				if runtime.GOOS == "windows" {
					args := []string{"hook", "one-way-door"}
					if harness == "codex" {
						args = append(args, "--decision", "deny")
					}
					cmd = exec.Command(binary, args...)
				} else {
					// These are the literal shipped command strings.
					command := "$HOME/.agents/engentic/hooks/one-way-door-guard.sh"
					if harness == "codex" {
						command += " --decision deny"
					}
					cmd = exec.Command("bash", "-c", command)
				}
				// Check the writer directly. exec.Cmd can suppress a broken
				// stdin pipe error even though an older hook runner reports it.
				input, err := cmd.StdinPipe()
				if err != nil {
					t.Fatal(err)
				}
				var stdout, stderr bytes.Buffer
				cmd.Stdout, cmd.Stderr = &stdout, &stderr
				if err := cmd.Start(); err != nil {
					t.Fatal(err)
				}
				payload := `{"tool_name":"Write","tool_input":{"file_path":"sample.txt","content":"` +
					strings.Repeat("x", 2<<20) + `"}}`
				_, writeErr := io.WriteString(input, payload)
				closeErr := input.Close()
				waitErr := cmd.Wait()
				if writeErr != nil || closeErr != nil || waitErr != nil || stderr.Len() != 0 {
					t.Fatalf("%s: write=%v close=%v wait=%v stderr=%s", harness, writeErr, closeErr, waitErr, &stderr)
				}
				var reply map[string]string
				out := stdout.Bytes()
				if err := json.Unmarshal(out, &reply); err != nil || len(reply) != 1 ||
					!strings.Contains(reply["systemMessage"], "has been retired") ||
					!strings.Contains(reply["systemMessage"], "engentic doctor") {
					t.Fatalf("%s: expected only a nonblocking retirement notice, got %s (%v)", harness, out, err)
				}
			}

			// This deliberately uninstalled fixture home can report other
			// doctor errors. Its legacy diagnostics still need to be complete.
			diagnose := func(want int) {
				t.Helper()
				cmd := exec.Command(binary, "doctor", "--home", home, "--json")
				out, err := cmd.Output()
				if err != nil {
					if exit, ok := err.(*exec.ExitError); !ok || exit.ExitCode() != 1 {
						t.Fatalf("doctor: %v; stdout=%s", err, out)
					}
				}
				var report install.DoctorReport
				if err := json.Unmarshal(out, &report); err != nil {
					t.Fatalf("doctor JSON: %v; stdout=%s", err, out)
				}
				count := 0
				for _, check := range report.Checks {
					if check.Check != "legacy-safety-hook" {
						continue
					}
					count++
					if _, ok := original[check.Location]; !ok || check.Command == "" || check.Guide == "" {
						t.Errorf("incomplete legacy diagnostic: %+v", check)
					}
				}
				if count != want {
					t.Fatalf("doctor reported %d verified hooks, want %d: %s", count, want, out)
				}
			}
			diagnose(3)
			out := run(exec.Command(binary, "hook", "remove", "--apply", "--home", home, "--json"))
			var cleanup install.HookRemoveResult
			if err := json.Unmarshal(out, &cleanup); err != nil || cleanup.Timestamp == nil ||
				len(cleanup.ChangedFiles) != 2 || len(cleanup.DeletedFiles) != 1 || len(cleanup.Skipped) != 0 {
				t.Fatalf("unexpected cleanup: %s (%v)", out, err)
			}
			diagnose(0)
			run(exec.Command(binary, "rollback", *cleanup.Timestamp, "--home", home))
			for path, want := range original {
				got, err := os.ReadFile(path)
				if err != nil || !bytes.Equal(got, want) {
					t.Errorf("rollback did not restore %s: %v", path, err)
				}
			}
			diagnose(3)
		})
	}
}
