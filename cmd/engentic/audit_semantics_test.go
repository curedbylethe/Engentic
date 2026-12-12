package main

import (
	"bytes"
	"encoding/json"
	"testing"

	"github.com/curedbylethe/Engentic/internal/audit"
)

func TestAuditCleanHome(t *testing.T) {
	args := []string{"--home", t.TempDir()}
	var stdout, stderr bytes.Buffer
	if status := runAudit(args, &stdout, &stderr); status != 0 || !bytes.Contains(stdout.Bytes(), []byte("Static config checks only.")) {
		t.Fatalf("audit returned %d: %s %s", status, &stdout, &stderr)
	}
	stdout.Reset()
	if status := runAudit(append(args, "--json"), &stdout, &stderr); status != 0 {
		t.Fatalf("audit --json returned %d: %s", status, &stderr)
	}
	var report audit.HarnessReport
	if err := json.Unmarshal(stdout.Bytes(), &report); err != nil {
		t.Fatal(err)
	}
	if len(report.Harnesses) == 0 || report.Failed() {
		t.Errorf("unexpected clean report: %+v", report)
	}
}
