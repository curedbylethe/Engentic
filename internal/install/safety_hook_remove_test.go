package install

import (
	"crypto/sha256"
	"encoding/hex"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func writeRemovalFixture(t *testing.T, home, rel, body string) string {
	t.Helper()
	path := filepath.Join(home, rel)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(body), 0o640); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestPlanSafetyHookRemovalClaudePOSIXMixedGroup(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{
  "other": 1.50,
  "hooks": {
    "PreToolUse": [
      {"matcher": "Bash|Write|Edit|MultiEdit", "hooks": [
        {"type": "command", "command": "$HOME/.agents/engentic/hooks/one-way-door-guard.sh", "timeout": 5},
        {"type": "command", "command": "user-hook", "timeout": 9}
      ]}
    ],
    "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "keep-me"}]}]
  },
  "zzz": "last"
}
`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || len(plan.Skipped) != 0 {
		t.Fatalf("plan = %+v", plan)
	}
	after := string(plan.Entries[0].AfterBytes)
	for _, want := range []string{`"other": 1.50`, `"user-hook"`, `"keep-me"`, `"zzz": "last"`, `"timeout": 9`} {
		if !strings.Contains(after, want) {
			t.Errorf("after missing %s:\n%s", want, after)
		}
	}
	if strings.Contains(after, "one-way-door-guard.sh") {
		t.Errorf("after still contains legacy hook:\n%s", after)
	}
	// Key order preserved: other before hooks before zzz.
	if strings.Index(after, `"other"`) > strings.Index(after, `"hooks"`) || strings.Index(after, `"hooks"`) > strings.Index(after, `"zzz"`) {
		t.Errorf("key order changed:\n%s", after)
	}
	// Planning writes nothing.
	got, _ := os.ReadFile(filepath.Join(home, ".claude/settings.json"))
	if string(got) != body {
		t.Error("planning mutated the file")
	}
}

func TestPlanSafetyHookRemovalClaudeWindowsFormOnPOSIX(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|PowerShell|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"engentic.exe","args":["hook","one-way-door"],"timeout":5}]}]}}`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 {
		t.Fatalf("plan = %+v", plan)
	}
	after := string(plan.Entries[0].AfterBytes)
	if strings.Contains(after, "PreToolUse") || strings.Contains(after, `"hooks"`) {
		t.Errorf("emptied containers not deleted:\n%s", after)
	}
	if !strings.Contains(after, "{}") {
		t.Errorf("expected empty object:\n%s", after)
	}
}

func TestPlanSafetyHookRemovalCodexCombinedAndAmbiguousMatcher(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[
	 {"matcher":"Bash|apply_patch","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic.exe hook one-way-door --decision deny","timeout":5}]},
	 {"matcher":"Bash","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}
	]}}`
	writeRemovalFixture(t, home, ".codex/hooks.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"codex"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || len(plan.Skipped) != 1 {
		t.Fatalf("plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}
	after := string(plan.Entries[0].AfterBytes)
	if strings.Contains(after, "commandWindows") {
		t.Errorf("verified combined entry kept:\n%s", after)
	}
	if !strings.Contains(after, `"matcher":"Bash"`) || !strings.Contains(after, "one-way-door-guard.sh") {
		t.Errorf("ambiguous entry not kept:\n%s", after)
	}
	if plan.Skipped[0].Target == "" || plan.Skipped[0].Manual == "" {
		t.Errorf("skip lacks path/manual steps: %+v", plan.Skipped[0])
	}
}

func TestPlanSafetyHookRemovalModifiedTimeoutAmbiguous(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":30}]}]}}`
	path := writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 0 || len(plan.Skipped) != 1 {
		t.Fatalf("plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}
	got, _ := os.ReadFile(path)
	if string(got) != body {
		t.Error("ambiguous file mutated")
	}
}

func TestPlanSafetyHookRemovalMalformedSkipped(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks": [broken`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 0 || len(plan.Skipped) != 1 {
		t.Fatalf("plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}
}

func TestPlanSafetyHookRemovalUserOnlyNoChange(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"mine","timeout":3}]}]}}`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 0 || len(plan.Skipped) != 0 {
		t.Fatalf("plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}
}

func TestVerifiedPluginSHA256ContainsHistoricalReleases(t *testing.T) {
	set := verifiedPluginSHA256(nil)
	for _, h := range historicalPluginSHA256 {
		if !set[h] {
			t.Errorf("historical hash missing: %s", h)
		}
	}
	embedded, err := os.ReadFile(filepath.Join("..", "..", "adapters", "opencode", "one-way-door-guard.ts"))
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(embedded)
	if !set[hex.EncodeToString(sum[:])] {
		t.Error("embedded binary plugin hash missing from verified set")
	}
	if len(set) < 2 {
		t.Errorf("verified set too small: %d", len(set))
	}
}

func TestPlanSafetyHookRemovalEmbeddedPluginRemovedModifiedKept(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	embedded, err := os.ReadFile(filepath.Join("..", "..", "adapters", "opencode", "one-way-door-guard.ts"))
	if err != nil {
		t.Fatal(err)
	}
	rel := ".config/opencode/plugins/engentic-one-way-door-guard.ts"
	writeRemovalFixture(t, home, rel, string(embedded))
	plan, err := planSafetyHookRemoval(home, []string{"opencode"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || plan.Entries[0].Action != hookDeletePluginAction {
		t.Fatalf("embedded plugin plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}

	writeRemovalFixture(t, home, rel, string(embedded)+"// user edit\n")
	plan, err = planSafetyHookRemoval(home, []string{"opencode"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 0 || len(plan.Skipped) != 1 {
		t.Fatalf("modified plugin plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}
}

func TestPlanSafetyHookRemovalRefusals(t *testing.T) {
	cleanToklessEnv(t)
	t.Run("out of home env override", func(t *testing.T) {
		home := t.TempDir()
		outside := t.TempDir()
		t.Setenv("CLAUDE_CONFIG_DIR", outside)
		writeRemovalFixture(t, outside, "settings.json", removalClaudeFixture)
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil); err == nil {
			t.Fatal("expected refusal")
		}
	})
	t.Run("leaf symlink", func(t *testing.T) {
		if runtime.GOOS == "windows" {
			t.Skip("file symlink fixture needs POSIX")
		}
		home := t.TempDir()
		real := writeRemovalFixture(t, home, "real.json", "{}")
		target := filepath.Join(home, ".claude", "settings.json")
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.Symlink(real, target); err != nil {
			t.Fatal(err)
		}
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil); err == nil {
			t.Fatal("expected refusal")
		}
	})
	t.Run("symlinked ancestor", func(t *testing.T) {
		home := t.TempDir()
		realDir := filepath.Join(home, "elsewhere")
		if err := os.MkdirAll(realDir, 0o755); err != nil {
			t.Fatal(err)
		}
		writeRemovalFixture(t, home, "elsewhere/settings.json", removalClaudeFixture)
		if err := makeDirLink(realDir, filepath.Join(home, ".claude")); err != nil {
			t.Fatal(err)
		}
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil); err == nil {
			t.Fatal("expected refusal")
		}
	})
	t.Run("env override inside home accepted", func(t *testing.T) {
		home := t.TempDir()
		t.Setenv("CLAUDE_CONFIG_DIR", filepath.Join(home, "custom-claude"))
		writeRemovalFixture(t, home, "custom-claude/settings.json",
			`{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}]}}`)
		plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
		if err != nil {
			t.Fatal(err)
		}
		if len(plan.Entries) != 1 || !strings.HasSuffix(plan.Entries[0].Target, filepath.Join("custom-claude", "settings.json")) {
			t.Fatalf("plan = %+v", plan.Entries)
		}
		if runtime.GOOS != "windows" && plan.Entries[0].Mode != 0o640 {
			t.Errorf("mode = %o want 640", plan.Entries[0].Mode)
		}
	})
}

func TestPlanRemovalWindowsEntryBesideUserHook(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|PowerShell|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"engentic.exe","args":["hook","one-way-door"],"timeout":5},{"type":"command","command":"user-hook"}]}]}}`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || len(plan.Skipped) != 0 {
		t.Fatalf("plan entries=%d skipped=%+v", len(plan.Entries), plan.Skipped)
	}
	after := string(plan.Entries[0].AfterBytes)
	if strings.Contains(after, "engentic.exe") || !strings.Contains(after, "user-hook") {
		t.Fatalf("after:\n%s", after)
	}
}

