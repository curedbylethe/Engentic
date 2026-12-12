package workflow

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const validLog = `# Decisions

## D-1 (2026-12-12): Store movements as JSON lines

Decision: one JSON array per line

## D-2 (2026-12-13): Use SQLite

Supersedes: D-1
Decision: SQLite with indexed balances
`

func TestCheckDecisions(t *testing.T) {
	checkDiagnostics(t, CheckDecisions(validLog))
	checkDiagnostics(t, CheckDecisions("# Decisions\n"))
	cases := map[string]string{
		"# Notes\n": "first line must be",
		"# Decisions\n\n## D-2 (2026-12-12): Late\n":                        "expected D-1",
		"# Decisions\n\n## D-1 (2026-12-12): A\n\n## D-1 (2026-12-12): B\n": "D-1: expected D-2",
		"# Decisions\n\n## D-1 (2026-13-40): A\n":                           "invalid date",
		"# Decisions\n\n## Decision one\n":                                  "heading must be",
		"# Decisions\n\n## D-1 (2026-12-12): A\nSupersedes: D-1\n":          "not an earlier entry",
		"# Decisions\n\n## D-1 (2026-12-12): A\nSupersedes: D-4\n":          "not an earlier entry",
		"# Decisions\n\n## D-1 (2026-12-12): A\nSupersedes: one\n":          "invalid Supersedes reference",
		validLog + "\n## D-3 (2026-12-14): Again\nSupersedes: D-1\n":        "D-1 is already superseded by D-2",
	}
	for text, want := range cases {
		checkDiagnostics(t, CheckDecisions(text), want)
	}
}

func TestCurrentDecisions(t *testing.T) {
	entries, problems := ParseDecisions(validLog)
	checkDiagnostics(t, problems)
	current := CurrentDecisions(entries)
	if len(current) != 1 || current[0].ID != 2 || !strings.Contains(current[0].Text, "Supersedes: D-1") {
		t.Fatalf("current = %+v", current)
	}
}

func TestAppendDecisionKeepsEarlierBytes(t *testing.T) {
	path := filepath.Join(t.TempDir(), "DECISIONS.md")
	id, err := AppendDecision(path, NewDecision{Date: "2026-12-12", Title: "Store as JSON lines",
		Decision: "one JSON\narray per line", Rejected: "TSV"})
	if err != nil || id != 1 {
		t.Fatalf("first append = %d, %v", id, err)
	}
	before, _ := os.ReadFile(path)
	if id, err = AppendDecision(path, NewDecision{Date: "2026-12-13", Title: "Use SQLite",
		Decision: "SQLite", Evidence: "0.14 s", Supersedes: []int{1}}); err != nil || id != 2 {
		t.Fatalf("second append = %d, %v", id, err)
	}
	after, _ := os.ReadFile(path)
	if !strings.HasPrefix(string(after), string(before)) {
		t.Fatalf("earlier bytes changed:\n%s", after)
	}
	checkDiagnostics(t, CheckDecisions(string(after)))
	if !strings.Contains(string(after), "Decision: one JSON array per line\nRejected: TSV\n") {
		t.Fatalf("fields not written on one line each:\n%s", after)
	}

	for _, bad := range []NewDecision{
		{Date: "2026-12-14", Title: "Again", Decision: "x", Supersedes: []int{1}}, // already superseded
		{Date: "2026-12-14", Title: "Missing", Decision: "x", Supersedes: []int{9}},
		{Date: "2026-12-14", Title: "", Decision: "x"},
		{Date: "2026-12-14", Title: "two\nlines", Decision: "x"},
		{Date: "today", Title: "Date", Decision: "x"},
	} {
		if _, err := AppendDecision(path, bad); err == nil {
			t.Errorf("AppendDecision(%+v) succeeded", bad)
		}
	}
	unchanged, _ := os.ReadFile(path)
	if string(unchanged) != string(after) {
		t.Fatal("a refused append changed the log")
	}

	identityTestWrite(t, path, "# Notes\n")
	if _, err := AppendDecision(path, NewDecision{Date: "2026-12-14", Title: "t", Decision: "d"}); err == nil {
		t.Fatal("appended to an invalid log")
	}
}

func TestCheckPlanValidatesNamespaceDecisions(t *testing.T) {
	namespace := filepath.Join(t.TempDir(), "repo-"+strings.Repeat("a", 12))
	dir := filepath.Join(namespace, "issue-1")
	identityTestWrite(t, filepath.Join(dir, "README.md"), planHeader+noArtifacts+"## Stages\n- STAGE-01-a.md\n")
	writePlanStage(t, dir, "01-a", "none", "- a", "\n- c")
	checkDiagnostics(t, CheckPlan(dir, ""))
	identityTestWrite(t, filepath.Join(namespace, "DECISIONS.md"), validLog)
	checkDiagnostics(t, CheckPlan(dir, ""))
	identityTestWrite(t, filepath.Join(namespace, "DECISIONS.md"), validLog+"\n## D-5 (2026-12-14): Skip\n")
	checkDiagnostics(t, CheckPlan(dir, ""), "DECISIONS.md (namespace): D-5: expected D-3")
}
