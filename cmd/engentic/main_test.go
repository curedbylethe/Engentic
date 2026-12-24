package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestDispatch(t *testing.T) {
	version, err := os.ReadFile("../../VERSION")
	if err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct {
		name       string
		args       []string
		status     int
		wantStdout string
	}{
		{"version", []string{"--version"}, 0, string(version)},
		{"help", []string{"--help"}, 0, "Usage:"},
		{"unknown command", []string{"missing-command"}, 2, ""},
		{"no command", nil, 2, ""},
		{"audit help", []string{"audit", "--help"}, 0, "Usage:"},
		{"audit env help", []string{"audit", "env", "--help"}, 0, "Usage:"},
		{"audit rejects positionals", []string{"audit", "unexpected"}, 2, ""},
		{"audit rejects missing home", []string{"audit", "--home", "--json"}, 2, ""},
		{"audit env rejects home", []string{"audit", "env", "--home", "/tmp/unused"}, 2, ""},
		{"install help", []string{"install", "--help"}, 0, "Usage:"},
		{"uninstall help", []string{"uninstall", "--help"}, 0, "Usage:"},
		{"doctor help", []string{"doctor", "--help"}, 0, "Usage:"},
		{"rollback help", []string{"rollback", "--help"}, 0, "Usage:"},
		{"rollback missing timestamp", []string{"rollback"}, 2, ""},
		{"install unknown flag", []string{"install", "--bogus"}, 2, ""},
		{"install abbreviated flag rejected", []string{"install", "--app"}, 2, ""},
		{"install missing home before flag", []string{"install", "--home", "--apply"}, 2, ""},
		{"install missing backup-root before flag", []string{"install", "--apply", "--home", "/tmp/unused", "--backup-root", "--with-hooks"}, 2, ""},
		{"rollback missing home before separator", []string{"rollback", "--home", "--", "20260101T000000_000000Z"}, 2, ""},
		{"nested help", []string{"validate", "check-plan", "--help"}, 0, "Usage:"},
		{"nested trailing flag", []string{"validate", "check-plan", "plan", "--repo-root", "."}, 1, ""},
		{"nested unknown flag", []string{"validate", "check-plan", "plan", "--unknown"}, 2, ""},
		{"missing option value", []string{"validate", "resolve-plan", "--issue", "#69", "--plan-root", "--new-identity"}, 2, ""},
		{"option value before separator", []string{"validate", "check-plan", "--repo-root", "--", "plan"}, 2, ""},
		{"abbreviated help", []string{"validate", "check-plan", "--hel"}, 0, "Usage:"},
		{"help with attached value", []string{"validate", "check-plan", "--help=value"}, 2, ""},
		{"help before malformed option", []string{"validate", "check-plan", "--help", "--repo-root"}, 0, "Usage:"},
	} {
		t.Run(test.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			if status := run(test.args, &stdout, &stderr); status != test.status {
				t.Fatalf("status = %d, want %d, stderr = %q", status, test.status, stderr.String())
			}
			if test.name == "version" && stdout.String() != test.wantStdout {
				t.Fatalf("stdout = %q, want exact version %q", stdout.String(), test.wantStdout)
			}
			if !strings.HasPrefix(stdout.String(), test.wantStdout) {
				t.Errorf("stdout = %q, want prefix %q", stdout.String(), test.wantStdout)
			}
		})
	}
}

func TestCheckPlanFlags(t *testing.T) {
	for _, test := range []struct {
		args []string
		dir  string
		root string
	}{
		{[]string{"plan", "--repo-root", "."}, "plan", "."},
		{[]string{"--repo-root=/checkout", "plan"}, "plan", "/checkout"},
		{[]string{"--repo-root=--", "plan"}, "plan", "--"},
		{[]string{"--repo-root", "-1", "plan"}, "plan", "-1"},
		{[]string{"--repo-root", "-٠.٥", "plan"}, "plan", "-٠.٥"},
		{[]string{"-plan notes", "--repo-root", "-repo root"}, "-plan notes", "-repo root"},
		{[]string{"plan", "--repo-root=-repo root"}, "plan", "-repo root"},
		{[]string{"plan", "--repo=-repo root"}, "plan", "-repo root"},
		{[]string{"--", "-plan"}, "-plan", ""},
	} {
		flags := flag.NewFlagSet("check-plan", flag.ContinueOnError)
		flags.SetOutput(io.Discard)
		root := flags.String("repo-root", "", "")
		dirs, err := parseCommandFlags(flags, test.args, 1, false)
		if err != nil || len(dirs) != 1 || dirs[0] != test.dir || *root != test.root {
			t.Errorf("parseCommandFlags(%q) = %q, %q, %v; want %q, %q, nil", test.args, dirs, *root, err, test.dir, test.root)
		}
	}
}

