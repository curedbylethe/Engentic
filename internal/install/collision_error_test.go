package install

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestCollisionErrorSingleShowsFullPathAndSteps(t *testing.T) {
	home := t.TempDir()
	blocked := []Collision{{Path: home + "/.claude/skills/quick-task", Reason: "existing non-owned file or directory at target path"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: home, Only: []string{"claude-code", "codex"}}}, "").Error()
	quotedHome := shellQuoteForError(filepath.Clean(home))

	for _, want := range []string{
		"Refusing install due to non-owned target collisions: 1 target(s)",
		"Nothing was changed.",
		"TARGET",
		"STATE",
		blocked[0].Path,
		"engentic install --migrate --dry-run --home " + quotedHome + " --only claude-code --only codex",
		"engentic install --migrate --apply --review-token <TOKEN from the latest preview>",
		"move the existing target manually",
		"engentic install --apply --home " + quotedHome + " --only claude-code --only codex",
	} {
		if !strings.Contains(msg, want) {
			t.Fatalf("collision error missing %q:\n%s", want, msg)
		}
	}
}

func TestCollisionErrorManyGroupsByDirectory(t *testing.T) {
	var blocked []Collision
	for i := 0; i < 13; i++ {
		blocked = append(blocked, Collision{
			Path:   fmt.Sprintf("/home/u/.claude/skills/skill-%02d", i),
			Reason: "existing non-owned symlink points to '/old/current/skills/skill'",
		})
	}
	for i := 0; i < 13; i++ {
		blocked = append(blocked, Collision{
			Path:   fmt.Sprintf("/home/u/.config/opencode/skills/skill-%02d", i),
			Reason: "existing non-owned symlink points to '/old/current/skills/skill'",
		})
	}
	userHome, err := os.UserHomeDir()
	if err != nil || userHome == "" {
		t.Skip("no user home")
	}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: userHome}}, "").Error()
	if strings.Count(msg, "/home/u/.claude/skills/") != 1 {
		t.Fatalf("expected one grouped .claude line:\n%s", msg)
	}
	for _, want := range []string{"26 target(s)", "LOCATION", "TARGETS", "STATE", "skill-00", "skill-12", "existing non-owned symlink", "--migrate --dry-run"} {
		if !strings.Contains(msg, want) {
			t.Fatalf("grouped collision error missing %q:\n%s", want, msg)
		}
	}
	// Default home is not reproduced in suggested commands.
	if strings.Contains(msg, "--home "+userHome) {
		t.Fatalf("unexpected --home for default home:\n%s", msg)
	}
}

func TestCollisionErrorSanitizesCells(t *testing.T) {
	blocked := []Collision{{Path: "/h/a\tb", Reason: "bad\nreason\ttab\ffeed\vmore\rend"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: "/h"}}, "").Error()
	if !strings.Contains(msg, "bad reason tab feed more end") || !strings.Contains(msg, "/h/a b") {
		t.Fatalf("cell control characters not sanitized to spaces:\n%s", msg)
	}
}

func TestCollisionErrorPreservesInvalidUTF8(t *testing.T) {
	// Unix filenames may hold invalid UTF-8 bytes; the table must pass
	// them through byte-for-byte so the path stays copyable.
	blocked := []Collision{{Path: "/h/a\xff\tb", Reason: "bad\xffreason"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: "/h"}}, "").Error()
	if !strings.Contains(msg, "/h/a\xff b") || !strings.Contains(msg, "bad\xffreason") {
		t.Fatalf("invalid UTF-8 bytes not preserved in table:\n%q", msg)
	}
	if strings.Contains(msg, "\uFFFD") {
		t.Fatalf("invalid UTF-8 bytes replaced with U+FFFD:\n%q", msg)
	}
}

func TestCollisionErrorMigrateModeGuidesToFreshPreview(t *testing.T) {
	blocked := []Collision{{Path: "/h/.local/bin/engentic", Reason: "outside migration scope"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: "/h"}, Migrate: true}, "").Error()
	quotedH := shellQuoteForError(filepath.Clean("/h"))
	for _, want := range []string{
		"move the existing target manually",
		"engentic install --migrate --dry-run --home " + quotedH,
		"engentic install --migrate --apply --review-token <TOKEN from step 2>",
		"engentic install --apply --home " + quotedH,
	} {
		if !strings.Contains(msg, want) {
			t.Fatalf("migrate-mode error missing %q:\n%s", want, msg)
		}
	}
}

func TestCollisionErrorGroupCap(t *testing.T) {
	var blocked []Collision
	for i := 0; i < 7; i++ {
		blocked = append(blocked, Collision{
			Path:   fmt.Sprintf("/h/dir-%d/target", i),
			Reason: "existing non-owned symlink points to '/old/target'",
		})
	}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: "/h"}}, "").Error()
	for _, want := range []string{"7 target(s)", "LOCATION", "... and 2 more target(s) in 2 more location(s)"} {
		if !strings.Contains(msg, want) {
			t.Fatalf("group-cap collision error missing %q:\n%s", want, msg)
		}
	}
	for i := 0; i < 5; i++ {
		if want := fmt.Sprintf("dir-%d/", i); !strings.Contains(msg, want) {
			t.Fatalf("group-cap error should show %q within the cap:\n%s", want, msg)
		}
	}
	for i := 5; i < 7; i++ {
		if want := fmt.Sprintf("dir-%d/", i); strings.Contains(msg, want) {
			t.Fatalf("group-cap error should hide %q beyond the cap:\n%s", want, msg)
		}
	}
	if n := strings.Count(msg, "dir-"); n != 5 {
		t.Fatalf("group-cap error should show exactly 5 location rows, found %d dir- mentions:\n%s", n, msg)
	}
}

