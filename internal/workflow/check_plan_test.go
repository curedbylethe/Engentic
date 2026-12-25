package workflow

import (
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

const planHeader = "Repo: git@github.com:o/r.git\nIssue: #1\n"
const noArtifacts = "Gaps: none\nOpen questions: none\n"

func writePlanStage(t *testing.T, dir, id, deps, scope, context string) {
	t.Helper()
	body := fmt.Sprintf(`# Stage %.2s
requires: %s
## Scope
%s
## Acceptance criteria covered
- a
## Dependencies
- d
## Gaps resolved here
- g
## Context%s
## Verification
- v
## What the agent must not do
- x
## Definition of done
- d
## Open questions carried
- o
`, id, deps, scope, context)
	identityTestWrite(t, filepath.Join(dir, "STAGE-"+id+".md"), body)
}

func checkDiagnostics(t *testing.T, got []string, want ...string) {
	t.Helper()
	if len(want) == 0 && len(got) != 0 {
		t.Fatalf("unexpected diagnostics: %v", got)
	}
	all := strings.Join(got, "\n")
	for _, part := range want {
		if !strings.Contains(all, part) {
			t.Errorf("missing %q in %v", part, got)
		}
	}
}

func TestCheckPlanReadme(t *testing.T) {
	dir := t.TempDir()
	writePlanStage(t, dir, "01-a", "none", "- a", "\n- c")
	check := func(body string, want ...string) {
		t.Helper()
		identityTestWrite(t, filepath.Join(dir, "README.md"), body)
		got := CheckPlan(dir, "")
		if len(got) != len(want) {
			t.Fatalf("README %q: got %v, want %v", body, got, want)
		}
		checkDiagnostics(t, got, want...)
	}
	check("Repo-ID: " + strings.Repeat("a", 40) + "\nIssue: #1\n" + noArtifacts)
	check("Repo-ID: bad\nIssue: #1\n"+noArtifacts, "invalid 'Repo-ID:'")
	header := planHeader + "Stages: STAGE-01\n"
	check(header + "Gaps: none\nOpen questions: None.\n")
	check(planHeader + noArtifacts + "- [Stage 01](STAGE-01-a.md)\n")
	check(planHeader + noArtifacts + "- [Stage 01](STAGE-01-a.md), done\n")
	check(planHeader + "Stage status: tracked\n" + noArtifacts + "- [Stage 01](STAGE-01-a.md), pending\n")
	check(header+"Open questions: none\nWe found none of the gaps: none.\n", "GAPS.md")
	check(header+"Gaps: none\n", "OPEN-QUESTIONS.md")
	check(header+"Open questions:\n\nNone of the migration decisions are resolved.\n", "GAPS.md", "OPEN-QUESTIONS.md")
	for _, file := range []string{"GAPS.md", "OPEN-QUESTIONS.md"} {
		identityTestWrite(t, filepath.Join(dir, file), "# Notes\n")
	}
	check(header)
	check(header+noArtifacts, "GAPS.md exists but README says 'Gaps: none'; delete the README line", "OPEN-QUESTIONS.md exists")
}

func TestCheckPlanBranch(t *testing.T) {
	dir := t.TempDir()
	identityTestWrite(t, filepath.Join(dir, "README.md"), planHeader+noArtifacts)
	writePlanStage(t, dir, "01-a", "none", "- a", "\n- c")
	checkDiagnostics(t, CheckPlan(dir, ""))
	path := filepath.Join(dir, "BRANCH")
	for _, tc := range []struct{ content, problem string }{
		{"fix/login\r\n", ""},
		{"Branch: fix/login", "invalid Git branch name"},
		{"", "empty"},
		{"\ufefffeat/x\n", "leading UTF-8 byte order mark"},
	} {
		identityTestWrite(t, path, tc.content)
		got := CheckPlan(dir, "")
		if tc.problem == "" {
			checkDiagnostics(t, got)
		} else {
			checkDiagnostics(t, got, path, tc.problem, "Write only the branch name on one line.")
		}
	}
}

func TestCheckPlanDependencies(t *testing.T) {
	dir := t.TempDir()
	identityTestWrite(t, filepath.Join(dir, "README.md"), planHeader+noArtifacts)
	stage := func(id, deps, scope string) {
		t.Helper()
		writePlanStage(t, dir, id, deps, scope, "\n- c")
	}
	const owner = "`shared.py` exclusive"
	stage("01-a", "stage 02", owner)
	stage("02-b", "stage 01", owner)
	checkDiagnostics(t, CheckPlan(dir, ""), "Cyclic stage dependency")
	stage("01-a", "none", owner)
	stage("02-b", "none", owner)
	checkDiagnostics(t, CheckPlan(dir, ""), "exclusive file ownership conflict")
	stage("01-a", "none", "`core.py` exclusive")
	stage("02-b", "STAGE-01", "`mid.py` shared")
	stage("03-c", "stage 2", "`core.py` exclusive")
	checkDiagnostics(t, CheckPlan(dir, ""))
	stage("03-c", "stages 1, 2", "`core.py` exclusive")
	checkDiagnostics(t, CheckPlan(dir, ""))
	stage("04-d", "none", "`mid.py` shared")
	checkDiagnostics(t, CheckPlan(dir, ""), "shared file ownership conflict on 'mid.py'")
}

func TestCheckPlanInvalidDependencies(t *testing.T) {
	dir := t.TempDir()
	identityTestWrite(t, filepath.Join(dir, "README.md"), planHeader+noArtifacts+"## Stages\n- STAGE-01-alpha.md\n")
	for _, tc := range []struct{ dep, want string }{
		{"stage 99", "unknown dependency STAGE-99"},
		{"stage 1", "self-dependency on STAGE-01"},
		{"banana", "Malformed dependency declaration"},
	} {
		writePlanStage(t, dir, "01-alpha", tc.dep, "`a.py` exclusive", "\n- c")
		checkDiagnostics(t, CheckPlan(dir, ""), tc.want)
	}
	writePlanStage(t, dir, "01-alpha", "none", "`a.py` exclusive", "\n- c")
	writePlanStage(t, dir, "01-beta", "none", "`b.py` exclusive", "\n- c")
	checkDiagnostics(t, CheckPlan(dir, ""), "Duplicate stage ID STAGE-01")
}

func TestCheckPlanIndexAndReciprocity(t *testing.T) {
	dir := t.TempDir()
	readme := filepath.Join(dir, "README.md")
	header := planHeader + noArtifacts + "## Stages\n"
	identityTestWrite(t, readme, header+"- STAGE-00 omitted (no prerequisites)\n- STAGE-01-a.md\n- STAGE-02-b.md\n")
	const a = "`./src//app.py` shared"
	const b = "`src/app.py` shared"
	writePlanStage(t, dir, "01-a", "none; required by: stage 2.", a, "\n- c")
	writePlanStage(t, dir, "02-b", "stage 1; required by: none.", b, "\n- c")
	checkDiagnostics(t, CheckPlan(dir, ""))
	writePlanStage(t, dir, "01-a", "none; required by: none.", a, "\n- c")
	checkDiagnostics(t, CheckPlan(dir, ""), "Reciprocal dependency mismatch")
	writePlanStage(t, dir, "02-b", "none; required by: none.", b, "\n- c")
	checkDiagnostics(t, CheckPlan(dir, ""), "shared file ownership conflict on 'src/app.py'")
	identityTestWrite(t, readme, header+"- STAGE-01-a.md\n- STAGE-03-missing.md\n")
	checkDiagnostics(t, CheckPlan(dir, ""), "STAGE-03-missing.md", "missing STAGE-02")
}

func TestCheckPlanCitations(t *testing.T) {
	dir, repo := t.TempDir(), t.TempDir()
	identityTestWrite(t, filepath.Join(dir, "README.md"), planHeader+noArtifacts)
	for _, file := range []string{"pkg/tool.py", "notes/other.md", "blocker.py"} {
		identityTestWrite(t, filepath.Join(repo, file), "")
	}
	t.Chdir(t.TempDir())
	identityTestWrite(t, "contracts/PLAN-FORMAT.md", "")
	writePlanStage(t, dir, "01-a", "none", "`gone/thing.py` exclusive", "\n")
	checkDiagnostics(t, CheckPlan(dir, ""))
	got := CheckPlan(dir, repo)
	if len(got) != 1 {
		t.Fatalf("expected one missing scope citation: %v", got)
	}
	checkDiagnostics(t, got, "STAGE-01-a.md", "gone/thing.py", "does not resolve")
	for _, tc := range []struct{ name, context, want string }{
		{"locators and new file", "\n- `pkg/tool.py:12`\n- `pkg/tool.py#L1-L4`\n- `notes/new.md`", ""},
		{"long heading", " the implementing agent needs\n- `gone/ctx.py`", "gone/ctx.py"},
		{"file parent", "\n- `blocker.py/inner.py`", "blocker.py/inner.py"},
		{"ignored forms", "\n- `https://example.com/gone/url.py`\n- `<plan-root>/gone/placeholder.py`\n- `gone/*.py`\n- `/gone/abs.py`\n- `~/gone/home.py`\n- `../outside.py`\n- `C:/gone/drive.py`\n- `pkg/tool.py`", ""},
		{"later heading", "\n## Later\n- `gone/after.py`", ""},
		{"two paths", "\n- `pkg/tool.py` and `gone/two.py`", "gone/two.py"},
		{"duplicate", "\n- `gone/dup.py` exclusive to this stage.", "gone/dup.py"},
		{"after fence", "\n```bash\n# deploy note\n```\n- `gone/after_fence.py`", "gone/after_fence.py"},
		{"working directory", "\n- `contracts/PLAN-FORMAT.md`", "contracts/PLAN-FORMAT.md"},
		{"commands", "\n- `./install.sh --dry-run --home /tmp/test`\n- `./pkg/tool.py check-plan plans/demo`\n- `./pkg/tool.py`", ""},
		{"spaces", "\n- `./space dir/file.md`", "space dir/file.md"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			writePlanStage(t, dir, "01-a", "none", "`pkg/tool.py` exclusive to this stage.", tc.context)
			got := CheckPlan(dir, repo)
			if tc.want == "" {
				checkDiagnostics(t, got)
				return
			}
			if len(got) != 1 {
				t.Fatalf("expected one diagnostic for %s: %v", tc.want, got)
			}
			checkDiagnostics(t, got, tc.want)
		})
	}
}