func TestPlanRemovalWindowsModifiedReportedAmbiguous(t *testing.T) {
	cleanToklessEnv(t)
	cases := map[string]string{
		"timeout30":      `{"hooks":{"PreToolUse":[{"matcher":"Bash|PowerShell|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"engentic.exe","args":["hook","one-way-door"],"timeout":30}]}]}}`,
		"absolute path":  `{"hooks":{"PreToolUse":[{"matcher":"Bash|PowerShell|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"C:\\bin\\engentic.exe","args":["hook","one-way-door"],"timeout":5}]}]}}`,
		"pre-rename exe": `{"hooks":{"PreToolUse":[{"matcher":"Bash|PowerShell|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"agent-kit.exe","args":["hook","one-way-door"],"timeout":5}]}]}}`,
	}
	for name, body := range cases {
		t.Run(name, func(t *testing.T) {
			home := t.TempDir()
			writeRemovalFixture(t, home, ".claude/settings.json", body)
			plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
			if err != nil {
				t.Fatal(err)
			}
			if len(plan.Entries) != 0 || len(plan.Skipped) != 1 {
				t.Fatalf("entries=%d skipped=%+v", len(plan.Entries), plan.Skipped)
			}
		})
	}
}

func TestPlanRemovalReorderedKeysEntry(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"timeout":5,"command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","type":"command"}]}]}}`
	writeRemovalFixture(t, home, ".claude/settings.json", body)
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || len(plan.Skipped) != 0 {
		t.Fatalf("entries=%d skipped=%+v", len(plan.Entries), plan.Skipped)
	}
}

func TestRemoveVerifiedInvalidUTF8AndSurrogateMalformed(t *testing.T) {
	hook := `"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}]}`
	latin1 := []byte("{\"k\":\"caf\xe9\"," + hook + "}")
	if _, changed, _, malformed := removeVerifiedSafetyHooks(latin1, "claude-code"); changed || !malformed {
		t.Fatalf("latin1 changed=%v malformed=%v", changed, malformed)
	}
	surrogate := []byte(`{"k":"\ud800",` + hook + `}`)
	if _, changed, _, malformed := removeVerifiedSafetyHooks(surrogate, "claude-code"); changed || !malformed {
		t.Fatalf("surrogate changed=%v malformed=%v", changed, malformed)
	}
	paired := []byte(`{"k":"😀",` + hook + `}`)
	if after, changed, _, malformed := removeVerifiedSafetyHooks(paired, "claude-code"); malformed || !changed || !strings.Contains(string(after), "😀") {
		t.Fatalf("paired changed=%v malformed=%v after=%s", changed, malformed, after)
	}
}

func TestRemoveVerifiedPreservesHTMLCharsVerbatim(t *testing.T) {
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5},{"type":"command","command":"a && b <x> y"}]}]}}`
	after, changed, _, malformed := removeVerifiedSafetyHooks([]byte(body), "claude-code")
	if malformed || !changed {
		t.Fatalf("changed=%v malformed=%v", changed, malformed)
	}
	if !strings.Contains(string(after), "a && b <x> y") || strings.Contains(string(after), `\u0026`) || strings.Contains(string(after), `\u003c`) {
		t.Fatalf("after:\n%s", after)
	}
}

func TestRemoveVerifiedExtraKeyGroupDroppedCleanly(t *testing.T) {
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}],"extra":1}]}}`
	after, changed, _, malformed := removeVerifiedSafetyHooks([]byte(body), "claude-code")
	if malformed || !changed {
		t.Fatalf("changed=%v malformed=%v", changed, malformed)
	}
	if strings.Contains(string(after), `"hooks": []`) || strings.Contains(string(after), "hooks") {
		t.Fatalf("after:\n%s", after)
	}
}
