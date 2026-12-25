package install

import (
	"bytes"
	"fmt"
	"regexp"
	"strings"
	"testing"

	"github.com/rivo/uniseg"
)

func TestDoctorLegacyHookLiterals(t *testing.T) {
	path := "/config/" + strings.Repeat("界e\u0301👩‍💻/long-path-", 12) + "  settings.json"
	report := DoctorReport{
		Status: "ok",
		Checks: []DoctorCheck{legacySafetyHookFinding("claude-code", path, "", "", legacySafetyHookCommand, false)},
	}
	for _, width := range []int{32, 60, 80, 100, 120} {
		t.Run(fmt.Sprint(width), func(t *testing.T) {
			var out bytes.Buffer
			if err := report.WriteText(&out, DoctorTextOptions{Width: width, Unicode: true}); err != nil {
				t.Fatal(err)
			}
			for _, value := range []string{path, legacySafetyHookCommand, legacySafetyHookGuide} {
				if !strings.Contains(out.String(), value+"\n") {
					t.Errorf("literal %q missing or wrapped:\n%s", value, &out)
				}
			}
			if !strings.Contains(out.String(), "Safety hooks") || !strings.Contains(out.String(), "1 warning") {
				t.Errorf("missing safety hook warning diagnostic:\n%s", &out)
			}
		})
	}
}

func TestDoctorTextMixedEvidence(t *testing.T) {
	stale := func(harness, obsolete string) DoctorCheck {
		return DoctorCheck{
			Severity: "WARN", Check: "stale-skill-set", Detail: harness + " obsolete: " + obsolete,
			text: doctorPresentation{title: "Outdated skill sets", harness: harness, obsolete: []string{obsolete}, command: doctorReinstall},
		}
	}
	path := "/config/" + strings.Repeat("界e\u0301👩‍💻/long-path-", 12) + "  exact.json"
	report := DoctorReport{
		Status: "fail", BinaryVersion: "0.7.1",
		Checks: []DoctorCheck{
			{Severity: "PASS", Check: "materialized-release", Detail: "Verbose success detail 0.7.1-0123456789ab"},
			stale("codex", "legacy-plan"), stale("pi", "legacy-plan"), stale("opencode", "other-plan"),
		},
		Toolchain: &ToklessVerification{Checks: []ToklessCheck{
			{Harness: "codex", Tool: "rtk", DoctorCheck: DoctorCheck{Severity: "PASS", Check: "toolchain", Detail: "Configured (static check)."}},
			{Harness: "codex", Tool: "codegraph", Evidence: "/config.toml", DoctorCheck: DoctorCheck{
				Severity: "FAIL", Check: "toolchain", Detail: "Expected wiring missing. Run Engentic setup and select this harness and tool.",
			}},
			{Harness: "opencode", Tool: "projectmem", Evidence: path, DoctorCheck: DoctorCheck{
				Severity: "UNVERIFIED", Check: "toolchain", Detail: "Cannot read configuration.\x1b[2J",
			}},
		}},
	}
	ansi := regexp.MustCompile("\x1b\\[[0-9;]*m")
	for _, width := range []int{60, 80, 100, 120} {
		t.Run(fmt.Sprint(width), func(t *testing.T) {
			var out bytes.Buffer
			if err := report.WriteText(&out, DoctorTextOptions{Width: width, Color: true, Unicode: true, ScopeFlags: []string{"--only"}}); err != nil {
				t.Fatal(err)
			}
			raw := out.String()
			for _, style := range []string{"\x1b[1;31m✕", "\x1b[33m◈", "\x1b[32m", "\x1b[2;36m·", "\x1b[1;36mengentic install --apply"} {
				if !strings.Contains(raw, style) {
					t.Errorf("missing style %q", style)
				}
			}
			if strings.Contains(raw, "\x1b[2J") {
				t.Error("unsafe control sequence in diagnostic value")
			}
			plain := ansi.ReplaceAllString(raw, "")
			words := strings.Join(strings.Fields(plain), " ")
			for _, token := range []string{
				"Installation requires attention", "1 failed 3 warnings 1 unverified 2 passed",
				"Harnesses codex, pi", "Obsolete 1 skill each", "Harness opencode", "Evidence /config.toml",
				"Static checks. Runtime availability is unverified.",
				"Keep --only when running installer recovery commands.",
			} {
				if !strings.Contains(words, token) {
					t.Errorf("missing %q in\n%s", token, plain)
				}
			}
			if strings.Count(plain, "Outdated skill sets") != 2 || strings.Count(plain, doctorReinstall) != 1 ||
				strings.Contains(plain, "legacy-plan") || strings.Contains(plain, "Verbose success detail") {
				t.Fatalf("grouping, recovery, or details changed:\n%s", plain)
			}
			if strings.Index(plain, "\nFAILURES\n") > strings.Index(plain, "\nWARNINGS\n") ||
				strings.Index(plain, "\nWARNINGS\n") > strings.Index(plain, "\nUNVERIFIED\n") {
				t.Errorf("incorrect severity order:\n%s", plain)
			}
			if !strings.Contains(plain, "\n    "+path+"\n") {
				t.Error("long evidence path must occupy one logical line")
			}
			for _, line := range strings.Split(plain, "\n") {
				if line == "    "+path {
					continue
				}
				if widthOfLine := uniseg.StringWidth(line); widthOfLine > width {
					t.Errorf("%d-column report produced a %d-column line: %s", width, widthOfLine, line)
				}
			}
		})
	}
	var out bytes.Buffer
	if err := report.WriteText(&out, DoctorTextOptions{Width: 80, Verbose: true}); err != nil {
		t.Fatal(err)
	}
	for _, token := range []string{"FULL DETAILS", "0.7.1-0123456789ab", "codex obsolete: legacy-plan", "pi obsolete: legacy-plan", "other-plan"} {
		if !strings.Contains(out.String(), token) {
			t.Errorf("verbose report lacks %q:\n%s", token, &out)
		}
	}
	if strings.ContainsAny(out.String(), "\x1b✕◈✓·─") {
		t.Fatalf("ASCII report contains styling: %s", &out)
	}
}