func TestCheckPlanMissingReadme(t *testing.T) {
	dir := t.TempDir()
	writePlanStage(t, dir, "01-a", "none", "`gone/thing.py` exclusive to this stage.", "\n`absent/place.go:2`")
	got := CheckPlan(dir, "")
	checkDiagnostics(t, got, "Missing required plan file: README.md")
	if strings.Contains(strings.Join(got, "\n"), "README.md missing") {
		t.Fatalf("checked missing README headers: %v", got)
	}
	readme := filepath.Join(dir, "README.md")
	identityTestWrite(t, readme, "")
	checkDiagnostics(t, CheckPlan(dir, ""), "README.md missing 'Issue:' header")
	identityTestWrite(t, readme, planHeader+noArtifacts)
	checkDiagnostics(t, CheckPlan(dir, ""))
	checkDiagnostics(t, CheckPlan(dir, t.TempDir()), "gone/thing.py", "absent/place.go")
}

func TestCheckPlanResearchLinks(t *testing.T) {
	root := t.TempDir()
	namespace := filepath.Join(root, "repo-0123456789ab")
	dir := filepath.Join(namespace, "issue-1")
	reports := filepath.Join(namespace, "RESEARCH")
	identityTestWrite(t, filepath.Join(reports, "current.md"), "Status: current\n")
	identityTestWrite(t, filepath.Join(reports, "superseded.md"), "Status: superseded by current\n")
	identityTestWrite(t, filepath.Join(reports, "missing-extra.md"), "Status: current\n")
	identityTestWrite(t, filepath.Join(namespace, "outside.md"), "Status: current\n")
	if err := os.Mkdir(filepath.Join(reports, "directory.md"), 0755); err != nil {
		t.Fatal(err)
	}
	writePlanStage(t, dir, "01-a", "none", "- a", "\n- c")
	body := planHeader + noArtifacts +
		"Research: current\r\nResearch: missing\nResearch: superseded\nResearch: directory\n" +
		"Research: ../outside\nResearch: bad\x1b[31m\u0085slug\n"
	readme := filepath.Join(dir, "README.md")
	identityTestWrite(t, readme, body)
	want := []string{
		"README.md: no saved report for Research: missing",
		"README.md: no saved report for Research: directory",
		"README.md: invalid research slug '../outside'",
		`README.md: invalid research slug 'bad\x1b[31m\x85slug'`,
	}
	if got := CheckPlanResearchLinks(dir); !slices.Equal(got, want) {
		t.Errorf("research warnings = %q, want %q", got, want)
	}
	checkDiagnostics(t, CheckPlan(dir, ""))

	identityTestWrite(t, readme, planHeader+noArtifacts)
	checkDiagnostics(t, CheckPlanResearchLinks(dir))
	legacy := filepath.Join(root, "legacy", "issue-1")
	identityTestWrite(t, filepath.Join(legacy, "README.md"), body)
	checkDiagnostics(t, CheckPlanResearchLinks(legacy))
}
