package install

import (
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func findCheck(checks []DoctorCheck, name string) (DoctorCheck, bool) {
	for _, c := range checks {
		if c.Check == name {
			return c, true
		}
	}
	return DoctorCheck{}, false
}

func TestDoctorLegacyHookDiscovery(t *testing.T) {
	for _, key := range []string{"CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2", "XDG_CONFIG_HOME"} {
		t.Setenv(key, "")
	}
	assets := os.DirFS(filepath.Join("..", "..", "tests", "testdata", "legacy-hooks"))
	for _, tt := range []struct {
		name, harness, env, dir, file, snippet string
	}{
		{"Claude POSIX", "claude-code", "CLAUDE_CONFIG_DIR", "claude custom", "settings.json", "claude-posix.json"},
		{"Claude Windows", "claude-code", "CLAUDE_CONFIG_DIR", "claude custom", "settings.json", "claude-windows.json"},
		{"Codex POSIX", "codex", "CODEX_HOME", "codex custom", "hooks.json", ""},
		{"Codex Windows", "codex", "CODEX_HOME", "codex custom", "hooks.json", ""},
		{"OpenCode", "opencode", "OPENCODE_CONFIG_DIR", "open custom", "plugins/engentic-one-way-door-guard.ts", "opencode-v0.7.2.ts"},
		{"OpenCode V2", "opencode", "OPENCODE_CONFIG_DIR_V2", "open v2 custom", "plugins/engentic-one-way-door-guard.ts", "opencode-v0.7.2.ts"},
		{"OpenCode XDG", "opencode", "XDG_CONFIG_HOME", "xdg custom", "opencode/plugins/engentic-one-way-door-guard.ts", "opencode-v0.7.2.ts"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			home := t.TempDir()
			t.Setenv(tt.env, tt.dir)
			target := filepath.Join(home, tt.dir, filepath.FromSlash(tt.file))
			var data []byte
			switch tt.name {
			case "Codex POSIX":
				data = []byte(`{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[` + codexPOSIXHook + `] }]}}`)
			case "Codex Windows":
				data = []byte(`{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[` + codexWindowsHook + `] }]}}`)
			default:
				var err error
				data, err = fs.ReadFile(assets, tt.snippet)
				if err != nil {
					t.Fatal(err)
				}
			}
			writeRemovalFixture(t, home, filepath.Join(tt.dir, tt.file), string(data))
			checks := inspectLegacySafetyHooks(home, []string{tt.harness})
			if len(checks) != 1 {
				t.Fatalf("want one finding, got %+v", checks)
			}
			check := checks[0]
			command := legacySafetyHookCommand + flagArg("home", home) + flagArg("only", tt.harness)
			if check.Check != "legacy-safety-hook" || check.Severity != "WARN" || check.Harness != tt.harness ||
				check.Location != target || check.Command != command || check.Guide != legacySafetyHookGuide {
				t.Fatalf("unexpected migration finding: %+v", check)
			}
		})
	}
}

func TestDoctorLegacyHookManualReview(t *testing.T) {
	home := t.TempDir()
	for _, key := range []string{"CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2", "XDG_CONFIG_HOME"} {
		t.Setenv(key, "")
	}
	path := filepath.Join(home, ".claude", "settings.json")
	modified := strings.Replace(claudePOSIXHook, `"timeout":5`, `"timeout":10`, 1)
	writeRemovalFixture(t, home, ".claude/settings.json", `{"hooks":{"PreToolUse":[{"matcher":"Bash|Write|Edit|MultiEdit","hooks":[`+claudePOSIXHook+`,`+modified+`] }]}}`)
	plugin, _ := safetyHookTargetPath(home, "opencode")
	writeRemovalFixture(t, home, ".config/opencode/plugins/engentic-one-way-door-guard.ts", "modified plugin")
	codex := filepath.Join(home, ".codex", "hooks.json")
	writeRemovalFixture(t, home, ".codex/hooks.json", "// one-way-door was removed\n"+`{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"user-hook"}]}]}}`)
	checks := inspectLegacySafetyHooks(home, []string{"codex", "claude-code", "opencode"})
	command := legacySafetyHookCommand + flagArg("home", home) + flagArg("only", "claude-code")
	if len(checks) != 3 || checks[0].Location != path || checks[0].Command != command {
		t.Fatalf("want verified Claude hook and two manual findings: %+v", checks)
	}
	for i, location := range []string{path, plugin} {
		check := checks[i+1]
		if check.Check != "legacy-safety-hook" || check.Location != location || check.Command != "" ||
			!strings.Contains(check.Action, "manually") || check.Guide != legacySafetyHookGuide {
			t.Errorf("want manual review at %s: %+v", location, check)
		}
	}
	writeRemovalFixture(t, home, ".codex/hooks.json", "// manual inspection needed\n"+`{"hooks":{"PreToolUse":[{"matcher":"Bash|apply_patch","hooks":[`+codexCombinedHook+`] }]}}`)
	checks = inspectLegacySafetyHooks(home, []string{"codex"})
	if len(checks) != 1 || checks[0].Check != "legacy-safety-hook-inspection" || checks[0].Location != codex ||
		checks[0].Command != "" || !strings.Contains(checks[0].Action, "manually") {
		t.Fatalf("want manual review for a legacy hook in JSONC: %+v", checks)
	}
}

