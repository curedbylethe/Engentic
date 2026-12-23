package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/install"
)

func TestDoctorOutputContract(t *testing.T) {
	home := t.TempDir()
	t.Setenv("PATH", home)
	ownership := filepath.Join(home, "ownership.json")
	options := []string{"--home", home, "--only", "codex", "--ownership-file", ownership}
	invoke := func(code int, args ...string) (string, string) {
		t.Helper()
		var out, errOut bytes.Buffer
		if got := run(append(args, options...), &out, &errOut); got != code {
			t.Fatalf("%v: exit %d, want %d\n%s\n%s", args, got, code, &out, &errOut)
		}
		return out.String(), errOut.String()
	}
	checkFormats := func(code int, status string, wantText ...string) {
		t.Helper()
		report, err := install.RunDoctorWithOptions(install.DoctorOptions{
			Home: home, Only: []string{"codex"}, OwnershipPath: ownership,
		})
		if err != nil || report.Status != status {
			t.Fatalf("want %s report, got %+v, %v", status, report, err)
		}
		var expected bytes.Buffer
		enc := json.NewEncoder(&expected)
		enc.SetEscapeHTML(false)
		enc.SetIndent("", "  ")
		if err := enc.Encode(report); err != nil {
			t.Fatal(err)
		}
		for _, args := range [][]string{{"doctor"}, {"doctor", "--json"}, {"install", "--doctor"}} {
			if out, errOut := invoke(code, args...); out != expected.String() || errOut != "" {
				t.Fatalf("%v: unexpected JSON or stderr\n%s\n%s", args, out, errOut)
			}
		}
		out, errOut := invoke(code, "doctor", "--text")
		if !strings.Contains(out, "ENGENTIC / DOCTOR") || errOut != "" {
			t.Fatalf("text report missing or wrote stderr\n%s\n%s", out, errOut)
		}
		for _, token := range wantText {
			if !strings.Contains(strings.Join(strings.Fields(out), " "), token) {
				t.Fatalf("text report lacks %q\n%s", token, out)
			}
		}
	}

	checkFormats(1, "fail", "Installation requires attention", "Ownership manifest is missing", "engentic install --apply", "Not checked",
		"Keep --home, --only, --ownership-file when running installer recovery commands.")
	if out, _ := invoke(1, "doctor", "--text"); !strings.Contains(out, "Keep --home, --only, --ownership-file when running installer recovery commands.\n") {
		t.Fatalf("redirected text wraps recovery guidance:\n%s", out)
	}
	invoke(0, "install", "--apply")
	checkFormats(0, "ok", "Installation is healthy", "Managed rules & skills", "passed", "No integration expected")
	codexDir := filepath.Join(home, ".codex")
	t.Setenv("CODEX_HOME", codexDir)
	if err := os.WriteFile(filepath.Join(codexDir, "config.toml"), []byte("["), 0600); err != nil {
		t.Fatal(err)
	}
	if err := install.RecordToklessExpectation(ownership, map[string]string{"codex": "codex"},
		[]string{"codegraph"}, "1.0", "applied", "applied"); err != nil {
		t.Fatal(err)
	}
	checkFormats(1, "incomplete", "Installation is partially verified", "Cannot read or parse configuration", "Harness codex", "Tool codegraph")
	out, errOut := invoke(2, "doctor", "--json", "--text")
	if out != "" || !strings.Contains(errOut, "--json and --text are mutually exclusive") {
		t.Fatalf("unexpected conflicting flags output\n%s\n%s", out, errOut)
	}
	out, errOut = invoke(1, "doctor", "--verbose")
	if errOut != "" || !strings.Contains(out, "FULL DETAILS") {
		t.Fatalf("missing forced verbose text\n%s\n%s", out, errOut)
	}
	out, errOut = invoke(2, "doctor", "--json", "--verbose")
	if out != "" || !strings.Contains(errOut, "--json and --verbose are mutually exclusive") {
		t.Fatalf("unexpected conflicting flags output\n%s\n%s", out, errOut)
	}
	out, errOut = invoke(0, "doctor", "--help")
	if errOut != "" || !strings.Contains(out, "[--json | --text] [--verbose]") ||
		!strings.Contains(out, "default when stdout is a terminal") || !strings.Contains(out, "Hook notes cover managed harnesses.") {
		t.Fatalf("incomplete help\n%s\n%s", out, errOut)
	}
	if err := os.WriteFile(ownership, []byte(`{"version":`), 0600); err != nil {
		t.Fatal(err)
	}
	checkFormats(1, "fail", "Cannot read ownership manifest", "unexpected EOF")
	out, _ = invoke(1, "doctor", "--text")
	if !strings.Contains(out, ownership+"\n") || strings.Contains(out, "installer recovery commands") {
		t.Fatalf("missing manifest path or unexpected recovery prompt:\n%s", out)
	}
}