func hookResponse(t *testing.T, payload, decision string) map[string]any {
	t.Helper()
	previous := stdin
	stdin = strings.NewReader(payload)
	defer func() { stdin = previous }()
	var stdout, stderr bytes.Buffer
	if status := run([]string{"hook", "one-way-door", "--decision", decision}, &stdout, &stderr); status != 0 {
		t.Fatalf("status = %d, stderr = %q", status, stderr.String())
	}
	if stdout.Len() == 0 {
		return nil
	}
	var got map[string]any
	if err := json.Unmarshal(stdout.Bytes(), &got); err != nil || got == nil {
		t.Fatalf("expected JSON object, got %q", stdout.String())
	}
	return got
}

func TestHookCorpus(t *testing.T) {
	data, err := os.ReadFile("../../internal/guard/testdata/corpus.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Name, Stdin, Decision string
		Reason                *string
	}
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	if len(cases) < 100 {
		t.Fatalf("only %d hook cases", len(cases))
	}
	for _, tc := range cases {
		t.Run(tc.Name, func(t *testing.T) {
			var want map[string]any
			if tc.Reason != nil {
				want = map[string]any{"hookSpecificOutput": map[string]any{
					"hookEventName":            "PreToolUse",
					"permissionDecision":       tc.Decision,
					"permissionDecisionReason": *tc.Reason,
				}}
			}
			if got := hookResponse(t, tc.Stdin, tc.Decision); !reflect.DeepEqual(got, want) {
				t.Fatalf("got %#v, want %#v", got, want)
			}
		})
	}
}

// Keep independent expectations so a change to the recorded answers cannot
// silently reclassify these commands.
func TestHookBashCommands(t *testing.T) {
	safe := []string{
		"git status",
		"git push origin feat/clean-branch",
		"git push -u origin feat/work",
		"git commit -m 'feat: add validator'",
		"git reset HEAD file.py",
		"git clean -n",
		"python3 -m unittest discover -s tests",
		"npm test",
		"cargo test",
		"ls -la",
		"rg 'force' scripts/",
		"echo '--force' > /tmp/note.txt",
		"rm -f /tmp/scratch.txt",
		"gh pr create --title 'feat: x' --body-file /tmp/b.md",
		"vercel env ls",
		"git diff --stat",
		"git log --oneline -20",
		"git branch -a",
		"git fetch origin",
		"cat README.md",
	}
	dangerous := []string{
		"git push --force origin main",
		"git push -f origin feat/x",
		"git push --force-with-lease origin feat/x",
		"git push --force-if-includes origin feat/x",
		"git push origin +main",
		"git -C repo push -f",
		"git reset --hard HEAD~1",
		"git clean -fd",
		"git clean --force",
		"vercel --prod",
		"vercel --target production",
		"vercel promote dep_123",
		"netlify deploy --prod",
		"rm -rf ~/",
		"rm -fr ~/",
		"rm -r -f ~/",
		"rm --recursive --force ~/",
		"rm -rf /tmp/..",
		"echo x > ~/.claude/settings.json",
		"mv foo ~/.claude",
		"echo hi > ~/.config/opencode/tokens.json",
		"cp a ~/.codex/config.toml",
		"sed -i '' 's/a/b/' $HOME/.claude/tokens.json",
	}
	if len(safe) < 20 || len(dangerous) < 15 {
		t.Fatal("incomplete Bash command coverage")
	}
	for i, cmd := range append(safe, dangerous...) {
		t.Run(cmd, func(t *testing.T) {
			payload, err := json.Marshal(map[string]any{"tool_name": "Bash", "tool_input": map[string]string{"command": cmd}})
			if err != nil {
				t.Fatal(err)
			}
			got := hookResponse(t, string(payload), "ask")
			if i < len(safe) {
				if got != nil {
					t.Fatalf("expected silent allow, got %v", got)
				}
				return
			}
			hook, _ := got["hookSpecificOutput"].(map[string]any)
			if hook["permissionDecision"] != "ask" {
				t.Fatalf("expected ask, got %v", got)
			}
		})
	}
}

