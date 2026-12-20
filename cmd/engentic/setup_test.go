package main

import (
	"bufio"
	"bytes"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
	"github.com/curedbylethe/Engentic/internal/teststub"
)

func TestSetupCoreInstallAndCancellation(t *testing.T) {
	for _, tt := range []struct {
		name, input string
		applied     bool
	}{
		{"confirmed", "2\n\nn\ny\n", true},
		{"declined", "2\n\nn\nn\n", false},
		{"interrupted", "2\n\nn\n", false},
	} {
		t.Run(tt.name, func(t *testing.T) {
			home := t.TempDir()
			var out, stderr bytes.Buffer
			if code := runSetup(home, bufio.NewReader(strings.NewReader(tt.input)), &out, &stderr, setupChoices); code != 0 {
				t.Fatalf("exit %d: %s", code, stderr.String())
			}
			_, err := os.Stat(filepath.Join(home, ".codex", "AGENTS.md"))
			if tt.applied && err != nil || !tt.applied && !os.IsNotExist(err) {
				t.Fatalf("applied=%v, stat=%v", tt.applied, err)
			}
			if _, err := os.Stat(filepath.Join(home, ".claude", "CLAUDE.md")); !os.IsNotExist(err) {
				t.Fatalf("unselected Claude Code: %v", err)
			}
		})
	}
}

func TestSetupToolSelection(t *testing.T) {
	var out bytes.Buffer
	tools, ok := setupChoices(&out, bufio.NewReader(strings.NewReader("2,9\n2,4,2\n")), "Tools", []string{"rtk", "projectmem", "context-mode", "codegraph"}, "none")
	if !ok || strings.Join(tools, ",") != "projectmem,codegraph" {
		t.Fatalf("choices: %v, accepted: %v", tools, ok)
	}
}

