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
	writeSkill(dir, "flow-quoted-note", "---\nname: flow-quoted-note\ndescription: Valid.\nmetadata: {note: \"a, deprecated: true\"}\n---\n")
	writeSkill(dir, "flow-quoted-canon-note", "---\nname: flow-quoted-canon-note\ndescription: Valid.\nmetadata: {deprecated: true, canonical: \"engentic-review\", note: \"a, canonical: nope\"}\n---\n")
	writeSkill(dir, "flow-nested-ignored", "---\nname: flow-nested-ignored\ndescription: Valid.\nmetadata: {nested: {a: 1, deprecated: \"true\", b: 2}}\n---\n")
	writeSkill(dir, "tab-nested-ignored", "---\nname: tab-nested-ignored\ndescription: Valid.\nmetadata:\n  nested:\n\t\tdeprecated: true\n---\n")
	writeSkill(dir, "flow-plain-apostrophe", "---\nname: flow-plain-apostrophe\ndescription: Valid.\nmetadata: {deprecated: true, note: it's ok, canonical: engentic-review}\n---\n")
	writeSkill(dir, "flow-plain-apostrophe-key", "---\nname: flow-plain-apostrophe-key\ndescription: Valid.\nmetadata: {deprecated: true, a'b: 1, canonical: engentic-review}\n---\n")
	writeSkill(dir, "flow-plain-doublequote", "---\nname: flow-plain-doublequote\ndescription: Valid.\nmetadata: {deprecated: true, note: 12\" screen, canonical: engentic-review}\n---\n")
	writeSkill(dir, "flow-json-style", "---\nname: flow-json-style\ndescription: Valid.\nmetadata: {\"deprecated\":\"true\",\"canonical\":\"engentic-review\"}\n---\n")
	writeSkill(dir, "flow-hash-in-quote", "---\nname: flow-hash-in-quote\ndescription: Valid.\nmetadata: {note: \"a # b\", deprecated: true, canonical: engentic-review} # trailing\n---\n")
	checkDiagnostics(t, CheckSkills(dir))

	for _, tt := range []struct {
		name, metadata, want string
	}{
		{"block-indented-deprecated", "metadata:\n  deprecated: # alias\n    \"true\"\n  canonical: old", "deprecated skill cannot alias itself"},
		{"block-indented-canonical", "metadata:\n  deprecated: true\n  canonical:\n    old", "deprecated skill cannot alias itself"},
		{"block-continued-deprecated", "metadata:\n  deprecated: \"tr\\\n    ue\"\n  canonical: old", "deprecated skill cannot alias itself"},
		{"block-unindented-quoted-continuation", "metadata:\n  deprecated: \"tr\\\nue\"\n  canonical: old", "deprecated skill cannot alias itself"},
		{"block-continued-canonical", "metadata:\n  deprecated: true\n  canonical: \"o\\\n    ld\"", "deprecated skill cannot alias itself"},
		{"flow-indented-deprecated", "metadata: {\n  deprecated:\n    \"true\",\n  canonical: old\n}", "deprecated skill cannot alias itself"},
		{"flow-continued-canonical", "metadata: {deprecated: true, canonical: \"o\\\n  ld\"}", "deprecated skill cannot alias itself"},
		{"block-deprecated-collection", "metadata:\n  deprecated:\n    nested: true\n  canonical: old", ""},
		{"block-continued-plain", "metadata:\n  deprecated:\n    true\n    next\n  canonical: old", ""},
		{"block-canonical-collection", "metadata:\n  deprecated: true\n  canonical:\n    nested: old", "deprecated skill missing canonical target"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			root := t.TempDir()
			path := writeSkill(root, "old", "---\nname: old\ndescription: Old.\n"+tt.metadata+"\n---\n")
			if tt.want == "" {
				checkDiagnostics(t, CheckSkills(root))
			} else {
				checkDiagnostics(t, CheckSkills(root), path+": "+tt.want)
			}
		})
	}

	missing := writeSkill(dir, "missing-target", "---\nname: missing-target\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n---\n")
	self := writeSkill(dir, "self-alias", "---\nname: self-alias\ndescription: Old.\nmetadata:\n  deprecated: true\n  canonical: self-alias\n---\n")
	absent := writeSkill(dir, "absent-target", "---\nname: absent-target\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: engentic-nope\n---\n")
	chain := writeSkill(dir, "chain-alias", "---\nname: chain-alias\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: review-plan\n---\n")
	tabComment := writeSkill(dir, "tab-comment", "---\nname: tab-comment\ndescription: Old.\nmetadata:\n  deprecated: true\t# note\n---\n")
	mixedOverride := writeSkill(dir, "mixed-override", "---\nname: mixed-override\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: \"\"\ndeprecated: \"false\"\n---\n")
	flowMeta := writeSkill(dir, "flow-meta", "---\nname: flow-meta\ndescription: Old.\nmetadata: {deprecated: true, canonical: \"\"}\n---\n")
	flowSelf := writeSkill(dir, "flow-self", "---\nname: flow-self\ndescription: Old.\nmetadata: {deprecated: true, canonical: flow-self}\n---\n")
	flowContinuedSelf := writeSkill(dir, "flow-continued-self", `---
name: flow-continued-self
description: Old.
metadata: {
  deprecated: "tr\
    ue",
  canonical: flow-continued-self
  }
---
`)
	flowNextLineSelf := writeSkill(dir, "flow-next-line-self", `---
name: flow-next-line-self
description: Old.
metadata:
  { deprecated: true, canonical: flow-next-line-self }
---
`)
	flowMultilineSelf := writeSkill(dir, "flow-multiline-self", `---
name: flow-multiline-self
description: Old.
metadata: { # opening
  deprecated: "true",
  nested: {note: "} # still quoted", canonical: engentic-review}, # trailing
  canonical: flow-multiline-self
  }
---
`)
	flowNestedCanon := writeSkill(dir, "flow-nested-canon", "---\nname: flow-nested-canon\ndescription: Old.\nmetadata: {deprecated: true, nested: {a: 1, canonical: \"does-not-exist\", b: 2}}\n---\n")
	flowCommaCanon := writeSkill(dir, "flow-comma-canon", "---\nname: flow-comma-canon\ndescription: Old.\nmetadata: {deprecated: true, canonical: \"foo,bar\"}\n---\n")
	flowQuotedBypassCanon := writeSkill(dir, "flow-quoted-bypass-canon", "---\nname: flow-quoted-bypass-canon\ndescription: Old.\nmetadata: {deprecated: true, canonical: \"engentic-nope\", note: \"x, canonical: engentic-review\"}\n---\n")
	flowQuotedBypassDep := writeSkill(dir, "flow-quoted-bypass-dep", "---\nname: flow-quoted-bypass-dep\ndescription: Old.\nmetadata: {deprecated: true, canonical: \"\", note: \"x, deprecated: false\"}\n---\n")
	flowNestedBypassDep := writeSkill(dir, "flow-nested-bypass-dep", "---\nname: flow-nested-bypass-dep\ndescription: Old.\nmetadata: {deprecated: true, canonical: \"\", nested: {a: 1, deprecated: false}}\n---\n")
	quotedBlockDouble := writeSkill(dir, "quoted-block-double", "---\nname: quoted-block-double\ndescription: Old.\nmetadata:\n  \"deprecated\": \"true\"\n---\n")
	quotedBlockSingle := writeSkill(dir, "quoted-block-single", "---\nname: quoted-block-single\ndescription: Old.\nmetadata:\n  'deprecated': 'true'\n  'canonical': ''\n---\n")
	quotedTopKey := writeSkill(dir, "quoted-top-key", "---\nname: quoted-top-key\ndescription: Old.\n\"deprecated\": true\n---\n")
	doubleEscapedBackslash := writeSkill(dir, "double-escaped-backslash", "---\nname: double-escaped-backslash\ndescription: Old.\nmetadata:\n  deprecated: \"true\"\n  canonical: \"a\\\\\" # c\n---\n")
	singleLiteralBackslash := writeSkill(dir, "single-literal-backslash", "---\nname: single-literal-backslash\ndescription: Old.\nmetadata:\n  deprecated: 'true' # comment\n  canonical: 'a\\' # comment\n---\n")
	blockCommentApostrophe := writeSkill(dir, "block-comment-apostrophe", "---\nname: block-comment-apostrophe\ndescription: Old.\nmetadata:\n  deprecated: true\n  canonical: it's # comment\n---\n")
	blockCommentDoublequote := writeSkill(dir, "block-comment-doublequote", "---\nname: block-comment-doublequote\ndescription: Old.\nmetadata:\n  deprecated: true\n  canonical: a\"b # comment\n---\n")
	blockCommentSpaceQuote := writeSkill(dir, "block-comment-space-quote", "---\nname: block-comment-space-quote\ndescription: Old.\nmetadata:\n  deprecated: true\n  canonical: say \"hi # there\" # comment\n---\n")
	flowBypassApostrophe := writeSkill(dir, "flow-bypass-apostrophe", "---\nname: flow-bypass-apostrophe\ndescription: Old.\nmetadata: {note: it's ok, deprecated: true}\n---\n")
	flowBypassApostropheEmpty := writeSkill(dir, "flow-bypass-apostrophe-empty", "---\nname: flow-bypass-apostrophe-empty\ndescription: Old.\nmetadata: {note: O'Brien, deprecated: true, canonical: ''}\n---\n")
	flowBypassApostropheKey := writeSkill(dir, "flow-bypass-apostrophe-key", "---\nname: flow-bypass-apostrophe-key\ndescription: Old.\nmetadata: {a'b: 1, deprecated: true}\n---\n")
	flowBypassDoublequote := writeSkill(dir, "flow-bypass-doublequote", "---\nname: flow-bypass-doublequote\ndescription: Old.\nmetadata: {note: 5\" pipe, deprecated: true}\n---\n")
	flowBypassSpaceQuote := writeSkill(dir, "flow-bypass-space-quote", "---\nname: flow-bypass-space-quote\ndescription: Old.\nmetadata: {note: say \"hi, deprecated: true}\n---\n")
	singleEscapedQuoteCanon := writeSkill(dir, "single-escaped-quote-canon", "---\nname: single-escaped-quote-canon\ndescription: Old.\nmetadata:\n  deprecated: true\n  canonical: 'engentic''review'\n---\n")

	got := CheckSkills(dir)
	want := []string{
		absent + ": deprecated skill canonical target 'engentic-nope' does not exist",
		blockCommentApostrophe + ": deprecated skill canonical target 'it's' does not exist",
		blockCommentDoublequote + ": deprecated skill canonical target 'a\"b' does not exist",
		blockCommentSpaceQuote + ": deprecated skill canonical target 'say \"hi' does not exist",
		chain + ": deprecated skill canonical target 'review-plan' is itself deprecated",
		doubleEscapedBackslash + ": deprecated skill canonical target 'a\\' does not exist",
		flowBypassApostrophe + ": deprecated skill missing canonical target",
		flowBypassApostropheEmpty + ": deprecated skill missing canonical target",
		flowBypassApostropheKey + ": deprecated skill missing canonical target",
		flowBypassDoublequote + ": deprecated skill missing canonical target",
		flowBypassSpaceQuote + ": deprecated skill missing canonical target",
		flowCommaCanon + ": deprecated skill canonical target 'foo,bar' does not exist",
		flowContinuedSelf + ": deprecated skill cannot alias itself",
		flowMeta + ": deprecated skill missing canonical target",
		flowMultilineSelf + ": deprecated skill cannot alias itself",
		flowNestedBypassDep + ": deprecated skill missing canonical target",
		flowNestedCanon + ": deprecated skill missing canonical target",
		flowNextLineSelf + ": deprecated skill cannot alias itself",
		flowQuotedBypassCanon + ": deprecated skill canonical target 'engentic-nope' does not exist",
		flowQuotedBypassDep + ": deprecated skill missing canonical target",
		flowSelf + ": deprecated skill cannot alias itself",
		missing + ": deprecated skill missing canonical target",
		mixedOverride + ": deprecated skill missing canonical target",
		quotedBlockDouble + ": deprecated skill missing canonical target",
		quotedBlockSingle + ": deprecated skill missing canonical target",
		quotedTopKey + ": deprecated skill missing canonical target",
		self + ": deprecated skill cannot alias itself",
		singleEscapedQuoteCanon + ": deprecated skill canonical target 'engentic'review' does not exist",
		singleLiteralBackslash + ": deprecated skill canonical target 'a\\' does not exist",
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