func TestDoctorUpToDatePassesOnLFAndCRLF(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n\nRule one.\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	selfBin := filepath.Join(t.TempDir(), "engentic")
	if err := os.WriteFile(selfBin, []byte("bin"), 0o755); err != nil {
		t.Fatal(err)
	}

	for _, tc := range []struct {
		name  string
		prior string
	}{
		{"lf", "# User LF\n"},
		{"crlf", "# User CRLF\r\n\r\nKeep.\r\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			home := t.TempDir()
			rule := filepath.Join(home, ".codex", "AGENTS.md")
			if err := os.MkdirAll(filepath.Dir(rule), 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(rule, []byte(tc.prior), 0o644); err != nil {
				t.Fatal(err)
			}
			if _, err := ApplyInstall(ApplyOptions{
				PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
				BackupRoot:  filepath.Join(home, ".agents", "backups"),
			}); err != nil {
				t.Fatal(err)
			}
			doc, err := RunDoctorWithOptions(DoctorOptions{
				Home:           home,
				Only:           []string{"codex"},
				Assets:         &bundle,
				LookPath:       func(string) (string, error) { return selfBin, nil },
				SelfExecutable: func() (string, error) { return selfBin, nil },
			})
			if err != nil {
				t.Fatal(err)
			}
			if doc.Status != "ok" {
				t.Fatalf("expected ok status, got %+v", doc)
			}
			for _, c := range doc.Checks {
				if c.Severity != "PASS" {
					t.Fatalf("unexpected non-PASS check on up-to-date %s install: %+v", tc.name, c)
				}
			}
		})
	}
}

