package main

import (
	"bytes"
	"flag"
	"io"
	"os"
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
		{"unported command", []string{"install", "--dry-run"}, 1, ""},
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
		dirs, err := parseValidateFlags(flags, test.args, 1)
		if err != nil || len(dirs) != 1 || dirs[0] != test.dir || *root != test.root {
			t.Errorf("parseValidateFlags(%q) = %q, %q, %v; want %q, %q, nil", test.args, dirs, *root, err, test.dir, test.root)
		}
	}
}
