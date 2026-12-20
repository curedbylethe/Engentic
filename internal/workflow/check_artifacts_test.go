package workflow

import (
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func TestLintUpstreamUnicodeBoundaries(t *testing.T) {
	got := LintUpstream("SHA-256 éFOO-1 FOO-2é xPREVIEW-2\u2028~/tmp STAGE-12 CUR-42 /home/a")
	want := []string{
		"line 1: forbidden local/internal token 'REVIEW-'",
		"line 2: forbidden local/internal token '~/'",
		"line 2: forbidden local/internal token 'STAGE-1'",
		"line 2: forbidden local/internal token 'CUR-42'",
		"line 2: forbidden local/internal token '/home/'",
	}
	if !slices.Equal(got, want) {
		t.Fatalf("LintUpstream() = %q, want %q", got, want)
	}
}

func TestCheckSkillsFrontmatterDiagnostics(t *testing.T) {
	dir := t.TempDir()
	alpha := filepath.Join(dir, "alpha")
	beta := filepath.Join(dir, "beta")
	for _, path := range []string{alpha, beta} {
		if err := os.Mkdir(path, 0755); err != nil {
			t.Fatal(err)
		}
	}
	first := filepath.Join(alpha, "SKILL.md")
	second := filepath.Join(beta, "SKILL.md")
	if err := os.WriteFile(first, []byte("---\r\nname: alpha\r\ndescription: >\r\n  description\r\n---\r\n"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(second, []byte("---\nname: 'alpha'\n---\n"), 0644); err != nil {
		t.Fatal(err)
	}
	got := CheckSkills(dir + "/./")
	want := []string{
		second + ": frontmatter name 'alpha' != directory 'beta'",
		second + ": duplicate skill name 'alpha'",
		second + ": missing frontmatter 'description'",
	}
	if !slices.Equal(got, want) {
		t.Fatalf("CheckSkills() = %q, want %q", got, want)
	}
}

func TestValidateArtifactReportsAllHandoffDiagnosticsInOrder(t *testing.T) {
	got := ValidateArtifact("handoff", map[string]any{
		"repo": "\x1c", "branch": "branch", "head_sha": "", "active_stage": "stage",
		"verification_status": "unknown", "next_exact_step": "proceed",
		"completed_commits": []any{"ok", false},
	})
	want := []string{
		"handoff.repo must be a non-empty string",
		"handoff.head_sha must be a non-empty string",
		"handoff.head_sha must be a 7-40 char lowercase hex SHA",
		"handoff.verification_status must be one of pass|fail|partial|not_run",
		"handoff.completed_commits must be a list of strings",
	}
	if !slices.Equal(got, want) {
		t.Fatalf("ValidateArtifact() = %q, want %q", got, want)
	}
}

func TestLintUpstreamPublicAndLocalTokens(t *testing.T) {
	for _, clean := range []string{"Verified SHA-256 and UTF-8 handling in PR #12.\n", "Ship SHA-256 support.\n"} {
		checkDiagnostics(t, LintUpstream(clean))
	}
	if got := LintUpstream("See ~/local and /Users/alice/foo plus REVIEW-abc123.md and CUR-42.\n"); len(got) < 4 {
		t.Errorf("local diagnostics = %v", got)
	}
	checkDiagnostics(t, LintUpstream("Use STAGE-01 from OPEN-QUESTIONS.md.\n"), "STAGE-0", "OPEN-QUESTIONS")
}

func TestRepositorySkills(t *testing.T) {
	checkDiagnostics(t, CheckSkills(filepath.Join("..", "..", "skills")))
}

func TestCheckSkillsDeprecatedAliases(t *testing.T) {
	writeSkill := func(root, name, content string) string {
		t.Helper()
		dir := filepath.Join(root, name)
		if err := os.MkdirAll(dir, 0755); err != nil {
			t.Fatal(err)
		}
		path := filepath.Join(dir, "SKILL.md")
		if err := os.WriteFile(path, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}
		return path
	}

	dir := t.TempDir()
	writeSkill(dir, "engentic-review", "---\nname: engentic-review\ndescription: Review changes.\n---\n")
	writeSkill(dir, "review-plan", "---\nname: review-plan\ndescription: Deprecated alias.\nmetadata:\n  deprecated: \"true\"\n  canonical: engentic-review\n---\n")
	writeSkill(dir, "legacy-top", "---\nname: legacy-top\ndescription: Deprecated alias.\ndeprecated: true\ncanonical: engentic-review\n---\n")
	writeSkill(dir, "nested-ignored", "---\nname: nested-ignored\ndescription: Non-deprecated with nested metadata.\nmetadata:\n  nested:\n    deprecated: true\n---\n")
	writeSkill(dir, "nested-canonical-ignored", "---\nname: nested-canonical-ignored\ndescription: Valid deprecated alias with nested metadata.\nmetadata:\n  deprecated: \"true\"\n  canonical: engentic-review\n  nested:\n    canonical: does-not-exist\n---\n")
	checkDiagnostics(t, CheckSkills(dir))

	missing := writeSkill(dir, "missing-target", "---\nname: missing-target\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n---\n")
	self := writeSkill(dir, "self-alias", "---\nname: self-alias\ndescription: Old.\nmetadata:\n  deprecated: true\n  canonical: self-alias\n---\n")
	absent := writeSkill(dir, "absent-target", "---\nname: absent-target\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: engentic-nope\n---\n")
	chain := writeSkill(dir, "chain-alias", "---\nname: chain-alias\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: review-plan\n---\n")
	tabComment := writeSkill(dir, "tab-comment", "---\nname: tab-comment\ndescription: Old.\nmetadata:\n  deprecated: true\t# note\n---\n")
	mixedOverride := writeSkill(dir, "mixed-override", "---\nname: mixed-override\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: \"\"\ndeprecated: \"false\"\n---\n")
	flowMeta := writeSkill(dir, "flow-meta", "---\nname: flow-meta\ndescription: Old.\nmetadata: {deprecated: true, canonical: \"\"}\n---\n")

	got := CheckSkills(dir)
	want := []string{
		absent + ": deprecated skill canonical target 'engentic-nope' does not exist",
		chain + ": deprecated skill canonical target 'review-plan' is itself deprecated",
		flowMeta + ": deprecated skill missing canonical target",
		missing + ": deprecated skill missing canonical target",
		mixedOverride + ": deprecated skill missing canonical target",
		self + ": deprecated skill cannot alias itself",
		tabComment + ": deprecated skill missing canonical target",
	}
	if !slices.Equal(got, want) {
		t.Fatalf("CheckSkills() = %q, want %q", got, want)
	}
}

func TestTypedArtifacts(t *testing.T) {
	checkDiagnostics(t, ValidateArtifact("handoff", map[string]any{
		"repo": "o/r", "branch": "feat/x", "head_sha": "abcdef1", "active_stage": "STAGE-01",
		"verification_status": "pass", "next_exact_step": "run review",
	}))
	proposal := map[string]any{
		"classification": "aporia-candidate", "scope_tag": "UI", "rule_text": "Keep focus ring 2px",
		"rationale": "Accessibility", "evidence": []any{"session-1"}, "approved": false,
	}
	checkDiagnostics(t, ValidateArtifact("aporia-proposal", proposal))
	proposal["approved"] = true
	for _, tc := range []struct {
		kind    string
		payload map[string]any
	}{
		{"handoff", map[string]any{"head_sha": "NOT_HEX"}},
		{"decisions", map[string]any{"decisions": []any{nil}}},
		{"aporia-proposal", proposal},
		{"aporia-proposal", map[string]any{"approved": true}},
		{"eval-fixture", map[string]any{"expected": []any{}}},
	} {
		if got := ValidateArtifact(tc.kind, tc.payload); len(got) == 0 {
			t.Errorf("accepted %s %v", tc.kind, tc.payload)
		}
	}
}
