package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCLIHelp(t *testing.T) {
	for _, test := range []struct {
		args, want []string
	}{
		{[]string{"--help"}, []string{"install", "uninstall", "rollback", "doctor", "audit", "validate", "init"}},
		{[]string{"install", "--help"}, []string{"--apply", "--link-bin"}},
		{[]string{"init", "--help"}, []string{"--root", "--apply"}},
	} {
		t.Run(strings.Join(test.args, " "), func(t *testing.T) {
			var out, stderr strings.Builder
			if code := run(test.args, &out, &stderr); code != 0 {
				t.Fatalf("exit %d: %s", code, stderr.String())
			}
			for _, word := range test.want {
				if !strings.Contains(out.String(), word) {
					t.Errorf("help missing %q in %q", word, out.String())
				}
			}
		})
	}
}

func TestCLIUnknownCommand(t *testing.T) {
	var out, stderr strings.Builder
	code := run([]string{"bogus"}, &out, &stderr)
	msg := stderr.String()
	if code != 2 || !strings.Contains(msg, "bogus") || !(strings.Contains(msg, "invalid choice") || strings.Contains(msg, "unknown command")) {
		t.Fatalf("exit %d: %s", code, msg)
	}
}

func TestCLIInitRefusesEmptyProposal(t *testing.T) {
	root := t.TempDir()
	initResult(t, root, 0)
	bad := initFile(t, root, "bad.json", "")
	refusal := initResult(t, root, 1, "--apply", bad)
	if reason, _ := refusal["reason"].(string); refusal["status"] != "refused" || reason == "" {
		t.Fatal(refusal)
	}
}

func TestCLIInitEnrichesNoOverlayProposal(t *testing.T) {
	root, dir := t.TempDir(), t.TempDir()
	proposal := initResult(t, root, 0)
	initEqual(t, "status", proposal["status"], "no-overlay-needed")
	file := initFile(t, dir, "original.json", initJSON(t, proposal))
	const text = "## Verification\n\n- Gate: make check\n"
	overlay := initFile(t, dir, "overlay.md", text)
	prepared := initResult(t, root, 0, "--prepare", file, "--overlay-file", overlay)
	initEqual(t, "status", prepared["status"], "proposed")
	initFile(t, dir, "original.json", initJSON(t, prepared))
	initCommand(t, root, 0, "--apply", file)
	applied, err := os.ReadFile(filepath.Join(root, ".agents", "workflow.md"))
	if err != nil {
		t.Fatal(err)
	}
	initEqual(t, "applied overlay", string(applied), text)
}
