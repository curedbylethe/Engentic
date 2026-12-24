package install

import (
	"strings"
	"testing"
)

func TestPlanSafetyHookRemovalTrailingTextIsMalformed(t *testing.T) {
	cleanToklessEnv(t)
	hookObj := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}]}}`
	cases := map[string]string{
		"second object":    hookObj + `{"permissions":{"deny":["Bash(rm *)"]}}`,
		"trailing garbage": hookObj + ` garbage`,
		"trailing brace":   hookObj + `}`,
	}
	for name, body := range cases {
		t.Run(name, func(t *testing.T) {
			home := t.TempDir()
			writeRemovalFixture(t, home, ".claude/settings.json", body)
			plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
			if err != nil {
				t.Fatal(err)
			}
			if len(plan.Entries) != 0 {
				t.Fatalf("entries = %+v, want none (file must not be rewritten)", plan.Entries)
			}
			if len(plan.Skipped) != 1 || !strings.Contains(plan.Skipped[0].Reason, "malformed") {
				t.Fatalf("skipped = %+v, want one malformed skip", plan.Skipped)
			}
		})
	}
}

func TestPlanSafetyHookRemovalRootKeyNotHTMLEscaped(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"a&b": 1, "c<d>": 2, "hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}]}}`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 {
		t.Fatalf("plan = %+v", plan)
	}
	after := string(plan.Entries[0].AfterBytes)
	if !strings.Contains(after, `"a&b"`) || !strings.Contains(after, `"c<d>"`) {
		t.Errorf("keys not preserved verbatim:\n%s", after)
	}
	if strings.Contains(after, `\u0026`) || strings.Contains(after, `\u003c`) {
		t.Errorf("keys HTML-escaped:\n%s", after)
	}
}