func TestHookOneWayDoor(t *testing.T) {
	const force = `{"tool_name": "Bash", "tool_input": {"command": "git push --force"}}`
	for _, test := range []struct {
		name     string
		args     []string
		payload  string
		status   int
		decision string
		reason   string
	}{
		{"default ask", []string{"hook", "one-way-door"}, force, 0, "ask", "force push"},
		{"deny", []string{"hook", "one-way-door", "--decision", "deny"}, force, 0, "deny", "force push"},
		{"attached value", []string{"hook", "one-way-door", "--decision=deny"}, force, 0, "deny", "force push"},
		{"allow prints nothing", []string{"hook", "one-way-door", "--decision", "deny"}, `{"tool_name": "Bash", "tool_input": {"command": "git status"}}`, 0, "", ""},
		{"unsupported value", []string{"hook", "one-way-door", "--decision", "allow"}, "", 0, "deny", "unsupported --decision"},
		{"missing value", []string{"hook", "one-way-door", "--decision"}, "", 0, "deny", "unsupported --decision"},
		{"empty attached value", []string{"hook", "one-way-door", "--decision="}, "", 0, "deny", "unsupported --decision"},
		{"unknown argument selects deny", []string{"hook", "one-way-door", "--verbose"}, force, 0, "deny", "force push"},
		{"malformed payload", []string{"hook", "one-way-door"}, "{", 0, "ask", "could not parse"},
		{"missing subcommand", []string{"hook"}, "", 2, "", ""},
		{"unknown subcommand", []string{"hook", "other"}, "", 2, "", ""},
	} {
		t.Run(test.name, func(t *testing.T) {
			stdin = strings.NewReader(test.payload)
			defer func() { stdin = os.Stdin }()
			var stdout, stderr bytes.Buffer
			if status := run(test.args, &stdout, &stderr); status != test.status {
				t.Fatalf("status = %d, want %d, stderr = %q", status, test.status, stderr.String())
			}
			if test.status != 0 || test.decision == "" {
				if stdout.Len() != 0 {
					t.Fatalf("stdout = %q, want empty", stdout.String())
				}
				return
			}
			var got struct {
				HookSpecificOutput struct {
					PermissionDecision       string
					PermissionDecisionReason string
				}
			}
			if err := json.Unmarshal(stdout.Bytes(), &got); err != nil {
				t.Fatalf("stdout = %q: %v", stdout.String(), err)
			}
			if got.HookSpecificOutput.PermissionDecision != test.decision ||
				!strings.Contains(got.HookSpecificOutput.PermissionDecisionReason, test.reason) {
				t.Fatalf("output = %+v, want %s containing %q", got.HookSpecificOutput, test.decision, test.reason)
			}
		})
	}
}

