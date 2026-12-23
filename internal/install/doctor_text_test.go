package install

import (
	"bytes"
	"strings"
	"testing"
)

func TestDoctorTextMixedEvidence(t *testing.T) {
	report := DoctorReport{
		Status: "fail",
		Checks: []DoctorCheck{
			{"PASS", "materialized-release", "Verbose success detail"},
			{"WARN", "managed-rule-block-stale", "Codex rules are stale. Run 'engentic install --apply'."},
			{"INFO", "safety-hook", "Pi has no safety hook."},
		},
		Toolchain: &ToklessVerification{Checks: []ToklessCheck{
			{Harness: "codex", Tool: "rtk", DoctorCheck: DoctorCheck{"PASS", "toolchain", "Configured (static check)."}},
			{Harness: "codex", Tool: "codegraph", Evidence: "/config.toml", DoctorCheck: DoctorCheck{"FAIL", "toolchain", "Expected wiring missing. Run Engentic setup and select this harness and tool."}},
			{Harness: "opencode", Tool: "projectmem", Evidence: "/config/\x1b[2J" + strings.Repeat("x", 80), DoctorCheck: DoctorCheck{"UNVERIFIED", "toolchain", "Cannot read configuration."}},
		}},
	}
	var out bytes.Buffer
	if err := report.WriteText(&out, 52); err != nil {
		t.Fatal(err)
	}
	for _, token := range []string{
		"Engentic doctor | FAIL", "Runtime availability is unverified.", "1 WARN",
		"1 FAIL, 1 UNVERIFIED, 1 PASS", "INFO Pi has no safety hook.", "Attention",
		"WARN managed rule block stale", "engentic install --apply", "FAIL codex / codegraph",
		"Run Engentic setup", "Config: /config.toml", "UNVERIFIED opencode / projectmem",
	} {
		if !strings.Contains(strings.Join(strings.Fields(out.String()), " "), token) {
			t.Errorf("missing %q in\n%s", token, &out)
		}
	}
	for _, unwanted := range []string{"Verbose success detail", "\x1b"} {
		if strings.Contains(out.String(), unwanted) {
			t.Errorf("unexpected %q in\n%s", unwanted, &out)
		}
	}
	for _, line := range strings.Split(out.String(), "\n") {
		if len(line) > 52 {
			t.Errorf("line exceeds width: %q", line)
		}
	}
}