func TestDoctorWindowsHookPosixOnlyWarning(t *testing.T) {
	t.Setenv("CLAUDE_CONFIG_DIR", "")
	t.Setenv("CODEX_HOME", "")
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	selfBin := filepath.Join(t.TempDir(), "engentic")
	if err := os.WriteFile(selfBin, []byte("bin"), 0o755); err != nil {
		t.Fatal(err)
	}

	setup := func(t *testing.T, configRel string, config string) (string, string) {
		t.Helper()
		home := t.TempDir()
		if _, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"claude-code", "codex"}},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		}); err != nil {
			t.Fatal(err)
		}
		cfgPath := filepath.Join(home, filepath.FromSlash(configRel))
		if err := os.MkdirAll(filepath.Dir(cfgPath), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(cfgPath, []byte(config), 0o600); err != nil {
			t.Fatal(err)
		}
		return home, cfgPath
	}
	run := func(t *testing.T, home, goos string) []DoctorCheck {
		t.Helper()
		doc, err := RunDoctorWithOptions(DoctorOptions{
			Home:           home,
			Only:           []string{"claude-code", "codex"},
			Assets:         &bundle,
			LookPath:       func(string) (string, error) { return selfBin, nil },
			SelfExecutable: func() (string, error) { return selfBin, nil },
			GOOS:           goos,
		})
		if err != nil {
			t.Fatal(err)
		}
		return doc.Checks
	}
	staleCodex := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny"}]}]}}`
	nativeCodex := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic.exe hook one-way-door --decision deny"}]}]}}`
	nativeClaude := `{"hooks":{"PreToolUse":[{"matcher":"Bash|PowerShell","hooks":[{"type":"command","command":"engentic.exe","args":["hook","one-way-door"]}]}]}}`

	t.Run("windows warns on stale POSIX config", func(t *testing.T) {
		home, cfgPath := setup(t, ".codex/hooks.json", staleCodex)
		checks := run(t, home, "windows")
		c, ok := findCheck(checks, "hooks-posix-only")
		if !ok || c.Severity != "WARN" || !strings.Contains(c.Detail, cfgPath) {
			t.Fatalf("expected hooks-posix-only WARN naming %s, got %+v", cfgPath, c)
		}
	})
	t.Run("windows no warn on native configs", func(t *testing.T) {
		home, _ := setup(t, ".codex/hooks.json", nativeCodex)
		claudePath := filepath.Join(home, ".claude", "settings.json")
		if err := os.WriteFile(claudePath, []byte(nativeClaude), 0o600); err != nil {
			t.Fatal(err)
		}
		checks := run(t, home, "windows")
		if c, present := findCheck(checks, "hooks-posix-only"); present {
			t.Fatalf("unexpected hooks-posix-only warning: %+v", c)
		}
		if c, present := findCheck(checks, "hook-command-path"); present {
			t.Fatalf("unexpected hook-command-path warning for native engentic.exe commands: %+v", c)
		}
	})
	t.Run("windows warns when commandWindows is not the native guard invocation", func(t *testing.T) {
		bogus := `{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic unrelated"}]}]}}`
		home, _ := setup(t, ".codex/hooks.json", bogus)
		checks := run(t, home, "windows")
		c, ok := findCheck(checks, "hooks-posix-only")
		if !ok || c.Severity != "WARN" {
			t.Fatalf("expected hooks-posix-only WARN for bogus commandWindows, got %+v", c)
		}
	})
	t.Run("non-windows no warn on POSIX config", func(t *testing.T) {
		home, _ := setup(t, ".codex/hooks.json", staleCodex)
		checks := run(t, home, "darwin")
		if c, present := findCheck(checks, "hooks-posix-only"); present {
			t.Fatalf("unexpected hooks-posix-only warning on darwin: %+v", c)
		}
	})
}

func TestDoctorReportsStaleReleaseRuleBlockAndSkillSet(t *testing.T) {
	home := t.TempDir()
	v1 := makeBundle("0.4.0", "# Core 0.4.0\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
		"old-skill":  "---\nname: old-skill\ndescription: Old.\n---\n",
	})
	v2 := makeBundle("0.4.1", "# Core 0.4.1\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
		"new-skill":  "---\nname: new-skill\ndescription: New.\n---\n",
	})

	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1, Only: []string{"codex"}},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	}); err != nil {
		t.Fatal(err)
	}

	doc, err := RunDoctorWithOptions(DoctorOptions{
		Home:           home,
		Only:           []string{"codex"},
		Assets:         &v2,
		LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
		SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
	})
	if err != nil {
		t.Fatal(err)
	}
	if doc.Status != "ok" {
		t.Fatalf("expected advisory WARN status=ok, got %+v", doc)
	}

	relCheck, ok := findCheck(doc.Checks, "materialized-release")
	if !ok || relCheck.Severity != "WARN" || !strings.Contains(relCheck.Detail, "binary 0.4.1") || !strings.Contains(relCheck.Detail, "materialized 0.4.0") || !strings.Contains(relCheck.Detail, "engentic install --apply") {
		t.Fatalf("expected stale materialized-release WARN, got %+v", relCheck)
	}

	ruleCheck, ok := findCheck(doc.Checks, "managed-rule-block-stale")
	if !ok || ruleCheck.Severity != "WARN" || !strings.Contains(ruleCheck.Detail, "0.4.1") || !strings.Contains(ruleCheck.Detail, "engentic install --apply") {
		t.Fatalf("expected managed-rule-block-stale WARN, got %+v", ruleCheck)
	}
	if _, modified := findCheck(doc.Checks, "managed-rule-block-modified"); modified {
		t.Fatal("stale unmodified block must not be reported as hand-edited")
	}

	skillCheck, ok := findCheck(doc.Checks, "stale-skill-set")
	if !ok || skillCheck.Severity != "WARN" || !strings.Contains(skillCheck.Detail, "missing: new-skill") || !strings.Contains(skillCheck.Detail, "obsolete: old-skill") || !strings.Contains(skillCheck.Detail, "engentic install --apply") {
		t.Fatalf("expected stale-skill-set WARN naming missing and obsolete skills, got %+v", skillCheck)
	}
}

