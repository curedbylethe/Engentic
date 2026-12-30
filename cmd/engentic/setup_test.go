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
	t.Setenv("PATH", setupTestHarnessPath(t, "codex"))
	for _, tt := range []struct {
		name, input string
		applied     bool
	}{
		{"confirmed", "1\n\ny\n", true},
		{"declined", "1\n\nn\n", false},
		{"interrupted", "1\n\n", false},
	} {
		t.Run(tt.name, func(t *testing.T) {
			home := t.TempDir()
			var out, stderr bytes.Buffer
			if code := runSetup(home, bufio.NewReader(strings.NewReader(tt.input)), &out, &stderr, setupChoices, nil); code != 0 {
				t.Fatalf("exit %d: %s", code, stderr.String())
			}
			_, err := os.Stat(filepath.Join(home, ".codex", "AGENTS.md"))
			if tt.applied && err != nil || !tt.applied && !os.IsNotExist(err) {
				t.Fatalf("applied=%v, stat=%v", tt.applied, err)
			}
			if _, err := os.Stat(filepath.Join(home, ".claude", "CLAUDE.md")); !os.IsNotExist(err) {
				t.Fatalf("unselected Claude Code: %v", err)
			}
			if !strings.Contains(out.String(), "1. codex") || strings.Contains(out.String(), "claude-code") {
				t.Fatalf("expected only Codex in setup:\n%s", out.String())
			}
			if !strings.Contains(out.String(), setupToolsQuestion+"\n  1. rtk") {
				t.Fatalf("expected Tokless guidance in the numbered tool picker:\n%s", out.String())
			}
			if stderr.Len() != 0 {
				t.Fatalf("core-only setup reached an unexpected diagnostic or download prompt: %s", stderr.String())
			}
		})
	}
}

func TestSetupDeclinesToklessDownload(t *testing.T) {
	home := t.TempDir()
	t.Setenv("PATH", setupTestHarnessPath(t, "codex"))
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	t.Setenv("ENGENTIC_TOKLESS_RELEASE_BASE", "http://127.0.0.1:1")
	var out, stderr bytes.Buffer
	input := bufio.NewReader(strings.NewReader("1\n4\ny\nn\n"))
	if code := runSetup(home, input, &out, &stderr, setupChoices, nil); code != 1 {
		t.Fatalf("exit %d: %s%s", code, out.String(), stderr.String())
	}
	for _, message := range []string{
		"install and configure the selected optional tools",
		"leave all optional tools unselected in setup",
		"Install the latest Tokless binary",
		"Tokless not installed",
	} {
		if !strings.Contains(stderr.String(), message) {
			t.Errorf("missing %q in setup output: %s", message, stderr.String())
		}
	}
	if entries, err := os.ReadDir(home); err != nil || len(entries) != 0 {
		t.Fatalf("setup wrote files after download was declined: %v, %v", entries, err)
	}
}

func TestSetupWithoutHarnesses(t *testing.T) {
	t.Setenv("PATH", setupTestHarnessPath(t, "agent"))
	home := t.TempDir()
	var out, stderr bytes.Buffer
	if code := runSetup(home, nil, &out, &stderr, nil, nil); code != 1 ||
		!strings.Contains(stderr.String(), "No supported coding agents found on PATH") {
		t.Fatalf("exit %d: %s%s", code, out.String(), stderr.String())
	}
	if entries, err := os.ReadDir(home); err != nil || len(entries) != 0 {
		t.Fatalf("setup wrote files without a harness: %v, %v", entries, err)
	}
}

func TestSetupHarnessesWithRelativePath(t *testing.T) {
	dir := setupTestHarnessPath(t, "codex", "opencode-native")
	t.Chdir(filepath.Dir(dir))
	t.Setenv("PATH", filepath.Base(dir))
	if got := setupHarnesses(); !slices.Equal(got, []string{"codex", "opencode"}) {
		t.Fatalf("harnesses: %v, want Codex and OpenCode", got)
	}
}

func TestSetupToolSelection(t *testing.T) {
	var out bytes.Buffer
	tools, ok := setupChoices(&out, bufio.NewReader(strings.NewReader("2,9\n2,4,2\n")), "Tools", []string{"rtk", "projectmem", "context-mode", "codegraph"}, "none")
	if !ok || strings.Join(tools, ",") != "projectmem,codegraph" {
		t.Fatalf("choices: %v, accepted: %v", tools, ok)
	}
}

