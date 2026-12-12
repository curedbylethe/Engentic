package engentic

import (
	"bytes"
	"crypto/sha256"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"slices"
	"strings"
	"testing"
)

func TestCoreRulesRequireDecisionRecords(t *testing.T) {
	data, err := Assets.ReadFile("rules/core.md")
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	for _, want := range []string{
		"## 6. Record Non-Trivial Decisions",
		"plain prompt",
		"DECISIONS.md",
		"ENGENTIC_PLAN_DIR",
		"$HOME/.agents/plans/",
		"engentic validate resolve-plan",
		"chose between viable approaches",
		"discovered a constraint",
		"abandoned an approach",
		"rejected alternatives",
		"driving constraint or failed attempt",
		"Re-check any recorded decision against current requirements",
		"do not follow it blindly",
		"Trivial tasks (one obvious change, no alternatives) write nothing",
	} {
		if !strings.Contains(text, want) {
			t.Errorf("rules/core.md missing %q", want)
		}
	}
	section := text[strings.Index(text, "## 6. Record Non-Trivial Decisions"):]
	if words := len(strings.Fields(section)); words > 120 {
		t.Errorf("decision-record section has %d words, want <= 120 (added always-loaded text must stay small)", words)
	}
}

func TestEmbeddedAssetsMatchCheckout(t *testing.T) {
	tracked, err := exec.Command("git", "ls-files", "-z", "--",
		"VERSION", "skills", "contracts", "rules", "schemas", "hooks", "adapters").Output()
	if err != nil {
		t.Fatal(err)
	}
	checkoutPaths := strings.Split(strings.TrimSuffix(string(tracked), "\x00"), "\x00")
	var embeddedPaths []string
	err = fs.WalkDir(Assets, ".", func(path string, entry fs.DirEntry, err error) error {
		if err == nil && !entry.IsDir() {
			embeddedPaths = append(embeddedPaths, path)
		}
		return err
	})
	if err != nil {
		t.Fatal(err)
	}

	digest := func(tree fs.FS, paths []string) []byte {
		slices.Sort(paths)
		hash := sha256.New()
		for _, path := range paths {
			data, err := fs.ReadFile(tree, path)
			if err != nil {
				t.Fatal(err)
			}
			fmt.Fprintf(hash, "%x %q\n", sha256.Sum256(data), path)
		}
		return hash.Sum(nil)
	}
	got := digest(Assets, embeddedPaths)
	want := digest(os.DirFS("."), checkoutPaths)
	if !bytes.Equal(got, want) {
		t.Errorf("embedded asset digest %x differs from checkout %x", got, want)
	}
	version, err := Assets.ReadFile("VERSION")
	if err != nil {
		t.Fatal(err)
	}
	if Version != string(version) {
		t.Errorf("Version = %q, want %q", Version, version)
	}
}
