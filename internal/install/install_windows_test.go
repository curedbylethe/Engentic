//go:build windows

package install

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func windowsBundle(version string) AssetBundle {
	return makeBundle(version, "# Core "+version+"\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
}

func TestWindowsJunctionRoundTripThroughStore(t *testing.T) {
	home := t.TempDir()
	releaseDir1, id1, _, created, err := MaterializeRelease(home, windowsBundle("0.4.0"))
	if err != nil || !created {
		t.Fatalf("materialize 1: created=%v err=%v", created, err)
	}
	releaseDir2, id2, _, created, err := MaterializeRelease(home, windowsBundle("0.5.0"))
	if err != nil || !created {
		t.Fatalf("materialize 2: created=%v err=%v", created, err)
	}
	if id1 == id2 {
		t.Fatal("distinct bundles must yield distinct release IDs")
	}

	assetsRoot := filepath.Join(home, ".agents", "agent-kit")
	current := filepath.Join(assetsRoot, "current")
	if err := os.MkdirAll(assetsRoot, 0o755); err != nil {
		t.Fatal(err)
	}
	// Create the release selector the way ApplyInstall does: desired target
	// goes through desiredLinkTarget, so a relative POSIX target becomes an
	// absolute junction target on Windows.
	relTarget := desiredLinkTarget(current, filepath.Join("releases", id1))
	if !filepath.IsAbs(relTarget) {
		t.Fatalf("desired junction target %q is not absolute", relTarget)
	}
	if err := createSymlink(relTarget, current); err != nil {
		t.Fatalf("create current junction: %v", err)
	}
	if !isSymlink(current) {
		t.Fatal("current junction must be detected as a link")
	}
	if !isRealDir(releaseDir1) {
		t.Fatal("release dir must be a real directory")
	}
	got, err := os.Readlink(current)
	if err != nil {
		t.Fatal(err)
	}
	if !linkMatchesAt(current, got, releaseDir1) {
		t.Fatalf("Readlink(current) = %q, want %q", got, releaseDir1)
	}
	resolved, err := resolveOwnedLink(current)
	if err != nil || !isRealDir(resolved) {
		t.Fatalf("resolveOwnedLink(current) = %q, %v", resolved, err)
	}
	if _, err := VerifyReleaseDir(resolved, "", ""); err != nil {
		t.Fatalf("VerifyReleaseDir through current: %v", err)
	}

	// Swap current to the second release via the atomic replace path.
	if err := atomicSymlinkReplace(current, releaseDir2); err != nil {
		t.Fatalf("atomicSymlinkReplace current: %v", err)
	}
	got, err = os.Readlink(current)
	if err != nil {
		t.Fatal(err)
	}
	if !linkMatchesAt(current, got, releaseDir2) {
		t.Fatalf("after swap Readlink(current) = %q, want %q", got, releaseDir2)
	}

	// Removing the junction removes only the link.
	if err := os.Remove(current); err != nil {
		t.Fatal(err)
	}
	if _, err := VerifyReleaseDir(releaseDir2, "", ""); err != nil {
		t.Fatalf("release 2 must survive junction removal: %v", err)
	}
	if _, err := VerifyReleaseDir(releaseDir1, "", ""); err != nil {
		t.Fatalf("release 1 must survive junction removal: %v", err)
	}
}

func TestWindowsDanglingJunctionRefused(t *testing.T) {
	home := t.TempDir()
	bundle := windowsBundle("0.4.0")
	releaseID, _, _, err := ReleaseIdentity(bundle)
	if err != nil {
		t.Fatal(err)
	}
	releasesDir := filepath.Join(home, ".agents", "agent-kit", "releases")
	if err := os.MkdirAll(releasesDir, 0o755); err != nil {
		t.Fatal(err)
	}
	releaseDir := filepath.Join(releasesDir, releaseID)
	missing := filepath.Join(home, "nope", "missing-target")
	if err := createJunction(releaseDir, missing); err != nil {
		t.Fatalf("create dangling junction: %v", err)
	}
	if !isSymlink(releaseDir) || pathExistsFollow(releaseDir) {
		t.Fatalf("dangling junction: isSymlink=%v existsFollow=%v", isSymlink(releaseDir), pathExistsFollow(releaseDir))
	}
	if _, err := VerifyReleaseDir(releaseDir, "", ""); err == nil {
		t.Fatal("VerifyReleaseDir must refuse a junction release path")
	}
	if _, _, _, _, err := MaterializeRelease(home, bundle); err == nil || !strings.Contains(err.Error(), "differs") {
		t.Fatalf("MaterializeRelease onto dangling junction err = %v, want differs refusal", err)
	}

	// Backup walker refuses a tree containing a junction entry.
	root := t.TempDir()
	tree := filepath.Join(root, "tree")
	if err := os.MkdirAll(tree, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(tree, "a.txt"), []byte("a"), 0o644); err != nil {
		t.Fatal(err)
	}
	outside := filepath.Join(root, "outside")
	if err := os.MkdirAll(outside, 0o755); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(outside, "marker.txt")
	if err := os.WriteFile(marker, []byte("stay"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := createJunction(filepath.Join(tree, "link"), outside); err != nil {
		t.Fatal(err)
	}
	if _, err := createPrivateBackupDirectory(tree, filepath.Join(root, "backup")); err == nil {
		t.Fatal("backup walker must refuse a junction entry")
	}
	if data, err := os.ReadFile(marker); err != nil || string(data) != "stay" {
		t.Fatalf("junction target must be untouched: %q, %v", data, err)
	}
	// Migration snapshot likewise refuses.
	if _, err := migrationSnapshot(tree); err == nil {
		t.Fatal("migrationSnapshot must refuse a junction entry")
	}
}

func TestWindowsCaseFoldedOwnershipKeys(t *testing.T) {
	a := canonicalOwnershipKey(`C:\Users\X\.Agents\Agent-Kit\Current`)
	b := canonicalOwnershipKey("c:/users/x/.agents/agent-kit/current")
	if a != b {
		t.Fatalf("canonical keys differ: %q vs %q", a, b)
	}
	m := &OwnershipManifest{
		Version:         OwnershipSchemaVersion,
		ManagedFiles:    map[string]ManagedFileMeta{},
		ManagedSymlinks: map[string]ManagedSymlinkMeta{},
		ManagedReleases: map[string]ManagedReleaseMeta{},
	}
	m.setSymlinkMeta(`C:\Users\X\Current`, ManagedSymlinkMeta{Kind: "release"})
	if _, ok := m.symlinkMeta("c:/users/x/current"); !ok {
		t.Fatal("case/slash-variant lookup must hit")
	}
	// Collision: same folded key overwrites, one entry remains.
	m.setSymlinkMeta("c:/USERS/x/CURRENT", ManagedSymlinkMeta{Kind: "asset"})
	if len(m.ManagedSymlinks) != 1 {
		t.Fatalf("case-folded collision left %d entries", len(m.ManagedSymlinks))
	}
	if meta, _ := m.symlinkMeta(`C:\users\X\current`); meta.Kind != "asset" {
		t.Fatalf("collision winner kind = %q", meta.Kind)
	}

	// Save/load round trip: stored form is folded, matches across casing.
	dir := t.TempDir()
	ownerPath := filepath.Join(dir, "agent-kit-ownership.json")
	m.setFileMeta(`C:\Users\X\Rules.md`, ManagedFileMeta{Harness: "claude-code", FileSHA256: "abc"})
	m.setReleaseMeta(`C:\Users\X\Releases\1.0.0-abc`, ManagedReleaseMeta{Version: "1.0.0"})
	if err := SaveOwnershipManifest(ownerPath, m); err != nil {
		t.Fatal(err)
	}
	loaded, err := LoadOwnershipManifest(ownerPath, "", false)
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := loaded.fileMeta("c:/users/x/rules.md"); !ok {
		t.Fatal("loaded managed_files must match across case")
	}
	if _, ok := loaded.releaseMeta(`c:\USERS\x\releases\1.0.0-ABC`); !ok {
		t.Fatal("loaded managed_releases must match across case")
	}
	if _, ok := loaded.symlinkMeta("C:/Users/X/Current"); !ok {
		t.Fatal("loaded managed_symlinks must match across case")
	}
	for k := range loaded.ManagedFiles {
		if k != strings.ToLower(filepath.ToSlash(filepath.Clean(k))) {
			t.Fatalf("stored key %q is not in canonical form", k)
		}
	}
}

func TestWindowsNoReplacePublishRefusal(t *testing.T) {
	home := t.TempDir()
	bundle := windowsBundle("0.4.0")
	_, _, _, created, err := MaterializeRelease(home, bundle)
	if err != nil || !created {
		t.Fatalf("first materialize: created=%v err=%v", created, err)
	}
	_, _, _, created2, err := MaterializeRelease(home, bundle)
	if err != nil || created2 {
		t.Fatalf("second materialize should verify existing: created=%v err=%v", created2, err)
	}

	// A pre-existing different tree at the release path is refused.
	releaseID, _, _, err := ReleaseIdentity(bundle)
	if err != nil {
		t.Fatal(err)
	}
	garbageHome := t.TempDir()
	garbageDir := filepath.Join(garbageHome, ".agents", "agent-kit", "releases", releaseID)
	if err := os.MkdirAll(garbageDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(garbageDir, "RELEASE.json"), []byte(`{"version":"bogus","tree_sha256":"bogus"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, _, _, _, err := MaterializeRelease(garbageHome, bundle); err == nil || !strings.Contains(err.Error(), "differs") {
		t.Fatalf("materialize onto differing release err = %v, want differs refusal", err)
	}

	// writeNewFileExactMode refuses an existing destination (CREATE_NEW)
	// and leaves its content untouched.
	dst := filepath.Join(t.TempDir(), "once.txt")
	if err := writeNewFileExactMode(dst, []byte("first"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := writeNewFileExactMode(dst, []byte("second"), 0o644); err == nil {
		t.Fatal("second writeNewFileExactMode must refuse existing dst")
	}
	data, err := os.ReadFile(dst)
	if err != nil || string(data) != "first" {
		t.Fatalf("dst content = %q, %v; want untouched first", data, err)
	}

	// readRegularNoFollow refuses a junction at the leaf itself.
	target, err := os.MkdirTemp(t.TempDir(), "target-*")
	if err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(t.TempDir(), "leaf-link")
	if err := createJunction(link, target); err != nil {
		t.Fatal(err)
	}
	if _, err := readRegularNoFollow(link); err == nil {
		t.Fatal("readRegularNoFollow must refuse a junction leaf")
	}
}

func TestWindowsVolumeAwarePaths(t *testing.T) {
	if !within(`C:\Foo\Bar`, `c:\foo\bar\baz.txt`) {
		t.Fatal("within must fold case and separators on one volume")
	}
	if within(`C:\Foo`, `D:\Foo\x.txt`) {
		t.Fatal("within must refuse a different volume")
	}
	if !within(`\\Server\Share\Dir`, `\\server\share\dir\file.txt`) {
		t.Fatal("within must handle UNC roots case-insensitively")
	}
	if within(`\\Server\Share\Dir`, `\\Server\Other\file.txt`) {
		t.Fatal("within must refuse a different UNC share")
	}
	if !within(`C:\Foo`, `C:\Foo`) {
		t.Fatal("within must include equality")
	}

	for _, bad := range []string{`C:\evil`, `C:evil`, `\evil`, `..\evil`, `a\..\evil.txt`, "a//b.txt"} {
		if _, err := validateRelativeBackupPath(bad); err == nil {
			t.Fatalf("validateRelativeBackupPath(%q) must fail", bad)
		}
	}
	if _, err := validateRelativeBackupPath("a/b.txt"); err != nil {
		t.Fatalf("validateRelativeBackupPath(a/b.txt): %v", err)
	}

	// resolveNonStrict follows a junction component into its target even
	// when the leaf does not exist yet, and preserves the volume.
	root := t.TempDir()
	target := filepath.Join(root, "target")
	if err := os.MkdirAll(target, 0o755); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "link")
	if err := createJunction(link, target); err != nil {
		t.Fatal(err)
	}
	got := resolveNonStrict(filepath.Join(link, "missing.txt"))
	// resolveNonStrict settles the longest existing prefix, so the result
	// carries the long (non-8.3) form of target.
	settledTarget, err := filepath.EvalSymlinks(target)
	if err != nil {
		t.Fatal(err)
	}
	want := filepath.Clean(filepath.Join(settledTarget, "missing.txt"))
	if samePath(got, want) == false {
		t.Fatalf("resolveNonStrict = %q, want %q", got, want)
	}
	got2 := resolveNonStrict(strings.ToUpper(filepath.Join(link, "missing.txt")))
	if !samePath(got2, want) {
		t.Fatalf("resolveNonStrict(upper) = %q, want %q", got2, want)
	}
}
