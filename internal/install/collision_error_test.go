package install

import (
	"fmt"
	"os"
	"path/filepath"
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
	if strings.Contains(msg, "dir-6/") {
		t.Fatalf("group-cap error should hide groups beyond the cap:\n%s", msg)
	}
}

func TestCollisionErrorQuotesFlagValues(t *testing.T) {
	blocked := []Collision{{Path: "/h/.claude/skills/x", Reason: "existing non-owned file or directory at target path"}}
	home := filepath.Join(string(os.PathSeparator)+"h", "a $b")
	own := filepath.Join(string(os.PathSeparator)+"h", "own file.json")
	msg := collisionError(blocked,
		ApplyOptions{PlanOptions: PlanOptions{Home: home}},
		own).Error()
	for _, want := range []string{"--home '" + home + "'", "--ownership-file '" + own + "'"} {
		if !strings.Contains(msg, want) {
			t.Fatalf("collision error missing quoted %q:\n%s", want, msg)
		}
	}
}
