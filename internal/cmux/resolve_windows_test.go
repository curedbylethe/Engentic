//go:build windows

package cmux

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Regression for #112: resolvePath must keep the volume (drive) instead of
// producing a leading-separator path like \C:\... that filepath.Join results
// never match.
func TestResolvePathWindowsVolume(t *testing.T) {
	root := t.TempDir()
	wantRoot := filepath.Clean(root)
	if r, err := filepath.EvalSymlinks(root); err == nil {
		wantRoot = r
	}
	vol := filepath.VolumeName(wantRoot)
	if vol == "" {
		t.Fatalf("test tempdir %q has no volume", wantRoot)
	}

	if got := resolvePath(root); got != wantRoot {
		t.Fatalf("resolvePath(%q) = %q, want %q", root, got, wantRoot)
	}
	if got := resolvePath(root); strings.HasPrefix(got, `\`) && !strings.HasPrefix(got, `\\`) {
		t.Fatalf("resolvePath(%q) = %q, has leading separator before volume", root, got)
	}

	// Missing components stay lexical; ".." folds against the resolved prefix.
	missing := filepath.Join(wantRoot, "missing", "..", ".git")
	if got, want := resolvePath(missing), filepath.Join(wantRoot, ".git"); got != want {
		t.Fatalf("resolvePath(%q) = %q, want %q", missing, got, want)
	}

	// Git emits forward slashes on Windows; those must resolve identically.
	slashMissing := filepath.ToSlash(wantRoot) + "/nope/../.git"
	if got, want := resolvePath(slashMissing), filepath.Join(wantRoot, ".git"); got != want {
		t.Fatalf("resolvePath(%q) = %q, want %q", slashMissing, got, want)
	}

	// ".." never climbs above the volume root.
	above := vol + `\..\b`
	if got, want := resolvePath(above), filepath.Join(vol+`\`, "b"); got != want {
		t.Fatalf("resolvePath(%q) = %q, want %q", above, got, want)
	}
	if got := resolvePath(vol + `\`); got != filepath.Clean(vol+`\`) {
		t.Fatalf("resolvePath(volume root) = %q, want %q", got, filepath.Clean(vol+`\`))
	}

	// Relative resolveAgainst, as used for git's --git-common-dir output.
	if got, want := resolveAgainst(root, ".git"), filepath.Join(wantRoot, ".git"); got != want {
		t.Fatalf("resolveAgainst(%q, .git) = %q, want %q", root, got, want)
	}
	// isInside agrees across volumes.
	otherVol := "D:"
	if vol == "D:" {
		otherVol = "C:"
	}
	if isInside(filepath.Join(otherVol+`\`, "x"), wantRoot) {
		t.Fatalf("isInside cross-volume reported true")
	}
	if !isInside(filepath.Join(wantRoot, "a", "b"), wantRoot) {
		t.Fatalf("isInside(%q, %q) = false, want true", filepath.Join(wantRoot, "a", "b"), wantRoot)
	}

	// Existing directories resolve through EvalSymlinks to the same top.
	sub := filepath.Join(wantRoot, "sub")
	if err := os.MkdirAll(sub, 0755); err != nil {
		t.Fatal(err)
	}
	if got := resolvePath(sub); got != filepath.Clean(sub) {
		t.Fatalf("resolvePath(%q) = %q, want %q", sub, got, filepath.Clean(sub))
	}
}
