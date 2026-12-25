package install

import (
	"encoding/json"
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
	plan, err := planSafetyHookRemoval(home, []string{"codex"})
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 0 || len(plan.Skipped) != 0 {
		t.Fatalf("plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}
}

func TestPlanSafetyHookRemovalShippedPluginRemovedModifiedKept(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	shipped, err := os.ReadFile(filepath.Join("..", "..", "tests", "testdata", "legacy-hooks", "opencode-v0.7.2.ts"))
	if err != nil {
		t.Fatal(err)
	}
	rel := ".config/opencode/plugins/engentic-one-way-door-guard.ts"
	writeRemovalFixture(t, home, rel, string(shipped))
	plan, err := planSafetyHookRemoval(home, []string{"opencode"})
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || plan.Entries[0].Action != hookDeletePluginAction {
		t.Fatalf("shipped plugin plan = %+v skipped=%+v", plan.Entries, plan.Skipped)
	}

	writeRemovalFixture(t, home, rel, string(shipped)+"// user edit\n")
	plan, err = planSafetyHookRemoval(home, []string{"opencode"})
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
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}); err == nil {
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
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}); err == nil {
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
		if _, err := planSafetyHookRemoval(home, []string{"claude-code"}); err == nil {
			t.Fatal("expected refusal")
		}
	})
	t.Run("env override inside home accepted", func(t *testing.T) {
		home := t.TempDir()
		t.Setenv("CLAUDE_CONFIG_DIR", filepath.Join(home, "custom-claude"))
		writeRemovalFixture(t, home, "custom-claude/settings.json",
			`{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}]}]}}`)
		plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
			plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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
	plan, err := planSafetyHookRemoval(home, []string{"claude-code"})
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

func TestRetirementInstallProtectsLegacyWrapper(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("legacy shared shell wrapper is POSIX-only")
	}
	cleanToklessEnv(t)
	home := t.TempDir()
	root := filepath.Join(home, ".agents", "engentic")
	hooks := filepath.Join(root, "hooks")
	current := filepath.Join(root, "current")
	writeRemovalFixture(t, current, "hooks/one-way-door-guard.sh", "#!/usr/bin/env bash\n")
	if err := os.Symlink(filepath.Join("current", "hooks"), hooks); err != nil {
		t.Fatal(err)
	}
	cfg := filepath.Join(home, ".codex", "hooks.json")
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[` + codexCombinedHook + `] }]}}`
	escaped := strings.ReplaceAll(body, "one-way-door", `one\u002dway\u002ddoor`)
	otherEvent := strings.Replace(escaped, "PreToolUse", "PostToolUse", 1)
	for _, fixture := range []string{body, escaped, "// keep this comment\n" + escaped, otherEvent} {
		writeRemovalFixture(t, home, ".codex/hooks.json", fixture)
		// A partial install still switches the shared current link.
		_, err := PlanInstall(PlanOptions{Home: home, Only: []string{"claude-code"}})
		if err == nil || !strings.Contains(err.Error(), cfg) || !strings.Contains(err.Error(), "engentic doctor") {
			t.Fatalf("want scoped migration error before switching assets, got %v", err)
		}
		if !isRegularFileFollow(filepath.Join(hooks, "one-way-door-guard.sh")) {
			t.Fatal("planning disturbed the old wrapper")
		}
	}
	wrapper := `"$HOME/.agents/engentic/hooks/one-way-door-guard.sh"`
	for _, prefix := range []string{"exec ", "exec -- ", "exec -a legacy-hook ", `PATH="$PATH" `, `PATH="$PATH" exec /bin/bash `} {
		data, err := json.Marshal(map[string]any{
			"hooks": map[string]any{
				"PostToolUse": []any{map[string]any{
					"hooks": []any{map[string]string{"type": "command", "command": prefix + wrapper}},
				}},
			},
		})
		if err != nil {
			t.Fatal(err)
		}
		writeRemovalFixture(t, home, ".codex/hooks.json", string(data))
		plan, err := PlanSafetyHookRemoval(home, []string{"codex"})
		if err != nil || len(plan.Entries) != 0 || len(plan.Skipped) != 1 || plan.Skipped[0].Target != cfg {
			t.Errorf("prefix %q should require manual cleanup: plan=%+v err=%v", prefix, plan, err)
		}
		if _, err := PlanInstall(PlanOptions{Home: home, Only: []string{"claude-code"}}); err == nil || !strings.Contains(err.Error(), cfg) {
			t.Errorf("prefix %q should prevent wrapper removal: %v", prefix, err)
		}
	}

	unrelated := `{"hooks":{"PostToolUse":[{"hooks":[{"type":"command","command":"/usr/bin/printf '%s' one-way-door"}]}]}}`
	writeRemovalFixture(t, home, ".codex/hooks.json", unrelated)
	if checks := inspectLegacySafetyHooks(home, []string{"codex"}); len(checks) != 0 {
		t.Fatalf("unrelated command reported as legacy: %+v", checks)
	}
	for _, command := range []string{
		"/usr/bin/printf '%s' one-way-door",
		"/usr/bin/printf '%s' $HOME/.agents/engentic/hooks/one-way-door-guard.sh",
		`exec /usr/bin/printf '%s' "$HOME/.agents/engentic/hooks/one-way-door-guard.sh"`,
		`PATH="$PATH" /usr/bin/printf '%s' "$HOME/.agents/engentic/hooks/one-way-door-guard.sh"`,
		"engentic hook one-way-door --decision deny",
		"/some/other/copy/one-way-door-guard.sh",
	} {
		encoded, err := json.Marshal(command)
		if err != nil {
			t.Fatal(err)
		}
		writeRemovalFixture(t, home, ".codex/hooks.json", strings.Replace(unrelated, `"/usr/bin/printf '%s' one-way-door"`, string(encoded), 1))
		if _, err := PlanInstall(PlanOptions{Home: home, Only: []string{"claude-code"}}); err != nil {
			t.Errorf("command %q does not use the shared wrapper: %v", command, err)
		}
	}

	writeRemovalFixture(t, home, ".codex/hooks.json", body)

	if _, err := ApplySafetyHookRemoval(HookRemoveOptions{Home: home, Only: []string{"codex"}}); err != nil {
		t.Fatal(err)
	}
	if _, err := PlanInstall(PlanOptions{Home: home, Only: []string{"claude-code"}}); err != nil {
		t.Fatalf("install remains blocked after migration: %v", err)
	}
}

func TestPlanSafetyHookRemovalKeepsLegacyReferencesInOtherEvents(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	body := `{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[` + codexCombinedHook +
		`]}],"PostToolUse":[{"matcher":"Bash|apply_patch","hooks":[` + codexCombinedHook + `]}]}}`
	path := writeRemovalFixture(t, home, ".codex/hooks.json", body)

	plan, err := planSafetyHookRemoval(home, []string{"codex"})
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Entries) != 1 || len(plan.Skipped) != 1 || plan.Skipped[0].Target != path || plan.Skipped[0].Manual == "" {
		t.Fatalf("want one verified removal and one manual inspection at %s, got %d removals and %d skips", path, len(plan.Entries), len(plan.Skipped))
	}
	after := string(plan.Entries[0].AfterBytes)
	if strings.Contains(after, "PreToolUse") || !strings.Contains(after, "PostToolUse") || !strings.Contains(after, codexCombinedHook) {
		t.Fatalf("cleanup changed the out-of-scope event: %q", after)
	}
	checks := inspectLegacySafetyHooks(home, []string{"codex"})
	if len(checks) != 2 || checks[0].Command == "" || checks[1].Command != "" || checks[1].Location != path {
		t.Fatalf("want verified cleanup and manual inspection findings: %+v", checks)
	}
}
