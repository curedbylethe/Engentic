package install

import (
	"fmt"
	"os"
	"strings"
	"testing"
)

func TestCollisionErrorSingleShowsFullPathAndSteps(t *testing.T) {
	home := t.TempDir()
	blocked := []Collision{{Path: home + "/.claude/skills/quick-task", Reason: "existing non-owned file or directory at target path"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: home, Only: []string{"claude-code"}}}, "").Error()

	for _, want := range []string{
		"Refusing install due to non-owned target collisions: 1 target(s)",
		"Nothing was changed.",
		"TARGET",
		"STATE",
		blocked[0].Path,
		"engentic install --migrate --dry-run --home " + home + " --only claude-code",
		"engentic install --migrate --apply --review-token <TOKEN from the latest preview>",
		"move the existing target manually",
		"engentic install --apply --home " + home + " --only claude-code",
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
	blocked := []Collision{{Path: "/h/a\tb", Reason: "bad\nreason\ttab"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: "/h"}}, "").Error()
	if !strings.Contains(msg, "bad reason tab") || !strings.Contains(msg, "/h/a b") {
		t.Fatalf("cell control characters not sanitized to spaces:\n%s", msg)
	}
}

func TestCollisionErrorMigrateModeSkipsPreviewStep(t *testing.T) {
	blocked := []Collision{{Path: "/h/.local/bin/engentic", Reason: "outside migration scope"}}
	msg := collisionError(blocked, ApplyOptions{PlanOptions: PlanOptions{Home: "/h"}, Migrate: true}, "").Error()
	if strings.Contains(msg, "--migrate --dry-run") {
		t.Fatalf("migrate-mode error should not send user back to preview:\n%s", msg)
	}
	if !strings.Contains(msg, "move the existing target manually") || !strings.Contains(msg, "engentic install --apply --home /h") {
		t.Fatalf("migrate-mode error missing manual-move guidance:\n%s", msg)
	}
}