func TestDoctorDistinguishesHandEditedRuleBlockFromStaleBlock(t *testing.T) {
	home := t.TempDir()
	v1 := makeBundle("0.4.0", "# Core 0.4.0\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})

	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1, Only: []string{"codex"}},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	}); err != nil {
		t.Fatal(err)
	}

	rulePath := filepath.Join(home, ".codex", "AGENTS.md")
	raw, err := os.ReadFile(rulePath)
	if err != nil {
		t.Fatal(err)
	}
	edited := strings.Replace(string(raw), "# Core 0.4.0", "# Hand edited by user", 1)
	if err := os.WriteFile(rulePath, []byte(edited), 0o600); err != nil {
		t.Fatal(err)
	}

	doc, err := RunDoctorWithOptions(DoctorOptions{
		Home:           home,
		Only:           []string{"codex"},
		Assets:         &v1,
		LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
		SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
	})
	if err != nil {
		t.Fatal(err)
	}
	modCheck, ok := findCheck(doc.Checks, "managed-rule-block-modified")
	if !ok || modCheck.Severity != "WARN" || !strings.Contains(modCheck.Detail, "edited after apply") || !strings.Contains(modCheck.Detail, "engentic install --apply") {
		t.Fatalf("expected managed-rule-block-modified WARN, got %+v (all=%+v)", modCheck, doc.Checks)
	}
	if _, stale := findCheck(doc.Checks, "managed-rule-block-stale"); stale {
		t.Fatal("hand-edited block must be reported distinctly from stale block")
	}
}

