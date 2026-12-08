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
