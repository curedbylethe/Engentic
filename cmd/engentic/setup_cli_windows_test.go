package main

import (
	"bufio"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

func TestWindowsSetupUserPathSmoke(t *testing.T) {
	// This test temporarily writes the current user's registry PATH. Run it
	// only on a disposable Windows CI runner with a built CLI.
	source := os.Getenv("ENGENTIC_WINDOWS_SETUP_SMOKE_EXE")
	if source == "" {
		t.Skip("requires a disposable Windows runner and the built CLI")
	}
	pwsh, err := exec.LookPath("pwsh")
	if err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", setupTestHarnessPath(t, "codex"))
	home := t.TempDir()
	cli := setupCLIForHome(home)
	cli.apply = func() error { return installWindowsCLI(source, cli.destination) }

	key, _, err := registry.CreateKey(registry.CURRENT_USER, "Environment", registry.QUERY_VALUE|registry.SET_VALUE)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { key.Close() })
	original, kind, err := key.GetStringValue("Path")
	if err != nil && !errors.Is(err, registry.ErrNotExist) {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		var restoreErr error
		switch kind {
		case registry.EXPAND_SZ:
			restoreErr = key.SetExpandStringValue("Path", original)
		case registry.SZ:
			restoreErr = key.SetStringValue("Path", original)
		default:
			restoreErr = key.DeleteValue("Path")
		}
		if restoreErr != nil {
			t.Errorf("restore user PATH: %v", restoreErr)
		}
	})

	const initialPath = `%SystemRoot%\System32;C:\Unrelated Tools`
	if err := key.SetExpandStringValue("Path", initialPath); err != nil {
		t.Fatal(err)
	}
	assertUserPath := func(want string) {
		t.Helper()
		value, kind, err := key.GetStringValue("Path")
		if err != nil || kind != registry.EXPAND_SZ || value != want {
			t.Fatalf("user PATH = %q, type %d, error %v; want %q (REG_EXPAND_SZ)", value, kind, err, want)
		}
	}
	run := func(input string) {
		t.Helper()
		var out, stderr strings.Builder
		if code := runSetup(home, bufio.NewReader(strings.NewReader(input)), &out, &stderr, setupChoices, cli); code != 0 {
			t.Fatalf("setup exited %d: %s", code, &stderr)
		}
		preview, after, found := strings.Cut(out.String(), "Apply these setup changes? [y/N]: ")
		if !found || !strings.Contains(preview, cli.destination+" and add its folder to your user PATH.") ||
			strings.Contains(preview, "[y/N]") || strings.Contains(after, "[y/N]") {
			t.Fatalf("expected the PATH change in the single setup confirmation:\n%s", &out)
		}
	}
	run("1\n\nn\n")
	assertUserPath(initialPath)
	run("1\n\n") // End of input at the confirmation also cancels setup.
	assertUserPath(initialPath)
	if _, err := os.Stat(cli.destination); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("declining or canceling installed the CLI: %v", err)
	}
	if _, err := os.Stat(filepath.Join(home, ".codex", "AGENTS.md")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("declining or canceling installed harness rules: %v", err)
	}

	dir := filepath.Dir(cli.destination)
	run("1\n\ny\n")
	assertUserPath(initialPath + ";" + dir)
	run("1\n\ny\n")
	assertUserPath(initialPath + ";" + dir)

	// A repeated setup also recognizes a quoted, case-varied directory with
	// a trailing separator and preserves the exact existing registry value.
	equivalent := initialPath + `;"` + strings.ToUpper(dir) + `\"`
	if err := key.SetExpandStringValue("Path", equivalent); err != nil {
		t.Fatal(err)
	}
	run("1\n\ny\n")
	assertUserPath(equivalent)
	if err := key.SetExpandStringValue("Path", initialPath+";"+dir); err != nil {
		t.Fatal(err)
	}

	// Model a new Windows session: obtain a fresh environment from the
	// user's token without inheriting the test process's PATH.
	var token windows.Token
	if err := windows.OpenProcessToken(windows.CurrentProcess(), windows.TOKEN_QUERY|windows.TOKEN_DUPLICATE, &token); err != nil {
		t.Fatal(err)
	}
	defer token.Close()
	env, err := token.Environ(false)
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(pwsh, "-NoProfile", "-NonInteractive", "-Command", `
$ErrorActionPreference = 'Stop'
$resolved = (Get-Command engentic -CommandType Application).Source
if ($resolved -ne $env:EXPECTED_ENGENTIC) { throw "Resolved unexpected binary: $resolved" }
$version = engentic --version
if ($LASTEXITCODE -ne 0 -or $version -ne $env:EXPECTED_ENGENTIC_VERSION) { throw "Unexpected version: $version" }
engentic doctor
exit $LASTEXITCODE
`)
	version, err := exec.Command(source, "--version").Output()
	if err != nil {
		t.Fatal(err)
	}
	cmd.Dir = home
	cmd.Env = append(env, "USERPROFILE="+home, "EXPECTED_ENGENTIC="+cli.destination,
		"EXPECTED_ENGENTIC_VERSION="+strings.TrimSpace(string(version)))
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("engentic in a fresh PowerShell session: %v\n%s", err, out)
	}
	t.Log("fresh PowerShell resolved engentic and ran --version and doctor")
}