func TestStandaloneInstallRunsOutsideCheckoutAndRefusesLinkBin(t *testing.T) {
	t.Chdir(t.TempDir())
	home := t.TempDir()

	// --link-bin must be refused before creating anything.
	var stdout, stderr bytes.Buffer
	if status := run([]string{"install", "--apply", "--link-bin", "--home", home}, &stdout, &stderr); status != 1 {
		t.Fatalf("--link-bin status = %d, want 1 (stdout=%q stderr=%q)", status, stdout.String(), stderr.String())
	}
	if !strings.Contains(stderr.String(), "--link-bin") {
		t.Fatalf("unexpected --link-bin stderr: %q", stderr.String())
	}

	// Dry-run, apply, doctor, uninstall, rollback must all work outside any checkout.
	for _, tc := range []struct {
		args []string
	}{
		{[]string{"install", "--dry-run", "--home", home, "--only", "codex"}},
		{[]string{"install", "--apply", "--home", home, "--only", "codex"}},
		{[]string{"doctor", "--home", home, "--only", "codex"}},
	} {
		stdout.Reset()
		stderr.Reset()
		if status := run(tc.args, &stdout, &stderr); status != 0 {
			t.Fatalf("%v failed with %d: stdout=%s stderr=%s", tc.args, status, stdout.String(), stderr.String())
		}
	}

	ownBytes, err := os.ReadFile(filepath.Join(home, ".agents", "engentic-ownership.json"))
	if err != nil {
		t.Fatal(err)
	}
	if exe, err := os.Executable(); err == nil && exe != "" && strings.Contains(string(ownBytes), exe) {
		t.Fatalf("ownership manifest must not contain executable path %q", exe)
	}
	if !strings.Contains(string(ownBytes), `"version": 2`) {
		t.Fatalf("expected v2 ownership manifest, got %s", string(ownBytes))
	}

	stdout.Reset()
	stderr.Reset()
	if status := run([]string{"uninstall", "--home", home, "--only", "codex"}, &stdout, &stderr); status != 0 {
		t.Fatalf("uninstall failed: %d %s", status, stderr.String())
	}
	var un struct {
		Timestamp       string `json:"timestamp"`
		RemovedReleases int    `json:"removed_releases"`
	}
	if err := json.Unmarshal(stdout.Bytes(), &un); err != nil || un.Timestamp == "" || un.RemovedReleases != 1 {
		t.Fatalf("unexpected uninstall output: %s (err=%v)", stdout.String(), err)
	}

	stdout.Reset()
	stderr.Reset()
	if status := run([]string{"rollback", un.Timestamp, "--home", home}, &stdout, &stderr); status != 0 {
		t.Fatalf("rollback failed: %d %s", status, stderr.String())
	}
	stdout.Reset()
	stderr.Reset()
	if status := run([]string{"doctor", "--home", home, "--only", "codex"}, &stdout, &stderr); status != 0 {
		t.Fatalf("doctor after rollback failed: %d stdout=%s stderr=%s", status, stdout.String(), stderr.String())
	}
}

func TestSubcommandHelpRendersDoubleDashFlags(t *testing.T) {
	for _, tc := range []struct {
		name      string
		args      []string
		wantFlags []string
	}{
		{
			name:      "install",
			args:      []string{"install", "--help"},
			wantFlags: []string{"  --apply", "  --link-bin", "  --home ", "  --migrate"},
		},
		{
			name:      "init",
			args:      []string{"init", "--help"},
			wantFlags: []string{"  --root ", "  --apply ", "  --prepare ", "  --overlay-file ", "  --verbose"},
		},
		{
			name:      "session extract",
			args:      []string{"session", "extract", "--help"},
			wantFlags: []string{"  --output ", "  --include-excerpts", "  --allow-outside-staging", "  --max-snippets "},
		},
		{
			name:      "validate check-plan",
			args:      []string{"validate", "check-plan", "--help"},
			wantFlags: []string{"  --repo-root "},
		},
		{
			name:      "validate resolve-plan",
			args:      []string{"validate", "resolve-plan", "--help"},
			wantFlags: []string{"  --plan-root ", "  --issue ", "  --lane "},
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			if status := run(tc.args, &stdout, &stderr); status != 0 {
				t.Fatalf("status = %d, want 0, stderr = %q", status, stderr.String())
			}
			out := stdout.String()
			for _, want := range tc.wantFlags {
				if !strings.Contains(out, want) {
					t.Errorf("help output missing %q:\n%s", want, out)
				}
				singleDash := "  -" + strings.TrimPrefix(want, "  --")
				if strings.Contains(out, singleDash) {
					t.Errorf("help output unexpectedly contains single-dash %q:\n%s", singleDash, out)
				}
			}
		})
	}
}