func TestSetupInstallsSafetyHooksAndRollsBack(t *testing.T) {
	home := t.TempDir()
	for _, key := range []string{"CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	claude := filepath.Join(home, ".claude", "settings.json")
	codex := filepath.Join(home, ".codex", "hooks.json")
	plugin := filepath.Join(home, ".config", "opencode", "plugins", "engentic-one-way-door-guard.ts")
	original := []byte("{\"hooks\":{\"PreToolUse\":[{\"matcher\":\"Bash\",\"hooks\":[{\"type\":\"command\",\"command\":\"existing-hook\"}]}]},\"custom\": true}\n")
	if err := os.MkdirAll(filepath.Dir(claude), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(claude, original, 0600); err != nil {
		t.Fatal(err)
	}
	run := func(confirm string) {
		t.Helper()
		var out, stderr bytes.Buffer
		input := bufio.NewReader(strings.NewReader("\n\ny\n" + confirm + "\n"))
		if code := runSetup(home, input, &out, &stderr, setupChoices); code != 0 {
			t.Fatalf("exit %d: %s%s", code, out.String(), stderr.String())
		}
	}
	run("n")
	if _, err := os.Stat(codex); !os.IsNotExist(err) {
		t.Fatalf("declining setup changed hook config: %v", err)
	}
	run("y")
	run("y")
	for path, marker := range map[string]string{
		claude: "one-way-door",
		codex:  "commandWindows",
		plugin: `id: "engentic-one-way-door-guard"`,
	} {
		data, err := os.ReadFile(path)
		if err != nil || strings.Count(string(data), marker) != 1 {
			t.Fatalf("expected one installed hook in %s: %v %s", path, err, data)
		}
		if path == claude && (!bytes.Contains(data, []byte("existing-hook")) || !bytes.Contains(data, []byte(`"custom": true`))) {
			t.Fatalf("existing config lost: %s", data)
		}
	}
	backups := filepath.Join(home, ".agents", "backups")
	entries, err := os.ReadDir(backups)
	if err != nil || len(entries) != 1 {
		t.Fatalf("expected one backup: %v %v", entries, err)
	}
	if _, err := install.Rollback(backups, entries[0].Name(), false, false); err != nil {
		t.Fatal(err)
	}
	if got, err := os.ReadFile(claude); err != nil || !bytes.Equal(got, original) {
		t.Fatalf("original settings not restored: %v %s", err, got)
	}
	for _, path := range []string{codex, plugin} {
		if _, err := os.Stat(path); !os.IsNotExist(err) {
			t.Fatalf("rollback left %s: %v", path, err)
		}
	}
}

func TestSetupAcceptsAllHarnesses(t *testing.T) {
	home := t.TempDir()
	var out, stderr bytes.Buffer
	input := bufio.NewReader(strings.NewReader("\n\nn\ny\n"))
	if code := runSetup(home, input, &out, &stderr, setupChoices); code != 0 {
		t.Fatalf("exit %d: %s", code, stderr.String())
	}
	for _, path := range []string{".claude/CLAUDE.md", ".codex/AGENTS.md", ".config/opencode/AGENTS.md", ".pi/agent/AGENTS.md", ".gemini/AGENTS.md"} {
		if _, err := os.Stat(filepath.Join(home, filepath.FromSlash(path))); err != nil {
			t.Error(err)
		}
	}
	for _, name := range install.DefaultHarnesses {
		if !strings.Contains(out.String(), name) {
			t.Errorf("picker output missing harness %s:\n%s", name, out.String())
		}
	}
	if !strings.Contains(out.String(), "7. cursor") {
		t.Errorf("picker list must number all seven harnesses:\n%s", out.String())
	}
	for _, dir := range []string{".claude/skills", ".agents/skills", ".config/opencode/skills", ".gemini/config/skills", ".copilot/skills", ".cursor/skills"} {
		link := filepath.Join(home, filepath.FromSlash(dir), "engineer")
		info, err := os.Lstat(link)
		// Windows directory links are NTFS junctions, which os.Lstat
		// reports as ModeIrregular rather than ModeSymlink.
		if err != nil || info.Mode()&(os.ModeSymlink|os.ModeIrregular) == 0 {
			t.Errorf("skill link %s: %v", link, err)
		}
	}
}

func TestSetupChecklist(t *testing.T) {
	var out bytes.Buffer
	options := []string{"claude-code", "codex"}
	input := bufio.NewReader(strings.NewReader(" \x1b[B \r \n"))
	got, ok := setupChecklist(&out, input, "Agents", options, "all", true)
	if !ok || !slices.Equal(got, []string{"codex"}) {
		t.Fatalf("choices: %v, accepted: %v", got, ok)
	}
	output := out.String()
	if !strings.Contains(output, "Select at least one") || !strings.Contains(output, "\x1b[1;36m") ||
		!strings.HasSuffix(output, "\x1b[4A\r\x1b[J") {
		t.Fatalf("checklist output: %q", output)
	}
	out.Reset()
	if _, ok := setupChecklist(&out, bufio.NewReader(strings.NewReader("q")), "Agents", options, "all", false); ok ||
		strings.Contains(out.String(), "\x1b[1;36m") {
		t.Fatalf("monochrome cancellation: %q", out.String())
	}
}

func TestSetupSkillMigration(t *testing.T) {
	for _, tt := range []struct {
		name, confirmation string
		file               bool
		code               int
	}{
		{"apply", "y\n", false, 0},
		{"decline", "n\n", false, 0},
		{"blocked", "y\n", true, 1},
	} {
		t.Run(tt.name, func(t *testing.T) {
			home := t.TempDir()
			skill := filepath.Join(home, ".agents", "skills", "engineer")
			original := skill
			if !tt.file {
				original = filepath.Join(skill, "SKILL.md")
			}
			if err := os.MkdirAll(filepath.Dir(original), 0700); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(original, []byte("old skill"), 0600); err != nil {
				t.Fatal(err)
			}
			var out, stderr bytes.Buffer
			input := bufio.NewReader(strings.NewReader("2\n\nn\n" + tt.confirmation))
			if code := runSetup(home, input, &out, &stderr, setupChoices); code != tt.code {
				t.Fatalf("exit %d, want %d: %s", code, tt.code, stderr.String())
			}
			backups := filepath.Join(home, ".agents", "backups")
			if tt.name == "apply" {
				entries, err := os.ReadDir(backups)
				if err != nil || len(entries) != 1 {
					t.Fatalf("backups: %v, %v", entries, err)
				}
				if data, err := os.ReadFile(original); err != nil || string(data) == "old skill" {
					t.Fatalf("release skill absent: %v", err)
				}
				if _, err := install.Rollback(backups, entries[0].Name(), false, false); err != nil {
					t.Fatal(err)
				}
			} else if _, err := os.Stat(backups); !os.IsNotExist(err) {
				t.Fatalf("unexpected backup state: %v", err)
			}
			if data, err := os.ReadFile(original); err != nil || string(data) != "old skill" {
				t.Fatalf("original skill lost: %q, %v", data, err)
			}
			if tt.file && !strings.Contains(stderr.String(), "move these items aside") ||
				!tt.file && !strings.Contains(out.String(), "keep a rollback backup:") {
				t.Fatalf("missing migration message: %s%s", out.String(), stderr.String())
			}
		})
	}
}

func TestSetupAppliesSelectedOptionalTool(t *testing.T) {
	home := t.TempDir()
	t.Setenv("PATH", teststub.Install(t, "tokless"))
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	t.Setenv("TEST_SETUP_HOME", home)
	skill := filepath.Join(home, ".agents", "skills", "engineer")
	if err := os.MkdirAll(skill, 0700); err != nil {
		t.Fatal(err)
	}
	var out, stderr bytes.Buffer
	if code := runSetup(home, bufio.NewReader(strings.NewReader("2\n4\ny\ny\n")), &out, &stderr, setupChoices); code != 0 {
		t.Fatalf("exit %d: %s\n%s", code, out.String(), stderr.String())
	}
	if !strings.Contains(out.String(), "Safety hook installed.") {
		t.Fatalf("missing hook result:\n%s", out.String())
	}
}

func TestSetupConfirmsPartialOptionalToolInstall(t *testing.T) {
	t.Setenv("PATH", teststub.Install(t, "tokless"))
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	for _, tc := range []struct {
		name, agents, confirmation, prompt string
		wantCore, wantCodexTools           bool
	}{
		{"mixed accepted", "2,5", "y", "Install optional tools for codex and Engentic skills and rules for all selected agents", true, true},
		{"mixed declined", "2,5", "n", "Install optional tools for codex and Engentic skills and rules for all selected agents", false, false},
		{"core only", "5", "y", "Install Engentic skills and rules for the selected agents", true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			home := t.TempDir()
			t.Setenv("TEST_SETUP_HOME", home)
			var out, stderr bytes.Buffer
			input := bufio.NewReader(strings.NewReader(tc.agents + "\n4\nn\n" + tc.confirmation + "\n"))
			if code := runSetup(home, input, &out, &stderr, setupChoices); code != 0 || stderr.Len() != 0 {
				t.Fatalf("exit %d: %s\n%s", code, out.String(), stderr.String())
			}
			if !strings.Contains(out.String(), "Optional tools unavailable for antigravity.") ||
				!strings.Contains(out.String(), tc.prompt) {
				t.Fatalf("missing partial setup confirmation:\n%s", out.String())
			}
			for path, want := range map[string]bool{
				".gemini/AGENTS.md":  tc.wantCore,
				".codex/AGENTS.md":   tc.wantCodexTools,
				".codex/config.toml": tc.wantCodexTools,
			} {
				_, err := os.Stat(filepath.Join(home, filepath.FromSlash(path)))
				if want && err != nil || !want && !os.IsNotExist(err) {
					t.Errorf("%s: want file=%v, stat=%v", path, want, err)
				}
			}
			if !tc.wantCore {
				if entries, err := os.ReadDir(home); err != nil || len(entries) != 0 {
					t.Fatalf("declining setup wrote files: %v, %v", entries, err)
				}
			}
		})
	}
}

func TestSetupOffersCoreWhenOptionalToolsAreBlocked(t *testing.T) {
	t.Setenv("PATH", teststub.Install(t, "tokless"))
	t.Setenv("CODEX_HOME", t.TempDir())
	for _, answer := range []string{"y", "n"} {
		t.Run(answer, func(t *testing.T) {
			home := t.TempDir()
			var out, stderr bytes.Buffer
			input := bufio.NewReader(strings.NewReader("3\n4\nn\ny\n" + answer + "\n"))
			if code := runSetup(home, input, &out, &stderr, setupChoices); code != 0 {
				t.Fatalf("exit %d: %s", code, stderr.String())
			}
			if !strings.Contains(stderr.String(), "CODEX_HOME is outside") ||
				!strings.Contains(out.String(), "without optional tools?") {
				t.Fatalf("missing fallback: %s%s", out.String(), stderr.String())
			}
			_, err := os.Stat(filepath.Join(home, ".config", "opencode", "AGENTS.md"))
			if answer == "y" && err != nil || answer == "n" && !os.IsNotExist(err) {
				t.Fatalf("answer=%s, stat=%v", answer, err)
			}
		})
	}
}

func TestSetupReportsMissingOptionalWiring(t *testing.T) {
	home := t.TempDir()
	t.Setenv("PATH", teststub.Install(t, "tokless"))
	t.Setenv("TEST_SETUP_HOME", home)
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	var out, stderr bytes.Buffer
	input := bufio.NewReader(strings.NewReader("3\n4\nn\ny\n"))
	if code := runSetup(home, input, &out, &stderr, setupChoices); code != 1 {
		t.Fatalf("exit %d: %s%s", code, out.String(), stderr.String())
	}
	if !strings.Contains(out.String(), "Engentic skills and rules installed.") ||
		!strings.Contains(stderr.String(), "Optional tool setup is incomplete.") {
		t.Fatalf("missing separate results: %s%s", out.String(), stderr.String())
	}
	if _, err := os.Stat(filepath.Join(home, ".config", "opencode", "AGENTS.md")); err != nil {
		t.Fatal(err)
	}
}

func fakeSetupTokless() int {
	home, err := os.UserHomeDir()
	if err != nil {
		return 2
	}
	cwd, err := os.Getwd()
	if err != nil {
		return 2
	}
	info, err := os.Stat(home)
	if err != nil {
		return 2
	}
	cwdInfo, err := os.Stat(cwd)
	if err != nil || !os.SameFile(info, cwdInfo) {
		return 2
	}
	if runtime.GOOS == "windows" &&
		(os.Getenv("APPDATA") != filepath.Join(home, "AppData", "Roaming") ||
			os.Getenv("LOCALAPPDATA") != filepath.Join(home, "AppData", "Local")) {
		return 2
	}
	switch os.Args[1] {
	case "--version":
		os.Stdout.WriteString("1.0.19\n")
	case "--help":
		os.Stdout.WriteString("--add\n--no-project\n--no-self-update\n")
	default:
		expected, err := os.Stat(os.Getenv("TEST_SETUP_HOME"))
		if err != nil || !os.SameFile(info, expected) {
			return 2
		}
		if slices.Equal(os.Args[1:], []string{"--tools", "codegraph", "--agents", "opencode2", "--add", "--no-project", "--no-self-update"}) {
			return 0
		}
		if !slices.Equal(os.Args[1:], []string{"--tools", "codegraph", "--agents", "codex", "--add", "--no-project", "--no-self-update"}) {
			return 2
		}
		dir := filepath.Join(home, ".codex")
		if err := os.MkdirAll(dir, 0700); err != nil {
			return 2
		}
		if err := os.WriteFile(filepath.Join(dir, "config.toml"), []byte("[mcp_servers.codegraph]\ncommand = 'codegraph'\n"), 0600); err != nil {
			return 2
		}
	}
	return 0
}