func TestDoctorReportsPathShadowingAndHookCommandsOutsideStableDir(t *testing.T) {
	t.Setenv("CLAUDE_CONFIG_DIR", "")
	t.Setenv("CODEX_HOME", "")
	home := t.TempDir()
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"claude-code", "codex"}},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	}); err != nil {
		t.Fatal(err)
	}

	binDir := t.TempDir()
	selfBin := filepath.Join(binDir, "brew-engentic")
	shadowBin := filepath.Join(binDir, "old-launcher-engentic")
	if err := os.WriteFile(selfBin, []byte("new"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(shadowBin, []byte("old"), 0o755); err != nil {
		t.Fatal(err)
	}

	// Claude settings.json (JSONC) with one stale checkout hook, one stable hook, and one unrelated hook.
	claudeSettings := filepath.Join(home, ".claude", "settings.json")
	claudeJSONC := `{
  // comment allowed
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {"type": "command", "command": "/old/checkout/hooks/one-way-door-guard.sh"},
          {"type": "command", "command": "$HOME/.agents/engentic/hooks/one-way-door-guard.sh"},
          {"type": "command", "command": "tokless hook pre-tool"},
        ]
      }
    ]
  }
}`
	if err := os.WriteFile(claudeSettings, []byte(claudeJSONC), 0o600); err != nil {
		t.Fatal(err)
	}

	// Codex hooks.json with unexpanded <ENGENTIC_ROOT> and tilde stable path.
	codexHooks := filepath.Join(home, ".codex", "hooks.json")
	codexJSON := `{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {"type": "command", "command": "<ENGENTIC_ROOT>/hooks/one-way-door-guard.sh --decision deny"},
          {"type": "command", "command": "~/.agents/engentic/hooks/one-way-door-guard.sh --decision deny"}
        ]
      }
    ]
  }
}`
	if err := os.WriteFile(codexHooks, []byte(codexJSON), 0o600); err != nil {
		t.Fatal(err)
	}

	doc, err := RunDoctorWithOptions(DoctorOptions{
		Home:           home,
		Only:           []string{"claude-code", "codex"},
		Assets:         &bundle,
		LookPath:       func(string) (string, error) { return shadowBin, nil },
		SelfExecutable: func() (string, error) { return selfBin, nil },
	})
	if err != nil {
		t.Fatal(err)
	}

	shadowCheck, ok := findCheck(doc.Checks, "path-shadowing")
	if !ok || shadowCheck.Severity != "WARN" || !strings.Contains(shadowCheck.Detail, shadowBin) {
		t.Fatalf("expected path-shadowing WARN naming %s, got %+v", shadowBin, shadowCheck)
	}

	var hookWarns []DoctorCheck
	for _, c := range doc.Checks {
		if c.Check == "hook-command-path" {
			hookWarns = append(hookWarns, c)
		}
	}
	if len(hookWarns) != 2 {
		t.Fatalf("expected exactly 2 hook-command-path warnings (checkout + ENGENTIC_ROOT), got %+v", hookWarns)
	}
	var out strings.Builder
	if err := doc.WriteText(&out, DoctorTextOptions{Unwrapped: true}); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(out.String(), "Current      /old/checkout/hooks/one-way-door-guard.sh\n") {
		t.Fatalf("expected the configured hook command under Current:\n%s", &out)
	}
	joined := hookWarns[0].Detail + "\n" + hookWarns[1].Detail
	if !strings.Contains(joined, "/old/checkout/hooks/one-way-door-guard.sh") || !strings.Contains(joined, "<ENGENTIC_ROOT>/hooks/one-way-door-guard.sh") {
		t.Fatalf("unexpected hook warnings: %+v", hookWarns)
	}
	if strings.Contains(joined, "tokless") {
		t.Fatalf("unrelated hook command must not be flagged: %+v", hookWarns)
	}
}

func TestDoctorHookCommandPathHandlesRelativeHomeQuotedHomeAndBashWrapper(t *testing.T) {
	parent := t.TempDir()
	t.Chdir(parent)
	homeAbs := filepath.Join(parent, "rel-home")
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: homeAbs, Assets: &bundle, Only: []string{"claude-code", "codex"}},
		BackupRoot:  filepath.Join(homeAbs, ".agents", "backups"),
	}); err != nil {
		t.Fatal(err)
	}

	claudeSettings := filepath.Join(homeAbs, ".claude", "settings.json")
	if err := os.WriteFile(claudeSettings, []byte(`{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {"type": "command", "command": "$HOME/.agents/engentic/hooks/one-way-door-guard.sh"},
          {"type": "command", "command": "\"$HOME\"/.agents/engentic/hooks/one-way-door-guard.sh"},
          {"type": "command", "command": "bash $HOME/.agents/engentic/hooks/one-way-door-guard.sh"}
        ]
      }
    ]
  }
}`), 0o600); err != nil {
		t.Fatal(err)
	}

	// Pass relative --home "./rel-home" to ensure no false positives on official/quoted/bash hook commands.
	doc, err := RunDoctorWithOptions(DoctorOptions{
		Home:           "./rel-home",
		Only:           []string{"claude-code"},
		Assets:         &bundle,
		LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
		SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, c := range doc.Checks {
		if c.Check == "hook-command-path" {
			t.Fatalf("unexpected false-positive hook-command-path warning: %+v", c)
		}
	}
}

func TestExpandHomePrefixUserProfile(t *testing.T) {
	home := filepath.Join("home", "user")
	cases := map[string]string{
		"%USERPROFILE%/.agents/engentic/hooks/one-way-door-guard.sh":     filepath.Join(home, ".agents", "engentic", "hooks", "one-way-door-guard.sh"),
		"%USERPROFILE%\\.agents\\engentic\\hooks\\one-way-door-guard.sh": filepath.Join(home, ".agents", "engentic", "hooks", "one-way-door-guard.sh"),
	}
	normalize := func(s string) string { return strings.ReplaceAll(s, "\\", "/") }
	for token, want := range cases {
		if got := expandHomePrefix(token, home); normalize(got) != normalize(want) {
			t.Errorf("expandHomePrefix(%q) = %q, want %q", token, got, want)
		}
	}
}

// A %USERPROFILE% hook command written with backslashes must survive
// splitShellWords escapes and expand into the stable hooks directory.
func TestExtractHookScriptTokenUserProfileBackslash(t *testing.T) {
	got := extractHookScriptToken(`bash "%USERPROFILE%\.agents\engentic\hooks\one-way-door-guard.sh"`)
	want := `%USERPROFILE%\.agents\engentic\hooks\one-way-door-guard.sh`
	if got != want {
		t.Errorf("extractHookScriptToken backslash command = %q, want %q", got, want)
	}
}

func TestDoctorCoreOnlyHookNotesAreJSONOnly(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	for _, h := range []string{"pi", "antigravity", "copilot", "cursor"} {
		t.Run(h, func(t *testing.T) {
			home := t.TempDir()
			if _, err := ApplyInstall(ApplyOptions{
				PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{h}},
				BackupRoot:  filepath.Join(home, ".agents", "backups"),
			}); err != nil {
				t.Fatal(err)
			}
			doc, err := RunDoctorWithOptions(DoctorOptions{
				Home:           home,
				Only:           []string{h},
				Assets:         &bundle,
				LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
				SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
			})
			if err != nil {
				t.Fatal(err)
			}
			if doc.Status != "ok" {
				t.Fatalf("core-only %s doctor status = %s, checks=%+v", h, doc.Status, doc.Checks)
			}
			c, ok := findCheck(doc.Checks, "safety-hook")
			want := h + " has no safety hook (core-only harness); no hook coverage is installed or claimed."
			if !ok || c.Severity != "INFO" || c.Detail != want {
				t.Fatalf("want INFO safety-hook %q, got %+v", want, c)
			}
			var out strings.Builder
			if err := doc.WriteText(&out, DoctorTextOptions{}); err != nil {
				t.Fatal(err)
			}
			if strings.Contains(out.String(), "safety hook") {
				t.Fatalf("unexpected hook coverage for installed %s:\n%s", h, &out)
			}
		})
	}
	t.Run("mixed selection reports core-only only", func(t *testing.T) {
		home := t.TempDir()
		if _, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex", "pi"}},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		}); err != nil {
			t.Fatal(err)
		}
		doc, err := RunDoctorWithOptions(DoctorOptions{
			Home:           home,
			Only:           []string{"codex", "pi"},
			Assets:         &bundle,
			LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
			SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
		})
		if err != nil {
			t.Fatal(err)
		}
		var hookChecks []DoctorCheck
		for _, c := range doc.Checks {
			if c.Check == "safety-hook" {
				hookChecks = append(hookChecks, c)
			}
		}
		if len(hookChecks) != 1 || !strings.HasPrefix(hookChecks[0].Detail, "pi has no safety hook") {
			t.Fatalf("mixed doctor must flag pi only, got %+v", hookChecks)
		}
	})
	t.Run("text omits legacy hook notes for all core-only harnesses", func(t *testing.T) {
		home := t.TempDir()
		if _, err := ApplyInstall(ApplyOptions{PlanOptions: PlanOptions{
			Home: home, Assets: &bundle, Only: []string{"codex", "antigravity"},
		}}); err != nil {
			t.Fatal(err)
		}
		ownershipPath := DefaultOwnershipPath(home)
		ownership, err := LoadOwnershipManifest(ownershipPath, "", false)
		if err != nil {
			t.Fatal(err)
		}
		for path, entry := range ownership.ManagedFiles {
			if entry.Harness == "antigravity" {
				delete(ownership.ManagedFiles, path)
			}
		}
		if err := SaveOwnershipManifest(ownershipPath, ownership); err != nil {
			t.Fatal(err)
		}
		report, err := RunDoctorWithOptions(DoctorOptions{
			Home: home, Assets: &bundle,
			LookPath: func(string) (string, error) { return "", os.ErrNotExist },
		})
		if err != nil {
			t.Fatal(err)
		}
		for _, verbose := range []bool{false, true} {
			var out strings.Builder
			if err := report.WriteText(&out, DoctorTextOptions{Verbose: verbose}); err != nil {
				t.Fatal(err)
			}
			if strings.Contains(out.String(), "No safety hook:") ||
				strings.Contains(out.String(), "4 info") || strings.Contains(out.String(), "safety-hook / pi") {
				t.Fatalf("unexpected coverage (verbose=%t):\n%s", verbose, &out)
			}
		}
		for _, h := range []string{"pi", "antigravity", "copilot", "cursor"} {
			if !slices.ContainsFunc(report.Checks, func(check DoctorCheck) bool {
				return check.Check == "safety-hook" && strings.HasPrefix(check.Detail, h+" has no safety hook")
			}) {
				t.Errorf("missing legacy safety-hook diagnostic for %s", h)
			}
		}
	})
}