func TestCollisionErrorQuotesFlagValues(t *testing.T) {
	blocked := []Collision{{Path: "/h/.claude/skills/x", Reason: "existing non-owned file or directory at target path"}}
	home := filepath.Join(string(os.PathSeparator)+"h", "a $b")
	own := filepath.Join(string(os.PathSeparator)+"h", "own'file.json")
	msg := collisionError(blocked,
		ApplyOptions{PlanOptions: PlanOptions{Home: home}},
		own).Error()
	quotedOwn := shellQuoteForError(own)
	for _, want := range []string{"--home '" + home + "'", "--ownership-file " + quotedOwn} {
		if !strings.Contains(msg, want) {
			t.Fatalf("collision error missing quoted %q:\n%s", want, msg)
		}
	}
}

func TestCollisionErrorQuotesEmptyOnlyValue(t *testing.T) {
	blocked := []Collision{{Path: "/h/.claude/skills/x", Reason: "existing non-owned file or directory at target path"}}
	msg := collisionError(blocked,
		ApplyOptions{PlanOptions: PlanOptions{Home: "/h", Only: []string{""}}}, "").Error()
	if !strings.Contains(msg, "--only ''") {
		t.Fatalf("empty --only value not quoted as '':\n%s", msg)
	}
}

func TestShellQuoteForError(t *testing.T) {
	// posix/ps differ only for embedded apostrophes: POSIX uses '\'',
	// PowerShell doubles the apostrophe. No single form serves both.
	for _, tc := range []struct{ in, posix, ps string }{
		{"", "''", "''"},
		{"plain", "plain", "plain"},
		{"/h/a=b", "/h/a=b", "/h/a=b"},
		{"/h/a%b^c", "/h/a%b^c", "/h/a%b^c"},
		{"=cmd", "'=cmd'", "'=cmd'"},
		{"%1", "'%1'", "'%1'"},
		{"^neg", "'^neg'", "'^neg'"},
		{"a'b", `'a'\''b'`, `'a''b'`},
		{"a''b", `'a'\'''\''b'`, `'a''''b'`},
		{"a $b`c", "'a $b`c'", "'a $b`c'"},
		{"a\\b", "'a\\b'", "'a\\b'"},
		{"a\nb", "'a\nb'", "'a\nb'"},
		{"a\xffb c", "'a\xffb c'", "'a\xffb c'"},
		{"~u", "'~u'", "'~u'"},
		{"a\tb", "'a\tb'", "'a\tb'"},
	} {
		if got := quoteShellValue(tc.in, false); got != tc.posix {
			t.Errorf("POSIX quote(%q) = %q, want %q", tc.in, got, tc.posix)
		}
		if got := quoteShellValue(tc.in, true); got != tc.ps {
			t.Errorf("PowerShell quote(%q) = %q, want %q", tc.in, got, tc.ps)
		}
	}
	// Host wiring: shellQuoteForError picks the style from GOOS/env.
	wantHost := quoteShellValue("a'b", usePowerShellQuoting(runtime.GOOS, os.Getenv("MSYSTEM"), os.Getenv("SHELL")))
	if got := shellQuoteForError("a'b"); got != wantHost {
		t.Errorf("shellQuoteForError host wiring = %q, want %q", got, wantHost)
	}
}

func TestUsePowerShellQuoting(t *testing.T) {
	for _, tc := range []struct {
		goos, msystem, shell string
		want                 bool
	}{
		{"darwin", "", "/bin/zsh", false},
		{"linux", "", "/bin/bash", false},
		{"windows", "", "", true},
		{"windows", "", "C:\\Program Files\\PowerShell\\7\\pwsh.exe", true},
		{"windows", "MINGW64", "/usr/bin/bash", false},
		{"windows", "", "/usr/bin/bash", false},
		{"windows", "", "/bin/sh", false},
	} {
		if got := usePowerShellQuoting(tc.goos, tc.msystem, tc.shell); got != tc.want {
			t.Errorf("usePowerShellQuoting(%q, %q, %q) = %v, want %v", tc.goos, tc.msystem, tc.shell, got, tc.want)
		}
	}
}

func TestCollisionErrorDashLeadingFlagValues(t *testing.T) {
	blocked := []Collision{{Path: "/h/.claude/skills/x", Reason: "existing non-owned file or directory at target path"}}
	msg := collisionError(blocked,
		ApplyOptions{PlanOptions: PlanOptions{Home: "-foo", Only: []string{"-x"}}},
		"-own.json").Error()
	for _, want := range []string{"--home=-foo", "--only=-x", "--ownership-file=-own.json"} {
		if !strings.Contains(msg, want) {
			t.Fatalf("dash-leading flag value not reproduced attached as %q:\n%s", want, msg)
		}
	}
	for _, bad := range []string{"--home -foo", "--only -x", "--ownership-file -own.json"} {
		if strings.Contains(msg, bad) {
			t.Fatalf("dash-leading flag value reproduced in rejected space form %q:\n%s", bad, msg)
		}
	}
}
