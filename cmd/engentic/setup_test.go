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
			if code := runSetup(home, bufio.NewReader(strings.NewReader(tt.input)), &out, &stderr); code != 0 {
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

func TestSetupAppliesSelectedOptionalTool(t *testing.T) {
	home := t.TempDir()
	t.Setenv("PATH", teststub.Install(t, "tokless"))
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	t.Setenv("TEST_SETUP_HOME", home)
	var out, stderr bytes.Buffer
	if code := runSetup(home, bufio.NewReader(strings.NewReader("2\n4\ny\ny\n")), &out, &stderr); code != 0 {
		t.Fatalf("exit %d: %s\n%s", code, out.String(), stderr.String())
	}
	if !strings.Contains(out.String(), "codex guardrail hook:") {
		t.Fatalf("missing hook instructions:\n%s", out.String())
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
		if !slices.Equal(os.Args[1:], []string{"--tools", "codegraph", "--agents", "codex", "--add", "--no-project", "--no-self-update"}) {
			return 2
		}
		expected, err := os.Stat(os.Getenv("TEST_SETUP_HOME"))
		if err != nil || !os.SameFile(info, expected) {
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
