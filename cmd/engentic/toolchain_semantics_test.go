package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestToolchainPreflight(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fake providers are POSIX scripts")
	}
	for _, key := range []string{"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2"} {
		t.Setenv(key, "")
	}
	t.Setenv("ENGENTIC_TOKLESS_RELEASE_BASE", "http://127.0.0.1:1")
	previous := installerStdin
	defer func() { installerStdin = previous }()
	const prompt = "Install the latest Tokless"
	for _, tc := range []struct {
		name, preview, apply, input, version, link string
		opencode, redirect, unsafe                 bool
	}{
		{name: "missing", preview: "tokless", apply: "tokless"},
		{name: "unsafe flags", preview: "--no-project", apply: "--no-project", version: "1.0.19", unsafe: true},
		{name: "redirect", preview: "CODEX_HOME", apply: "CODEX_HOME", version: "1.0.19", redirect: true},
		{name: "outdated", preview: "required version 1.0.19", version: "1.0.18"},
		{name: "declined", apply: "Tokless not installed", input: "n\n"},
		{name: "EOF", apply: "Tokless not installed"},
		{name: "invalid answer", apply: "Tokless not installed", input: "maybe\n"},
		{name: "opencode v1", apply: "Tokless not installed", input: "n\n", opencode: true},
		{name: "redirect without provider", apply: "CODEX_HOME", input: "y\n", redirect: true},
		{name: "codex directory", apply: "outside --home", link: ".codex", version: "1.0.19"},
		{name: "codex config", apply: "outside --home", link: ".codex/config.toml", version: "1.0.19"},
		{name: "config directory", apply: "outside --home", link: ".config", version: "1.0.19"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			home, bin, outside := t.TempDir(), t.TempDir(), t.TempDir()
			t.Setenv("HOME", filepath.Dir(home))
			t.Setenv("PATH", bin)
			harness := "codex"
			if tc.opencode {
				harness = "opencode"
				if err := os.WriteFile(filepath.Join(bin, "opencode"), []byte("#!/bin/sh\necho 1.14.2\n"), 0700); err != nil {
					t.Fatal(err)
				}
			}
			if tc.redirect {
				t.Setenv("CODEX_HOME", outside)
			}
			if tc.link != "" {
				link, target := filepath.Join(home, tc.link), outside
				if tc.link == ".codex/config.toml" {
					target = filepath.Join(outside, "config.toml")
				}
				if err := os.MkdirAll(filepath.Dir(link), 0700); err != nil {
					t.Fatal(err)
				}
				if err := os.Symlink(target, link); err != nil {
					t.Fatal(err)
				}
			}
			if tc.version != "" {
				flags := "--agents\n--tools"
				if !tc.unsafe {
					flags += "\n--add\n--no-project\n--no-self-update"
				}
				script := `#!/bin/sh
case "$*" in
--version) echo ` + tc.version + `;;
--help) echo '` + flags + `';;
*) echo invoked > "$0.install";;
esac
`
				if err := os.WriteFile(filepath.Join(bin, "tokless"), []byte(script), 0700); err != nil {
					t.Fatal(err)
				}
			}
			args := []string{"install", "--home", home, "--with-tools", "--only", harness}
			installerStdin = strings.NewReader(tc.input)
			var out, stderr bytes.Buffer
			if tc.preview != "" {
				var preview struct {
					Toolchain struct {
						Ready    *bool    `json:"ready"`
						Blockers []string `json:"blockers"`
					} `json:"toolchain"`
				}
				if code := run(args, &out, &stderr); code != 1 {
					t.Fatalf("preview exit %d: %s", code, stderr.String())
				}
				if err := json.Unmarshal(out.Bytes(), &preview); err != nil {
					t.Fatal(err)
				}
				if ready := preview.Toolchain.Ready; ready == nil || *ready {
					t.Fatalf("expected ready=false: %s", out.String())
				}
				if !strings.Contains(strings.Join(preview.Toolchain.Blockers, " "), tc.preview) || strings.Contains(stderr.String(), prompt) {
					t.Fatalf("preview: %s%s", out.String(), stderr.String())
				}
				stderr.Reset()
				out.Reset()
			}
			if tc.apply != "" {
				if code := run(append(args, "--apply"), &out, &stderr); code != 1 || !strings.Contains(stderr.String(), tc.apply) {
					t.Fatalf("apply exit %d: %s%s", code, out.String(), stderr.String())
				}
				if tc.apply == "Tokless not installed" && !strings.Contains(stderr.String(), prompt) || tc.redirect && strings.Contains(stderr.String(), prompt) {
					t.Fatalf("unexpected prompt: %s", stderr.String())
				}
			}
			if _, err := os.Stat(filepath.Join(bin, "tokless.install")); !os.IsNotExist(err) {
				t.Fatalf("unexpected provider install: %v", err)
			}
			untouched := home
			if tc.link != "" {
				untouched = outside
			}
			if entries, err := os.ReadDir(untouched); err != nil || len(entries) != 0 {
				t.Fatalf("unexpected writes: %v, %v", entries, err)
			}
		})
	}
}