func TestSetupLeavesSafetyHooksAlone(t *testing.T) {
	t.Setenv("PATH", setupTestHarnessPath(t, "claude", "codex", "opencode"))
	home := t.TempDir()
	for _, key := range []string{"CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	claude := filepath.Join(home, ".claude", "settings.json")
	codex := filepath.Join(home, ".codex", "hooks.json")
	plugin := filepath.Join(home, ".config", "opencode", "plugins", "engentic-one-way-door-guard.ts")
	original, err := os.ReadFile(filepath.Join("..", "..", "tests", "testdata", "legacy-hooks", "claude-posix.json"))
	if err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Dir(claude), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(claude, original, 0600); err != nil {
		t.Fatal(err)
	}

	var out, stderr bytes.Buffer
	input := bufio.NewReader(strings.NewReader("\n\ny\n"))
	if code := runSetup(home, input, &out, &stderr, setupChoices, nil); code != 0 {
		t.Fatalf("exit %d: %s%s", code, out.String(), stderr.String())
	}
	if !strings.Contains(out.String(), "Engentic skills and rules installed.") || strings.Contains(out.String(), "safety hook") {
		t.Fatalf("unexpected setup output:\n%s", out.String())
	}
	if got, err := os.ReadFile(claude); err != nil || !bytes.Equal(got, original) {
		t.Fatalf("existing hook config changed: %v %s", err, got)
	}
	for _, path := range []string{codex, plugin} {
		if _, err := os.Stat(path); !os.IsNotExist(err) {
			t.Fatalf("setup wrote a hook at %s: %v", path, err)
		}
	}
}

func TestSetupAcceptsAllHarnesses(t *testing.T) {
	t.Setenv("PATH", setupTestHarnessPath(t, "claude", "codex", "opencode", "opencode-native", "pi", "agy", "copilot", "cursor-agent"))
	home := t.TempDir()
	var out, stderr bytes.Buffer
	input := bufio.NewReader(strings.NewReader("\n\ny\n"))
	if code := runSetup(home, input, &out, &stderr, setupChoices, nil); code != 0 {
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
		for _, skill := range []string{"engentic-engineer"} {
			link := filepath.Join(home, filepath.FromSlash(dir), skill)
			info, err := os.Lstat(link)
			// Windows directory links are NTFS junctions, which os.Lstat
			// reports as ModeIrregular rather than ModeSymlink.
			if err != nil || info.Mode()&(os.ModeSymlink|os.ModeIrregular) == 0 {
				t.Errorf("skill link %s: %v", link, err)
			}
		}
	}
}

func setupTestHarnessPath(t *testing.T, commands ...string) string {
	t.Helper()
	dir := t.TempDir()
	for _, name := range commands {
		if runtime.GOOS == "windows" {
			name += ".exe"
		}
		if err := os.WriteFile(filepath.Join(dir, name), nil, 0700); err != nil {
			t.Fatal(err)
		}
	}
	return dir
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

func TestSetupChecklistToggleAll(t *testing.T) {
	options := []string{"first", "second"}
	for _, tc := range []struct {
		name, defaultChoice, keys string
		want                      []string
		notice                    string
	}{
		{"agents require a selection", "all", "a\ra\r", options, "Select at least one"},
		{"partial agent selection", "all", " a\r", options, ""},
		{"select all tools", "none", "a\r", options, ""},
		{"clear all tools", "none", "aA\r", nil, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var out bytes.Buffer
			got, ok := setupChecklist(&out, bufio.NewReader(strings.NewReader(tc.keys)), "Options", options, tc.defaultChoice, false)
			if !ok || !slices.Equal(got, tc.want) {
				t.Fatalf("choices: %v, accepted: %v", got, ok)
			}
			if !strings.Contains(out.String(), "A toggle all") || !strings.Contains(out.String(), tc.notice) {
				t.Fatalf("checklist output: %q", out.String())
			}
		})
	}
}

func TestSetupOptionalToolsChecklist(t *testing.T) {
	var out bytes.Buffer
	input := bufio.NewReader(strings.NewReader("\x1b[B\r"))
	got, ok := setupChecklist(&out, input, setupToolsQuestion, install.ToklessTools(), "none", false)
	if !ok || len(got) != 0 {
		t.Fatalf("Enter without checked tools should skip, got %v, accepted: %v", got, ok)
	}
	output := out.String()
	if strings.Count(output, setupToolsQuestion) != 2 || strings.Count(output, "\x1b[12A\r\x1b[J") != 2 {
		t.Fatalf("expected the full tool picker to clear on redraw and exit: %q", output)
	}
}

func TestSetupOptionalToolsChecklistSelectsCavemanAndPonytail(t *testing.T) {
	var out bytes.Buffer
	input := bufio.NewReader(strings.NewReader("\x1b[B\x1b[B\x1b[B\x1b[B \x1b[B \r"))
	got, ok := setupChecklist(&out, input, setupToolsQuestion, install.ToklessTools(), "none", false)
	if !ok || !slices.Equal(got, []string{"caveman", "ponytail"}) {
		t.Fatalf("expected caveman and ponytail, got %v, accepted: %v", got, ok)
	}
	output := out.String()
	for _, label := range []string{"caveman — terse responses with clarity exceptions", "ponytail — minimal code, reuse before writing your own"} {
		if !strings.Contains(output, label) {
			t.Fatalf("tool picker missing label %q: %q", label, output)
		}
	}
}

func TestSetupSkillMigration(t *testing.T) {
	t.Setenv("PATH", setupTestHarnessPath(t, "codex"))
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
			skill := filepath.Join(home, ".agents", "skills", "engentic-engineer")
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
			input := bufio.NewReader(strings.NewReader("1\n\n" + tt.confirmation))
			if code := runSetup(home, input, &out, &stderr, setupChoices, nil); code != tt.code {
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
	t.Setenv("PATH", setupTestHarnessPath(t, "codex")+string(os.PathListSeparator)+teststub.Install(t, "tokless"))
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	t.Setenv("TEST_SETUP_HOME", home)
	skill := filepath.Join(home, ".agents", "skills", "engineer")
	if err := os.MkdirAll(skill, 0700); err != nil {
		t.Fatal(err)
	}
	var out, stderr bytes.Buffer
	if code := runSetup(home, bufio.NewReader(strings.NewReader("1\n4\ny\n")), &out, &stderr, setupChoices, nil); code != 0 {
		t.Fatalf("exit %d: %s\n%s", code, out.String(), stderr.String())
	}
	if !strings.Contains(out.String(), "Engentic skills and rules installed.") {
		t.Fatalf("missing setup result:\n%s", out.String())
	}
}

func TestSetupConfirmsPartialOptionalToolInstall(t *testing.T) {
	t.Setenv("PATH", setupTestHarnessPath(t, "codex", "agy")+string(os.PathListSeparator)+teststub.Install(t, "tokless"))
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	for _, tc := range []struct {
		name, agents, confirmation, prompt string
		wantCore, wantCodexTools           bool
	}{
		{"mixed accepted", "1,2", "y", "Install optional tools for codex and Engentic skills and rules for all selected agents", true, true},
		{"mixed declined", "1,2", "n", "Install optional tools for codex and Engentic skills and rules for all selected agents", false, false},
		{"core only", "2", "y", "Install Engentic skills and rules for the selected agents", true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			home := t.TempDir()
			t.Setenv("TEST_SETUP_HOME", home)
			var out, stderr bytes.Buffer
			input := bufio.NewReader(strings.NewReader(tc.agents + "\n4\n" + tc.confirmation + "\n"))
			if code := runSetup(home, input, &out, &stderr, setupChoices, nil); code != 0 || stderr.Len() != 0 {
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
	t.Setenv("PATH", setupTestHarnessPath(t, "opencode")+string(os.PathListSeparator)+teststub.Install(t, "tokless"))
	t.Setenv("CODEX_HOME", t.TempDir())
	for _, answer := range []string{"y", "n"} {
		t.Run(answer, func(t *testing.T) {
			home := t.TempDir()
			var out, stderr bytes.Buffer
			cliApplied := false
			cli := &setupCLIInstall{
				destination: filepath.Join(home, "engentic.exe"),
				apply: func() error {
					cliApplied = true
					return nil
				},
			}
			input := bufio.NewReader(strings.NewReader("1\n4\ny\n" + answer + "\n"))
			if code := runSetup(home, input, &out, &stderr, setupChoices, cli); code != 0 {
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
			if cliApplied != (answer == "y") {
				t.Fatalf("fallback answer %q, CLI applied=%v", answer, cliApplied)
			}
		})
	}
}

func TestSetupReportsMissingOptionalWiring(t *testing.T) {
	home := t.TempDir()
	t.Setenv("PATH", setupTestHarnessPath(t, "opencode")+string(os.PathListSeparator)+teststub.Install(t, "tokless"))
	t.Setenv("TEST_SETUP_HOME", home)
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	var out, stderr bytes.Buffer
	input := bufio.NewReader(strings.NewReader("1\n4\ny\n"))
	if code := runSetup(home, input, &out, &stderr, setupChoices, nil); code != 1 {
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