func TestDoctorWrapKeepsGraphemeClusters(t *testing.T) {
	for _, test := range []struct {
		value string
		width int
		first string
	}{
		{"A👩‍💻B", 2, "A"},
		{"A👩‍💻B", 3, "A👩‍💻"},
		{"界e\u0301X", 3, "界e\u0301"},
		{"ab  cd", 4, "ab  "},
		{"ab cd", 4, "ab "},
	} {
		if got := test.value[:doctorWrapCut(test.value, test.width)]; got != test.first {
			t.Errorf("wrap %q at %d: got %q, want %q", test.value, test.width, got, test.first)
		}
	}
}

func TestDoctorRecoveryKeepsCommandsAndScope(t *testing.T) {
	const command = "engentic install --with-tools --apply --only opencode"
	report := DoctorReport{
		Status: "incomplete",
		Toolchain: &ToklessVerification{Checks: []ToklessCheck{{
			Harness: "opencode",
			DoctorCheck: DoctorCheck{
				Severity: "UNVERIFIED", Check: "toolchain",
				text: doctorPresentation{title: "Tokless integration requires OpenCode v2", command: command},
			},
		}}},
	}
	var out bytes.Buffer
	if err := report.WriteText(&out, DoctorTextOptions{Width: 60, ScopeFlags: []string{"--home", "--only"}}); err != nil {
		t.Fatal(err)
	}
	for _, line := range []string{
		"    " + command + "\n",
		"Add --verbose to this invocation.",
		"Use --json with the same scope.",
	} {
		if !strings.Contains(out.String(), line) {
			t.Errorf("missing %q in\n%s", line, &out)
		}
	}
}