func TestDoctorSingleSharerCreditsSharedSkillLinks(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
		"engineer":   "---\nname: engineer\ndescription: Engineer.\n---\n",
	})
	apply := func(t *testing.T, home string, only []string) {
		t.Helper()
		if _, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: only},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		}); err != nil {
			t.Fatal(err)
		}
	}
	uninstall := func(t *testing.T, home string, only []string) {
		t.Helper()
		if _, err := ApplyUninstall(home, filepath.Join(home, ".agents", "backups"), only, ""); err != nil {
			t.Fatal(err)
		}
	}
	assertClean := func(t *testing.T, home, h string) {
		t.Helper()
		doc, err := RunDoctorWithOptions(DoctorOptions{
			Home:           home,
			Only:           []string{h},
			Assets:         &bundle,
			LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
			SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
		})
		if err != nil {
			t.Fatal(err)
		}
		for _, c := range doc.Checks {
			if c.Check == "stale-skill-set" && strings.Contains(c.Detail, "Installed skill set for "+h+" ") {
				t.Fatalf("doctor --only %s false stale-skill-set: %+v", h, c)
			}
			if c.Severity == "FAIL" {
				t.Fatalf("doctor --only %s FAIL check: %+v", h, c)
			}
		}
		if doc.Status != "ok" {
			t.Fatalf("doctor --only %s status=%s checks=%+v", h, doc.Status, doc.Checks)
		}
		c, ok := findCheck(doc.Checks, "managed-symlinks")
		if !ok || c.Severity != "PASS" || !strings.Contains(c.Detail, "resolve cleanly") {
			t.Fatalf("doctor --only %s: want managed-symlinks PASS, got %+v", h, c)
		}
		if h == "pi" {
			c, ok := findCheck(doc.Checks, "safety-hook")
			if !ok || c.Detail != "pi has no safety hook (core-only harness); no hook coverage is installed or claimed." {
				t.Fatalf("doctor --only pi: want pinned safety-hook note, got %+v", c)
			}
		}
	}

	t.Run("joint install, each single-sharer doctor clean", func(t *testing.T) {
		home := t.TempDir()
		apply(t, home, []string{"codex", "pi"})
		assertClean(t, home, "pi")
		assertClean(t, home, "codex")
	})
	t.Run("joint install pi+codex order, each single-sharer doctor clean", func(t *testing.T) {
		home := t.TempDir()
		apply(t, home, []string{"pi", "codex"})
		assertClean(t, home, "pi")
		assertClean(t, home, "codex")
	})
	t.Run("after uninstall codex, pi doctor clean", func(t *testing.T) {
		home := t.TempDir()
		apply(t, home, []string{"codex", "pi"})
		uninstall(t, home, []string{"codex"})
		assertClean(t, home, "pi")
	})
	t.Run("after uninstall pi, codex doctor clean", func(t *testing.T) {
		home := t.TempDir()
		apply(t, home, []string{"codex", "pi"})
		uninstall(t, home, []string{"pi"})
		assertClean(t, home, "codex")
	})
	t.Run("after uninstall pi, retained skills do not imply pi coverage", func(t *testing.T) {
		home := t.TempDir()
		apply(t, home, []string{"pi", "codex"})
		uninstall(t, home, []string{"pi"})
		assertClean(t, home, "codex")
		report, err := RunDoctorWithOptions(DoctorOptions{Home: home, Assets: &bundle})
		if err != nil {
			t.Fatal(err)
		}
		var out strings.Builder
		if err := report.WriteText(&out, DoctorTextOptions{}); err != nil {
			t.Fatal(err)
		}
		if strings.Contains(out.String(), "No safety hook:") {
			t.Fatalf("unexpected coverage after uninstalling pi:\n%s", &out)
		}
	})
	t.Run("incremental pi after codex-only, pi doctor clean", func(t *testing.T) {
		home := t.TempDir()
		apply(t, home, []string{"codex"})
		apply(t, home, []string{"pi"})
		assertClean(t, home, "pi")
		assertClean(t, home, "codex")
	})
}

// A quoted Windows drive-letter hook path must keep its backslashes:
// inside double quotes a backslash escapes only " or \ itself.
func TestExtractHookScriptTokenQuotedDriveLetterPath(t *testing.T) {
	got := extractHookScriptToken(`bash "C:\Users\me\.agents\engentic\hooks\one-way-door-guard.sh"`)
	want := `C:\Users\me\.agents\engentic\hooks\one-way-door-guard.sh`
	if got != want {
		t.Errorf("extractHookScriptToken drive-letter command = %q, want %q", got, want)
	}
}
