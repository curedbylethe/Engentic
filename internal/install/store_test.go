package install

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"testing/fstest"
)

func makeBundle(version, ruleCore string, skills map[string]string) AssetBundle {
	mfs := fstest.MapFS{
		"VERSION":                     &fstest.MapFile{Data: []byte(version + "\n")},
		"rules/core.md":               &fstest.MapFile{Data: []byte(ruleCore)},
		"rules/style.md":              &fstest.MapFile{Data: []byte("# Style\n")},
		"rules/tools.md":              &fstest.MapFile{Data: []byte("# Tools\n")},
		"contracts/WORKFLOW.md":       &fstest.MapFile{Data: []byte("# Workflow " + version + "\n")},
		"contracts/PLAN-FORMAT.md":    &fstest.MapFile{Data: []byte("# Plan Format " + version + "\n")},
		"schemas/handoff.schema.json": &fstest.MapFile{Data: []byte("{}\n")},
	}
	for name, body := range skills {
		mfs["skills/"+name+"/SKILL.md"] = &fstest.MapFile{Data: []byte(body)}
	}
	return AssetBundle{Version: version, FS: mfs}
}

func TestMaterializeReleaseNoReplacePermissionsAndDigestMismatchRefusal(t *testing.T) {
	home := t.TempDir()
	bundle := makeBundle("0.4.0", "# Core v1\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})

	restoreUmask := setUmaskZero()
	relDir, relID, treeSHA, created, err := MaterializeRelease(home, bundle)
	restoreUmask()
	if err != nil {
		t.Fatalf("MaterializeRelease failed: %v", err)
	}
	if !created {
		t.Fatal("expected initial MaterializeRelease to create release dir")
	}
	wantPrefix := "0.4.0-"
	if !strings.HasPrefix(relID, wantPrefix) || len(relID) != len(wantPrefix)+12 {
		t.Fatalf("unexpected release ID format: %q", relID)
	}
	wantDir := filepath.Join(home, ".agents", "engentic", "releases", relID)
	if relDir != wantDir {
		t.Fatalf("release dir = %q, want %q", relDir, wantDir)
	}

	// Verify explicit permissions under umask 000.
	if info, err := os.Lstat(relDir); err != nil || !modeMatches(info.Mode(), 0o755) {
		t.Fatalf("release dir mode = %o (err=%v), want 0755", info.Mode().Perm(), err)
	}
	wfPath := filepath.Join(relDir, "contracts", "WORKFLOW.md")
	if info, err := os.Lstat(wfPath); err != nil || !modeMatches(info.Mode(), 0o644) {
		t.Fatalf("contract mode = %o (err=%v), want 0644", info.Mode().Perm(), err)
	}

	// Verify RELEASE.json metadata.
	rawMeta, err := os.ReadFile(filepath.Join(relDir, "RELEASE.json"))
	if err != nil {
		t.Fatal(err)
	}
	var meta ReleaseMeta
	if err := json.Unmarshal(rawMeta, &meta); err != nil {
		t.Fatal(err)
	}
	if meta.Version != "0.4.0" || meta.TreeSHA256 != treeSHA {
		t.Fatalf("RELEASE.json mismatch: %+v want version=0.4.0 sha=%s", meta, treeSHA)
	}

	// Re-materializing identical bundle reuses existing release cleanly.
	relDir2, _, _, created2, err := MaterializeRelease(home, bundle)
	if err != nil || created2 || relDir2 != relDir {
		t.Fatalf("expected idempotent reuse: dir=%q created=%v err=%v", relDir2, created2, err)
	}

	// Tampering with a file inside the existing release dir must be refused.
	if err := os.WriteFile(wfPath, []byte("# tampered\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, _, _, _, err := MaterializeRelease(home, bundle); err == nil || !strings.Contains(err.Error(), "differs") {
		t.Fatalf("expected digest mismatch refusal on tampered release, got %v", err)
	}
	// ApplyInstall must also refuse before creating any backup.
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	}); err == nil || !strings.Contains(err.Error(), "differs") {
		t.Fatalf("ApplyInstall should refuse tampered release, got %v", err)
	}
	if _, err := os.Stat(filepath.Join(home, ".agents", "backups")); !os.IsNotExist(err) {
		t.Fatalf("backup dir should not be created when release preflight fails")
	}

	// Symlink at releases/ must be refused.
	homeSym := t.TempDir()
	outside := t.TempDir()
	if err := os.MkdirAll(filepath.Join(homeSym, ".agents", "engentic"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := makeDirLink(outside, filepath.Join(homeSym, ".agents", "engentic", "releases")); err != nil {
		t.Fatal(err)
	}
	if _, _, _, _, err := MaterializeRelease(homeSym, bundle); err == nil || !strings.Contains(err.Error(), "symlink") {
		t.Fatalf("expected symlink refusal for releases dir, got %v", err)
	}
}

func TestInstallAndUpgradeSwapsOnlyCurrentAndNeverStoresExecutablePath(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	v1 := makeBundle("0.4.0", "# Core 0.4.0\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick v1.\n---\n",
	})
	v2 := makeBundle("0.4.1", "# Core 0.4.1\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick v2.\n---\n",
	})

	// Dry-run must not materialize any directory.
	dry, err := PlanInstall(PlanOptions{Home: home, Assets: &v1, Only: []string{"claude-code", "codex"}})
	if err != nil {
		t.Fatal(err)
	}
	if pathExistsNoFollow(filepath.Join(home, ".agents")) {
		t.Fatal("dry-run must not create .agents or materialize release")
	}

	if dry.OptInHooks == nil || len(dry.OptInHooks) != 0 {
		t.Fatalf("expected empty legacy hooks field, got %+v", dry.OptInHooks)
	}

	res1, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	assetsRoot := filepath.Join(home, ".agents", "engentic")
	currentLink := filepath.Join(assetsRoot, "current")
	curTarget1, err := os.Readlink(currentLink)
	if err != nil || !readlinkMatches(currentLink, filepath.Join("releases", res1.ReleaseID)) {
		t.Fatalf("current symlink = %q (err=%v), want %q", curTarget1, err, filepath.Join("releases", res1.ReleaseID))
	}
	for _, asset := range SharedStoreAssets {
		lt, err := os.Readlink(filepath.Join(assetsRoot, asset))
		if err != nil || !readlinkMatches(filepath.Join(assetsRoot, asset), filepath.Join("current", asset)) {
			t.Fatalf("asset %s target = %q (err=%v), want %q", asset, lt, err, filepath.Join("current", asset))
		}
	}
	if pathExistsNoFollow(filepath.Join(assetsRoot, "scripts")) {
		t.Fatal("standalone install must not create scripts link")
	}
	skillTarget, err := os.Readlink(filepath.Join(home, ".claude", "skills", "quick-task"))
	if err != nil || !readlinkMatches(filepath.Join(home, ".claude", "skills", "quick-task"), filepath.Join(currentLink, "skills", "quick-task")) {
		t.Fatalf("skill link = %q (err=%v)", skillTarget, err)
	}

	// Verify ownership manifest v2 and absence of repo_root or executable path.
	ownBytes, err := os.ReadFile(DefaultOwnershipPath(home))
	if err != nil {
		t.Fatal(err)
	}
	if exe, exeErr := os.Executable(); exeErr == nil && exe != "" && strings.Contains(string(ownBytes), exe) {
		t.Fatalf("ownership manifest must never contain executable path %q", exe)
	}
	own, err := LoadOwnershipManifest(DefaultOwnershipPath(home), "", false)
	if err != nil {
		t.Fatal(err)
	}
	if manifestVersionInt(own.Version) != 2 || own.RepoRoot != "" || own.ReleaseID != res1.ReleaseID {
		t.Fatalf("unexpected v2 ownership manifest: %+v", own)
	}
	if _, ok := own.ManagedReleases[canonicalOwnershipKey(res1.ReleaseDir)]; !ok {
		t.Fatalf("expected release dir %q in managed_releases: %+v", res1.ReleaseDir, own.ManagedReleases)
	}

	// Second apply with same bundle is an exact no-op.
	noop, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	})
	if err != nil || noop.Timestamp != nil || noop.AppliedFiles != 0 || noop.UpdatedSymlinks != 0 {
		replanned, _ := PlanInstall(PlanOptions{Home: home, Assets: &v1, Only: []string{"claude-code", "codex"}})
		t.Fatalf("expected idempotent no-op, got %+v err=%v replanned=%+v", noop, err, replanned)
	}

	// Upgrade to v2: ONLY current symlink is updated (skills and shared asset links stay unchanged).
	plan2, err := PlanInstall(PlanOptions{Home: home, Assets: &v2, Only: []string{"claude-code", "codex"}})
	if err != nil {
		t.Fatal(err)
	}
	if len(plan2.UpdateSymlinks) != 1 || plan2.UpdateSymlinks[0].Path != currentLink {
		t.Fatalf("upgrade should update ONLY current symlink, got %+v", plan2.UpdateSymlinks)
	}
	if len(plan2.CreateSymlinks) != 0 {
		t.Fatalf("upgrade should create 0 symlinks, got %+v", plan2.CreateSymlinks)
	}
	res2, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v2, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	if res2.UpdatedSymlinks != 1 || res2.CreatedSymlinks != 0 {
		t.Fatalf("expected 1 updated symlink (current) and 0 created, got %+v", res2)
	}
	curTarget2, _ := os.Readlink(currentLink)
	if !readlinkMatches(currentLink, filepath.Join("releases", res2.ReleaseID)) {
		t.Fatalf("current after upgrade = %q, want %q", curTarget2, filepath.Join("releases", res2.ReleaseID))
	}

	// Rollback of upgrade restores current to v1 release and removes the newly created v2 release.
	if _, err := Rollback(backups, *res2.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	curAfterRB, _ := os.Readlink(currentLink)
	if curAfterRB != curTarget1 {
		t.Fatalf("current after rollback = %q, want %q", curAfterRB, curTarget1)
	}
	if !isRealDir(res1.ReleaseDir) {
		t.Fatal("prior v1 release directory must remain after rolling back v2 upgrade")
	}
	if pathExistsNoFollow(res2.ReleaseDir) {
		t.Fatal("newly created v2 release directory must be removed when rolling back v2 upgrade")
	}
	// Subsequent uninstall must clean up the remaining v1 release and leave no orphaned store directories.
	if _, err := ApplyUninstall(home, backups, nil, ""); err != nil {
		t.Fatal(err)
	}
	if pathExistsNoFollow(filepath.Join(home, ".agents", "engentic")) {
		t.Fatal("uninstall after rolled-back upgrade must leave no orphaned release store")
	}
}

func TestMigratePythonV1InstallRemovesScriptsAndVerifiedLauncherAndRollsBack(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	checkout := makeSyntheticRepo(t)
	assetsRoot := filepath.Join(home, ".agents", "engentic")
	if err := os.MkdirAll(assetsRoot, 0o755); err != nil {
		t.Fatal(err)
	}

	// Construct a realistic v0.3.2 Python v1 checkout-bound installation.
	v1Links := map[string]ManagedSymlinkMeta{}
	addV1Link := func(linkPath, target, harness, kind string) {
		t.Helper()
		if err := os.MkdirAll(filepath.Dir(linkPath), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := makeDirLink(target, linkPath); err != nil {
			t.Fatal(err)
		}
		tgt := target
		v1Links[linkPath] = ManagedSymlinkMeta{Harness: harness, Kind: kind, LinkTarget: &tgt}
	}
	for _, name := range []string{"contracts", "scripts", "rules", "schemas"} {
		addV1Link(filepath.Join(assetsRoot, name), filepath.Join(checkout, name), "shared", "asset")
	}
	skillLink := filepath.Join(home, ".agents", "skills", "quick-task")
	addV1Link(skillLink, filepath.Join(checkout, "skills", "quick-task"), "codex", "skill")
	binLink := filepath.Join(home, ".local", "bin", "engentic")
	binTarget := filepath.Join(checkout, "bin", "engentic")
	addV1Link(binLink, binTarget, "shared", "bin")

	rulePath := filepath.Join(home, ".codex", "AGENTS.md")
	if err := os.MkdirAll(filepath.Dir(rulePath), 0o755); err != nil {
		t.Fatal(err)
	}
	origRule := "# User header\n\n" + RenderManagedBlock("# Old v0.3.2 rules\n") + "\n"
	if err := os.WriteFile(rulePath, []byte(origRule), 0o640); err != nil {
		t.Fatal(err)
	}
	ownPath := DefaultOwnershipPath(home)
	v1Own := &OwnershipManifest{
		Version:  1,
		RepoRoot: checkout,
		ManagedFiles: map[string]ManagedFileMeta{
			rulePath: {
				Harness:           "codex",
				CreatedByEngentic: false,
				BlockSHA256:       sha256Bytes([]byte(RenderManagedBlock("# Old v0.3.2 rules\n"))),
				FileSHA256:        sha256Bytes([]byte(origRule)),
			},
		},
		ManagedSymlinks: v1Links,
	}
	if err := SaveOwnershipManifest(ownPath, v1Own); err != nil {
		t.Fatal(err)
	}
	v1OwnBytes, _ := os.ReadFile(ownPath)

	bundle := makeBundle("0.4.0", "# New v0.4.0 rules\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})

	applied, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatalf("migrating v1 install failed: %v", err)
	}
	// Owned links converted to store targets; scripts and verified bin link removed.
	if lt, _ := os.Readlink(skillLink); !readlinkMatches(skillLink, filepath.Join(assetsRoot, "current", "skills", "quick-task")) {
		t.Fatalf("skill link after migration = %q", lt)
	}
	if lt, _ := os.Readlink(filepath.Join(assetsRoot, "contracts")); !readlinkMatches(filepath.Join(assetsRoot, "contracts"), filepath.Join("current", "contracts")) {
		t.Fatalf("contracts link after migration = %q", lt)
	}
	if pathExistsNoFollow(filepath.Join(assetsRoot, "scripts")) {
		t.Fatal("owned scripts link must be removed during v1 migration")
	}
	if pathExistsNoFollow(binLink) {
		t.Fatal("owned verified launcher link must be removed during v1 migration")
	}
	if applied.RemovedSymlinks != 2 {
		t.Fatalf("expected 2 removed symlinks (scripts + bin), got %d", applied.RemovedSymlinks)
	}

	migratedOwn, err := LoadOwnershipManifest(ownPath, "", false)
	if err != nil {
		t.Fatal(err)
	}
	if manifestVersionInt(migratedOwn.Version) != 2 || migratedOwn.RepoRoot != "" {
		t.Fatalf("expected v2 manifest with empty repo_root, got %+v", migratedOwn)
	}
	if _, ok := migratedOwn.ManagedSymlinks[binLink]; ok {
		t.Fatal("bin link should be removed from ownership manifest")
	}
	if _, ok := migratedOwn.ManagedSymlinks[filepath.Join(assetsRoot, "scripts")]; ok {
		t.Fatal("scripts link should be removed from ownership manifest")
	}

	// Rollback must restore exact v1 state, including scripts, launcher link, rule bytes, and v1 manifest.
	if _, err := Rollback(backups, *applied.Timestamp, false, false); err != nil {
		t.Fatalf("rollback of v1 migration failed: %v", err)
	}
	if lt, err := os.Readlink(binLink); err != nil || !readlinkMatches(binLink, binTarget) {
		t.Fatalf("launcher link after rollback = %q (err=%v), want %q", lt, err, binTarget)
	}
	if lt, err := os.Readlink(filepath.Join(assetsRoot, "scripts")); err != nil || !readlinkMatches(filepath.Join(assetsRoot, "scripts"), filepath.Join(checkout, "scripts")) {
		t.Fatalf("scripts link after rollback = %q (err=%v)", lt, err)
	}
	if lt, err := os.Readlink(skillLink); err != nil || !readlinkMatches(skillLink, filepath.Join(checkout, "skills", "quick-task")) {
		t.Fatalf("skill link after rollback = %q (err=%v)", lt, err)
	}
	if pathExistsNoFollow(filepath.Join(assetsRoot, "current")) {
		t.Fatal("current link should be removed on rollback of v1 migration")
	}
	if pathExistsNoFollow(applied.ReleaseDir) || pathExistsNoFollow(filepath.Join(assetsRoot, "releases")) {
		t.Fatal("newly materialized release store should be removed on rollback of v1 migration")
	}
	if gotRule, _ := os.ReadFile(rulePath); string(gotRule) != origRule {
		t.Fatalf("rule bytes not restored on rollback")
	}
	if gotOwn, _ := os.ReadFile(ownPath); string(gotOwn) != string(v1OwnBytes) {
		t.Fatalf("v1 ownership manifest bytes not restored on rollback")
	}
}

func TestLauncherLinkPreservedWhenDriftedUnownedOrReplaced(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})

	t.Run("owned launcher drifted to another target", func(t *testing.T) {
		home := t.TempDir()
		binLink := filepath.Join(home, ".local", "bin", "engentic")
		if err := os.MkdirAll(filepath.Dir(binLink), 0o755); err != nil {
			t.Fatal(err)
		}
		actualTarget := "/opt/homebrew/bin/engentic"
		recordedTarget := "/old/checkout/bin/engentic"
		if err := makeFileLink(actualTarget, binLink); err != nil {
			t.Fatal(err)
		}
		own := &OwnershipManifest{
			Version:      1,
			ManagedFiles: map[string]ManagedFileMeta{},
			ManagedSymlinks: map[string]ManagedSymlinkMeta{
				binLink: {Harness: "shared", Kind: "bin", LinkTarget: &recordedTarget},
			},
		}
		if err := SaveOwnershipManifest(DefaultOwnershipPath(home), own); err != nil {
			t.Fatal(err)
		}

		res, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		})
		if err != nil {
			t.Fatal(err)
		}
		if lt, err := os.Readlink(binLink); err != nil || !readlinkMatches(binLink, actualTarget) {
			t.Fatalf("drifted launcher must be left untouched, got %q (err=%v)", lt, err)
		}
		if len(res.DriftedManagedLinks) != 1 || !samePath(res.DriftedManagedLinks[0].Path, binLink) {
			t.Fatalf("expected drifted launcher reported, got %+v", res.DriftedManagedLinks)
		}
	})

	t.Run("owned launcher missing recorded link_target", func(t *testing.T) {
		home := t.TempDir()
		binLink := filepath.Join(home, ".local", "bin", "engentic")
		if err := os.MkdirAll(filepath.Dir(binLink), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := makeFileLink("/custom/engentic", binLink); err != nil {
			t.Fatal(err)
		}
		own := &OwnershipManifest{
			Version:      1,
			ManagedFiles: map[string]ManagedFileMeta{},
			ManagedSymlinks: map[string]ManagedSymlinkMeta{
				binLink: {Harness: "shared", Kind: "bin", LinkTarget: nil},
			},
		}
		if err := SaveOwnershipManifest(DefaultOwnershipPath(home), own); err != nil {
			t.Fatal(err)
		}

		res, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		})
		if err != nil {
			t.Fatal(err)
		}
		if lt, err := os.Readlink(binLink); err != nil || !readlinkMatches(binLink, "/custom/engentic") {
			t.Fatalf("launcher without recorded target must be left untouched, got %q (err=%v)", lt, err)
		}
		if len(res.DriftedManagedLinks) != 1 || !samePath(res.DriftedManagedLinks[0].Path, binLink) {
			t.Fatalf("expected launcher reported in drifted_managed_links, got %+v", res.DriftedManagedLinks)
		}
	})

	t.Run("owned launcher replaced by regular file", func(t *testing.T) {
		home := t.TempDir()
		binLink := filepath.Join(home, ".local", "bin", "engentic")
		if err := os.MkdirAll(filepath.Dir(binLink), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(binLink, []byte("#!/bin/sh\necho user\n"), 0o755); err != nil {
			t.Fatal(err)
		}
		recordedTarget := "/old/checkout/bin/engentic"
		own := &OwnershipManifest{
			Version:      1,
			ManagedFiles: map[string]ManagedFileMeta{},
			ManagedSymlinks: map[string]ManagedSymlinkMeta{
				binLink: {Harness: "shared", Kind: "bin", LinkTarget: &recordedTarget},
			},
		}
		if err := SaveOwnershipManifest(DefaultOwnershipPath(home), own); err != nil {
			t.Fatal(err)
		}

		res, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		})
		if err != nil {
			t.Fatal(err)
		}
		if data, err := os.ReadFile(binLink); err != nil || string(data) != "#!/bin/sh\necho user\n" {
			t.Fatalf("regular file at bin path must be left untouched, got %q (err=%v)", string(data), err)
		}
		if len(res.DriftedManagedLinks) != 1 || !samePath(res.DriftedManagedLinks[0].Path, binLink) {
			t.Fatalf("expected regular file reported in drifted_managed_links, got %+v", res.DriftedManagedLinks)
		}
	})

	t.Run("unowned launcher on disk", func(t *testing.T) {
		home := t.TempDir()
		binLink := filepath.Join(home, ".local", "bin", "engentic")
		if err := os.MkdirAll(filepath.Dir(binLink), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := makeFileLink("/user/bin/engentic", binLink); err != nil {
			t.Fatal(err)
		}

		res, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
			BackupRoot:  filepath.Join(home, ".agents", "backups"),
		})
		if err != nil {
			t.Fatal(err)
		}
		if lt, err := os.Readlink(binLink); err != nil || !readlinkMatches(binLink, "/user/bin/engentic") {
			t.Fatalf("unowned launcher must be left untouched, got %q (err=%v)", lt, err)
		}
		if len(res.PreexistingUnmanagedLinks) != 1 || !samePath(res.PreexistingUnmanagedLinks[0], binLink) {
			t.Fatalf("expected unowned launcher reported in preexisting_unmanaged_links, got %+v", res.PreexistingUnmanagedLinks)
		}
	})
}

func TestUninstallRemovesStoreAndCurrentPreservesForeignAndRollsBack(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	v1 := makeBundle("0.4.0", "# Core v1\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	v2 := makeBundle("0.4.1", "# Core v2\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick v2.\n---\n",
	})

	res1, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	res2, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v2, Only: []string{"claude-code", "codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}

	// Place a foreign directory inside releases/ to verify uninstall never deletes unowned files.
	foreignDir := filepath.Join(home, ".agents", "engentic", "releases", "foreign-user-dir")
	if err := os.MkdirAll(foreignDir, 0o755); err != nil {
		t.Fatal(err)
	}
	foreignFile := filepath.Join(foreignDir, "keep.txt")
	if err := os.WriteFile(foreignFile, []byte("keep me\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Selective uninstall of codex keeps current and both releases intact for claude-code.
	sel, err := ApplyUninstall(home, backups, []string{"codex"}, "")
	if err != nil {
		t.Fatal(err)
	}
	if sel.RemovedReleases != 0 {
		t.Fatalf("selective uninstall must not remove releases, got %d", sel.RemovedReleases)
	}
	currentLink := filepath.Join(home, ".agents", "engentic", "current")
	if !isSymlink(currentLink) || !isRealDir(res1.ReleaseDir) || !isRealDir(res2.ReleaseDir) {
		t.Fatal("selective uninstall must preserve current and release directories")
	}

	// Uninstalling remaining harness removes current and BOTH owned releases while keeping foreignDir.
	full, err := ApplyUninstall(home, backups, []string{"claude-code"}, "")
	if err != nil {
		t.Fatal(err)
	}
	if full.RemovedReleases != 2 {
		t.Fatalf("expected 2 removed releases, got %d", full.RemovedReleases)
	}
	if pathExistsNoFollow(currentLink) || pathExistsNoFollow(res1.ReleaseDir) || pathExistsNoFollow(res2.ReleaseDir) {
		t.Fatal("full uninstall must remove current and all owned release directories")
	}
	if data, err := os.ReadFile(foreignFile); err != nil || string(data) != "keep me\n" {
		t.Fatalf("foreign file inside releases/ must be preserved, got %q (err=%v)", string(data), err)
	}

	// Rollback of uninstall restores both release directories, current, links, and passes doctor.
	rb, err := Rollback(backups, *full.Timestamp, false, false)
	if err != nil {
		t.Fatalf("rollback of uninstall failed: %v", err)
	}
	if rb.RestoredDirectories != 2 {
		t.Fatalf("expected 2 restored release directories, got %d", rb.RestoredDirectories)
	}
	if !isSymlink(currentLink) || !isRealDir(res1.ReleaseDir) || !isRealDir(res2.ReleaseDir) {
		t.Fatal("rollback of uninstall must restore current and owned release directories")
	}
	doc, err := RunDoctorWithOptions(DoctorOptions{
		Home:           home,
		Only:           []string{"claude-code"},
		Assets:         &v2,
		LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
		SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
	})
	if err != nil || doc.Status != "ok" {
		t.Fatalf("doctor after rollback of uninstall failed: status=%q err=%v checks=%+v", doc.Status, err, doc.Checks)
	}
}

func TestLinkBinRefusedBeforeMutation(t *testing.T) {
	home := t.TempDir()
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	if _, err := PlanInstall(PlanOptions{Home: home, Assets: &bundle, LinkBin: true}); err == nil || !strings.Contains(err.Error(), "--link-bin") {
		t.Fatalf("expected --link-bin refusal in PlanInstall, got %v", err)
	}
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &bundle, LinkBin: true},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	}); err == nil || !strings.Contains(err.Error(), "--link-bin") {
		t.Fatalf("expected --link-bin refusal in ApplyInstall, got %v", err)
	}
	if pathExistsNoFollow(filepath.Join(home, ".agents")) || pathExistsNoFollow(filepath.Join(home, ".local")) {
		t.Fatal("--link-bin refusal must not create any files or backups")
	}
}

func TestPruneManagedBrokenPreservesBrokenDriftedLauncherLink(t *testing.T) {
	home := t.TempDir()
	binLink := filepath.Join(home, ".local", "bin", "engentic")
	if err := os.MkdirAll(filepath.Dir(binLink), 0o755); err != nil {
		t.Fatal(err)
	}
	// User repointed owned launcher link to a currently-missing custom target.
	customMissing := filepath.Join(home, "custom-missing-binary")
	recordedTarget := "/old/checkout/bin/engentic"
	if err := makeFileLink(customMissing, binLink); err != nil {
		t.Fatal(err)
	}
	own := &OwnershipManifest{
		Version:      1,
		ManagedFiles: map[string]ManagedFileMeta{},
		ManagedSymlinks: map[string]ManagedSymlinkMeta{
			binLink: {Harness: "shared", Kind: "bin", LinkTarget: &recordedTarget},
		},
	}
	if err := SaveOwnershipManifest(DefaultOwnershipPath(home), own); err != nil {
		t.Fatal(err)
	}

	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}, PruneManagedBroken: true},
		BackupRoot:  filepath.Join(home, ".agents", "backups"),
	})
	if err != nil {
		t.Fatal(err)
	}
	if lt, err := os.Readlink(binLink); err != nil || !readlinkMatches(binLink, customMissing) {
		t.Fatalf("--prune-managed-broken must not delete broken drifted launcher link: got %q (err=%v)", lt, err)
	}
	if len(res.DriftedManagedLinks) != 1 || !samePath(res.DriftedManagedLinks[0].Path, binLink) {
		t.Fatalf("expected drifted broken launcher reported, got %+v", res.DriftedManagedLinks)
	}
}

func TestAbsentAndV1ObsoleteSkillsArePrunedOnApply(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")

	// 1. Install v1 with old-skill, delete old-skill symlink on disk, then upgrade to v2 without old-skill.
	v1 := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
		"old-skill":  "---\nname: old-skill\ndescription: Old.\n---\n",
	})
	v2 := makeBundle("0.4.1", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1, Only: []string{"codex"}},
		BackupRoot:  backups,
	}); err != nil {
		t.Fatal(err)
	}
	oldSkillLink := filepath.Join(home, ".agents", "skills", "old-skill")
	if err := os.Remove(oldSkillLink); err != nil {
		t.Fatal(err)
	}

	// Also add a v1 checkout-era retired skill (not named logo-generator) still present on disk.
	retiredLink := filepath.Join(home, ".agents", "skills", "retired-v1-skill")
	retiredTarget := "/old/checkout/skills/retired-v1-skill"
	if err := makeFileLink(retiredTarget, retiredLink); err != nil {
		t.Fatal(err)
	}
	ownPath := DefaultOwnershipPath(home)
	own, err := LoadOwnershipManifest(ownPath, "", false)
	if err != nil {
		t.Fatal(err)
	}
	own.ManagedSymlinks[retiredLink] = ManagedSymlinkMeta{Harness: "codex", Kind: "skill", LinkTarget: &retiredTarget}
	if err := SaveOwnershipManifest(ownPath, own); err != nil {
		t.Fatal(err)
	}

	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v2, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	if res.Timestamp == nil {
		t.Fatal("apply must not be a no-op when obsolete skill entries need pruning")
	}
	if pathExistsNoFollow(retiredLink) {
		t.Fatal("v1-era obsolete skill link must be removed on apply")
	}
	updatedOwn, err := LoadOwnershipManifest(ownPath, "", false)
	if err != nil {
		t.Fatal(err)
	}
	if _, exists := updatedOwn.ManagedSymlinks[oldSkillLink]; exists {
		t.Fatal("absent obsolete skill must be pruned from ownership manifest")
	}
	if _, exists := updatedOwn.ManagedSymlinks[retiredLink]; exists {
		t.Fatal("removed obsolete skill must be pruned from ownership manifest")
	}
	doc, err := RunDoctorWithOptions(DoctorOptions{
		Home:           home,
		Only:           []string{"codex"},
		Assets:         &v2,
		LookPath:       func(string) (string, error) { return "", os.ErrNotExist },
		SelfExecutable: func() (string, error) { return "/usr/local/bin/engentic", nil },
	})
	if err != nil || doc.Status != "ok" {
		t.Fatalf("doctor must pass after pruning absent/obsolete skills: status=%q err=%v checks=%+v", doc.Status, err, doc.Checks)
	}
}

func TestVerifyReleaseDirRefusesSymlinkedReleaseJSON(t *testing.T) {
	home := t.TempDir()
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	relDir, _, treeSHA, _, err := MaterializeRelease(home, bundle)
	if err != nil {
		t.Fatal(err)
	}
	metaPath := filepath.Join(relDir, "RELEASE.json")
	outside := filepath.Join(t.TempDir(), "RELEASE.json")
	raw, err := os.ReadFile(metaPath)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(outside, raw, 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(metaPath); err != nil {
		t.Fatal(err)
	}
	if err := makeFileLink(outside, metaPath); err != nil {
		t.Fatal(err)
	}
	if _, err := VerifyReleaseDir(relDir, "0.4.0", treeSHA); err == nil {
		t.Fatal("VerifyReleaseDir must refuse symlinked RELEASE.json")
	}
}

func TestUninstallSkipsReleaseBehindSymlinkedReleasesDir(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	res, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{"codex"}},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatal(err)
	}
	// Replace releases/ with a symlink to an external directory containing the same release name.
	releasesDir := filepath.Join(home, ".agents", "engentic", "releases")
	outside := t.TempDir()
	outsideRel := filepath.Join(outside, filepath.Base(res.ReleaseDir))
	if err := os.MkdirAll(outsideRel, 0o755); err != nil {
		t.Fatal(err)
	}
	sentinel := filepath.Join(outsideRel, "do-not-delete.txt")
	if err := os.WriteFile(sentinel, []byte("precious\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.RemoveAll(releasesDir); err != nil {
		t.Fatal(err)
	}
	if err := makeDirLink(outside, releasesDir); err != nil {
		t.Fatal(err)
	}

	un, err := ApplyUninstall(home, backups, []string{"codex"}, "")
	if err != nil {
		t.Fatal(err)
	}
	if un.RemovedReleases != 0 || len(un.SkippedReleases) != 1 {
		t.Fatalf("expected symlinked releases dir to be skipped, got %+v", un)
	}
	if data, err := os.ReadFile(sentinel); err != nil || string(data) != "precious\n" {
		t.Fatalf("uninstall must never delete outside symlinked releases dir: got %q (err=%v)", string(data), err)
	}
}

func TestNormalizeHarnessesAliasesAndError(t *testing.T) {
	cases := []struct {
		only []string
		want []string
	}{
		{[]string{"github-copilot"}, []string{"copilot"}},
		{[]string{"GitHub-Copilot"}, []string{"copilot"}},
		{[]string{" pi "}, []string{"pi"}},
		{[]string{"antigravity"}, []string{"antigravity"}},
		{[]string{"copilot", "cursor"}, []string{"copilot", "cursor"}},
		{[]string{"codex", "codex", "pi"}, []string{"codex", "pi"}},
		{[]string{"claude"}, []string{"claude-code"}},
	}
	for _, tc := range cases {
		got, err := NormalizeHarnesses(tc.only)
		if err != nil {
			t.Fatalf("NormalizeHarnesses(%v): %v", tc.only, err)
		}
		if strings.Join(got, ",") != strings.Join(tc.want, ",") {
			t.Errorf("NormalizeHarnesses(%v) = %v, want %v", tc.only, got, tc.want)
		}
	}
	got, err := NormalizeHarnesses(nil)
	if err != nil || strings.Join(got, ",") != "claude-code,codex,opencode,pi,antigravity,copilot,cursor" {
		t.Fatalf("default harnesses = %v, err=%v", got, err)
	}
	_, err = NormalizeHarnesses([]string{"bogus"})
	for _, want := range []string{`"bogus"`, "claude-code", "codex", "opencode", "pi", "antigravity", "copilot", "cursor"} {
		if err == nil || !strings.Contains(err.Error(), want) {
			t.Fatalf("error %v must contain %q", err, want)
		}
	}
}

var coreOnlyHarnesses = []struct {
	name      string
	rulesRel  string // slash form; empty for skills-only harnesses
	skillsRel string
}{
	{"pi", ".pi/agent/AGENTS.md", ".agents/skills"},
	{"antigravity", ".gemini/AGENTS.md", ".gemini/config/skills"},
	{"copilot", "", ".copilot/skills"},
	{"cursor", "", ".cursor/skills"},
}

func skillLinkPaths(specs []SymlinkSpec) []string {
	var paths []string
	for _, s := range specs {
		if s.Kind == "skill" {
			paths = append(paths, s.Path)
		}
	}
	return paths
}

func TestCoreOnlyHarnessDryRunTargets(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
		"engineer":   "---\nname: engineer\ndescription: Engineer.\n---\n",
	})
	for _, tc := range coreOnlyHarnesses {
		t.Run(tc.name, func(t *testing.T) {
			home := t.TempDir()
			plan, err := PlanInstall(PlanOptions{Home: home, Assets: &bundle, Only: []string{tc.name}})
			if err != nil {
				t.Fatal(err)
			}
			if len(plan.Collisions) != 0 {
				t.Fatalf("collisions: %+v", plan.Collisions)
			}
			if pathExistsNoFollow(filepath.Join(home, ".agents", "engentic")) {
				t.Fatal("dry-run must not materialize a release")
			}
			wantRules := ""
			if tc.rulesRel != "" {
				wantRules = filepath.Join(home, filepath.FromSlash(tc.rulesRel))
			}
			gotRules := 0
			for _, w := range plan.Writes {
				if w.Error != "" {
					t.Fatalf("write error for %s: %+v", w.Target, w.Error)
				}
				base := filepath.Base(w.Target)
				if base == "settings.json" || base == "hooks.json" || strings.HasSuffix(base, "one-way-door-guard.ts") {
					t.Fatalf("core-only harness must plan no safety hook, got write %s", w.Target)
				}
				if w.Target == wantRules {
					gotRules++
				}
			}
			if wantRules != "" && gotRules != 1 {
				t.Fatalf("want exactly one rules write at %s, got %d (%+v)", wantRules, gotRules, plan.Writes)
			}
			if wantRules == "" && len(plan.Writes) != 0 {
				t.Fatalf("skills-only harness must plan no file writes, got %+v", plan.Writes)
			}
			links := skillLinkPaths(plan.CreateSymlinks)
			if len(links) != 2 {
				t.Fatalf("want 2 skill links, got %v", links)
			}
			skillRoot := filepath.Join(home, filepath.FromSlash(tc.skillsRel))
			for _, link := range links {
				if filepath.Dir(link) != skillRoot {
					t.Fatalf("skill link %s not under %s", link, skillRoot)
				}
			}

		})
	}
}

func TestCoreOnlyHarnessApplyAndRollback(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
	})
	for _, tc := range coreOnlyHarnesses {
		t.Run(tc.name, func(t *testing.T) {
			home := t.TempDir()
			backups := filepath.Join(home, ".agents", "backups")
			res, err := ApplyInstall(ApplyOptions{
				PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{tc.name}},
				BackupRoot:  backups,
			})
			if err != nil {
				t.Fatal(err)
			}
			if res.Timestamp == nil {
				t.Fatal("apply must return a backup timestamp")
			}
			skillLink := filepath.Join(home, filepath.FromSlash(tc.skillsRel), "quick-task")
			if !isSymlink(skillLink) {
				t.Fatalf("skill link missing after apply: %s", skillLink)
			}
			rulesPath := ""
			if tc.rulesRel != "" {
				rulesPath = filepath.Join(home, filepath.FromSlash(tc.rulesRel))
				if !isRegularFileFollow(rulesPath) {
					t.Fatalf("rules file missing after apply: %s", rulesPath)
				}
			}
			if _, err := Rollback(backups, *res.Timestamp, false, false); err != nil {
				t.Fatal(err)
			}
			if rulesPath != "" && pathExistsNoFollow(rulesPath) {
				t.Fatalf("rollback left rules file %s", rulesPath)
			}
			if pathExistsNoFollow(skillLink) {
				t.Fatalf("rollback left skill link %s", skillLink)
			}
			if pathExistsNoFollow(filepath.Join(home, ".agents", "engentic", "current")) {
				t.Fatal("rollback left current link")
			}
		})
	}
}

func TestPiCodexSharedSkillRootDedupeAndSelectiveUninstall(t *testing.T) {
	bundle := makeBundle("0.4.0", "# Core\n", map[string]string{
		"quick-task": "---\nname: quick-task\ndescription: Quick.\n---\n",
		"engineer":   "---\nname: engineer\ndescription: Engineer.\n---\n",
	})
	run := func(t *testing.T, first, second string) {
		t.Helper()
		home := t.TempDir()
		backups := filepath.Join(home, ".agents", "backups")
		plan, err := PlanInstall(PlanOptions{Home: home, Assets: &bundle, Only: []string{first, second}})
		if err != nil {
			t.Fatal(err)
		}
		links := skillLinkPaths(plan.CreateSymlinks)
		seen := map[string]bool{}
		for _, link := range links {
			if seen[link] {
				t.Fatalf("duplicate planned link %s", link)
			}
			seen[link] = true
			if filepath.Dir(link) != filepath.Join(home, ".agents", "skills") {
				t.Fatalf("shared link %s not under ~/.agents/skills", link)
			}
		}
		if len(links) != 2 || len(plan.Collisions) != 0 {
			t.Fatalf("want 2 deduped links and no collisions, got %v / %+v", links, plan.Collisions)
		}
		if _, err := ApplyInstall(ApplyOptions{
			PlanOptions: PlanOptions{Home: home, Assets: &bundle, Only: []string{first, second}},
			BackupRoot:  backups,
		}); err != nil {
			t.Fatal(err)
		}
		shared := filepath.Join(home, ".agents", "skills", "quick-task")
		if !isSymlink(shared) || !isSymlink(filepath.Join(home, ".agents", "skills", "engineer")) {
			t.Fatal("shared skill links missing after apply")
		}
		rules := map[string]string{
			"codex": filepath.Join(home, ".codex", "AGENTS.md"),
			"pi":    filepath.Join(home, ".pi", "agent", "AGENTS.md"),
		}
		un, err := ApplyUninstall(home, backups, []string{first}, "")
		if err != nil {
			t.Fatal(err)
		}
		if !isSymlink(shared) {
			t.Fatalf("selective uninstall of %s removed shared skill still used by %s", first, second)
		}
		if pathExistsNoFollow(rules[first]) {
			t.Fatalf("selective uninstall of %s left its rules file", first)
		}
		if !isRegularFileFollow(rules[second]) {
			t.Fatalf("selective uninstall of %s removed %s rules file", first, second)
		}
		skipped := 0
		for _, s := range un.SkippedSymlinks {
			if strings.Contains(s.Reason, "shared skill target still used by "+second) {
				skipped++
			}
		}
		if skipped != 2 {
			t.Fatalf("want 2 shared-target skips naming %s, got %+v", second, un.SkippedSymlinks)
		}
		if _, err := ApplyUninstall(home, backups, []string{second}, ""); err != nil {
			t.Fatal(err)
		}
		if pathExistsNoFollow(shared) {
			t.Fatal("uninstalling both shared-root harnesses must remove shared skills")
		}
		if pathExistsNoFollow(rules[second]) {
			t.Fatalf("uninstall of %s left its rules file", second)
		}
	}
	t.Run("codex then pi", func(t *testing.T) { run(t, "codex", "pi") })
	t.Run("pi then codex", func(t *testing.T) { run(t, "pi", "codex") })
}

func TestSkillRenameUpgradeAndCrossHarnessParity(t *testing.T) {
	home := t.TempDir()
	backups := filepath.Join(home, ".agents", "backups")
	v1 := makeBundle("0.6.0", "# Core v1\n", map[string]string{
		"engineer":    "---\nname: engineer\ndescription: Old engineer.\n---\n",
		"quick-task":  "---\nname: quick-task\ndescription: Old patch.\n---\n",
		"review-plan": "---\nname: review-plan\ndescription: Old review.\n---\n",
	})
	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v1},
		BackupRoot:  backups,
	}); err != nil {
		t.Fatalf("v1 install failed: %v", err)
	}

	v2 := makeBundle("0.6.1", "# Core v2\n", map[string]string{
		"engentic-engineer": "---\nname: engentic-engineer\ndescription: Orchestrate.\n---\n",
		"engentic-patch":    "---\nname: engentic-patch\ndescription: Patch.\n---\n",
		"engentic-review":   "---\nname: engentic-review\ndescription: Review.\n---\n",
		"engentic-debug":    "---\nname: engentic-debug\ndescription: Debug.\n---\n",
		"engentic-release":  "---\nname: engentic-release\ndescription: Release.\n---\n",
	})

	upgradePlan, err := PlanInstall(PlanOptions{Home: home, Assets: &v2})
	if err != nil {
		t.Fatalf("v2 plan failed: %v", err)
	}
	canonicals := []string{"engentic-engineer", "engentic-patch", "engentic-review", "engentic-debug", "engentic-release"}
	aliases := []string{"engineer", "quick-task", "review-plan"}
	sharedSkillsDir := filepath.Join(home, ".agents", "skills")
	seenShared := map[string]bool{}
	for _, link := range skillLinkPaths(upgradePlan.CreateSymlinks) {
		if filepath.Dir(link) == sharedSkillsDir {
			if seenShared[link] {
				t.Fatalf("duplicate Codex/Pi shared skill link planned: %s", link)
			}
			seenShared[link] = true
		}
	}
	if len(seenShared) != len(canonicals) {
		t.Fatalf("want %d deduped canonical shared links in %s, got %d (%v)", len(canonicals), sharedSkillsDir, len(seenShared), seenShared)
	}
	upgrade, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v2},
		BackupRoot:  backups,
	})
	if err != nil {
		t.Fatalf("v2 upgrade failed: %v", err)
	}
	if upgrade.Timestamp == nil {
		t.Fatal("upgrade must record backup timestamp")
	}

	roots := []string{".claude/skills", ".agents/skills", ".config/opencode/skills", ".gemini/config/skills", ".copilot/skills", ".cursor/skills"}
	for _, root := range roots {
		for _, skill := range canonicals {
			link := filepath.Join(home, filepath.FromSlash(root), skill)
			if !isSymlink(link) || !isRegularFileFollow(filepath.Join(link, "SKILL.md")) {
				t.Errorf("canonical skill missing or broken at %s", link)
			}
		}
		for _, name := range []string{"engineer", "quick-task", "review-plan"} {
			if pathExistsNoFollow(filepath.Join(home, filepath.FromSlash(root), name)) {
				t.Errorf("deprecated skill remains installed at %s/%s", root, name)
			}
		}
	}

	doc, err := RunDoctorWithOptions(DoctorOptions{Home: home, Assets: &v2})
	if err != nil || doc.Status != "ok" {
		t.Fatalf("doctor after upgrade = %+v (err=%v), want ok", doc, err)
	}

	if _, err := Rollback(backups, *upgrade.Timestamp, false, false); err != nil {
		t.Fatalf("rollback failed: %v", err)
	}
	for _, root := range roots {
		for _, skill := range canonicals {
			if pathExistsNoFollow(filepath.Join(home, filepath.FromSlash(root), skill)) {
				t.Errorf("rollback left canonical skill %s/%s", root, skill)
			}
		}
		for _, alias := range aliases {
			legacyDir := filepath.Join(home, filepath.FromSlash(root), alias)
			if _, err := os.Stat(filepath.Join(legacyDir, "SKILL.md")); err != nil {
				t.Errorf("rollback did not restore legacy skill %s: %v", legacyDir, err)
			}
			if pathExistsNoFollow(filepath.Join(legacyDir, "agents", "openai.yaml")) {
				t.Errorf("rollback left v2 agents/openai.yaml under %s", legacyDir)
			}
		}
		legacy := filepath.Join(home, filepath.FromSlash(root), "engineer", "SKILL.md")
		data, err := os.ReadFile(legacy)
		if err != nil || !strings.Contains(string(data), "Old engineer.") {
			t.Errorf("rollback did not restore legacy skill at %s: %q (%v)", legacy, data, err)
		}
	}

	if _, err := ApplyInstall(ApplyOptions{
		PlanOptions: PlanOptions{Home: home, Assets: &v2},
		BackupRoot:  backups,
	}); err != nil {
		t.Fatalf("re-apply failed: %v", err)
	}
	if _, err := ApplyUninstall(home, backups, nil, ""); err != nil {
		t.Fatalf("uninstall failed: %v", err)
	}
	for _, root := range roots {
		for _, name := range append(slices.Clone(canonicals), aliases...) {
			if pathExistsNoFollow(filepath.Join(home, filepath.FromSlash(root), name)) {
				t.Errorf("uninstall left %s/%s", root, name)
			}
		}
	}
}

func TestRetirementUpgradePreservesExistingHookLink(t *testing.T) {
	cleanToklessEnv(t)
	home := t.TempDir()
	oldBundle := makeBundle("0.7.1", "# Old rules\n", nil)
	newBundle := makeBundle("0.8.0", "# New rules\n", nil)
	old, err := ApplyInstall(ApplyOptions{PlanOptions: PlanOptions{
		Home: home, Assets: &oldBundle, Only: []string{"claude-code", "codex"},
	}})
	if err != nil {
		t.Fatal(err)
	}
	root := filepath.Join(home, ".agents", "engentic")
	hooks := filepath.Join(root, "hooks")
	current := filepath.Join(root, "current")
	const wrapper = "#!/bin/sh\nexit 0\n"
	writeRemovalFixture(t, old.ReleaseDir, "hooks/one-way-door-guard.sh", wrapper)
	originalTarget := desiredLinkTarget(hooks, filepath.Join("current", "hooks"))
	if err := createSymlink(originalTarget, hooks); err != nil {
		t.Fatal(err)
	}
	owned, err := LoadOwnershipManifest(DefaultOwnershipPath(home), "", false)
	if err != nil {
		t.Fatal(err)
	}
	owned.setSymlinkMeta(hooks, ManagedSymlinkMeta{Harness: "shared", Kind: "asset", LinkTarget: &originalTarget})
	if err := SaveOwnershipManifest(DefaultOwnershipPath(home), owned); err != nil {
		t.Fatal(err)
	}
	// The installer must keep the link usable even for hooks placed in a
	// project or invoked indirectly through shell code it does not inspect.
	const config = `{"hooks":{"PostToolUse":[{"hooks":[{"type":"command","command":"COUNT+=1 exec -la hook \"$HOME/.agents/engentic/hooks/one-way-door-guard.sh\""}]}]}}`
	configPath := writeRemovalFixture(t, home, ".claude/settings.json", config)
	opts := PlanOptions{Home: home, Assets: &newBundle, Only: []string{"codex"}}
	plan, err := PlanInstall(opts)
	if err != nil {
		t.Fatal(err)
	}
	updates := plan.UpdateSymlinks
	if len(updates) != 2 || !samePath(updates[0].Path, current) || !samePath(updates[1].Path, hooks) {
		t.Fatalf("want backup order current then hooks, got %+v", updates)
	}
	var order []string
	failCurrent := false
	replacePathHook = func(src, dst string) error {
		if !samePath(dst, hooks) && !samePath(dst, current) {
			return os.Rename(src, dst)
		}
		if failCurrent && samePath(dst, current) {
			failCurrent = false
			return errors.New("injected current link failure")
		}
		if err := replaceLinkPath(src, dst); err != nil {
			return err
		}
		order = append(order, dst)
		content, err := os.ReadFile(filepath.Join(hooks, legacyWrapperName))
		if err != nil {
			return err
		}
		if string(content) != wrapper {
			t.Fatalf("wrapper changed while replacing %s: %q", dst, content)
		}
		return nil
	}
	t.Cleanup(func() { replacePathHook = nil })

	upgraded, err := ApplyInstall(ApplyOptions{PlanOptions: opts})
	if err != nil {
		t.Fatal(err)
	}
	if len(order) != 2 || !samePath(order[0], hooks) || !samePath(order[1], current) ||
		!readlinkMatches(hooks, desiredLinkTarget(hooks, filepath.Join("releases", old.ReleaseID, "hooks"))) {
		t.Fatalf("wrapper was not pinned before release switch: %v", order)
	}
	if pathExistsNoFollow(filepath.Join(upgraded.ReleaseDir, "hooks")) {
		t.Fatal("new release materialized hook assets")
	}
	if data, err := os.ReadFile(configPath); err != nil || string(data) != config {
		t.Fatalf("installation changed the hook configuration: %q, %v", data, err)
	}
	again, err := ApplyInstall(ApplyOptions{PlanOptions: opts})
	if err != nil || again.Timestamp != nil {
		t.Fatalf("reinstall should be a no-op: %+v, %v", again, err)
	}
	if _, err := Rollback(filepath.Join(home, ".agents", "backups"), *upgraded.Timestamp, false, false); err != nil {
		t.Fatal(err)
	}
	if len(order) != 4 || !samePath(order[2], current) || !samePath(order[3], hooks) {
		t.Fatalf("rollback must restore current before the old wrapper link: %v", order)
	}
	if restored, err := os.Readlink(hooks); err != nil || !samePath(restored, originalTarget) {
		t.Fatalf("rollback restored wrapper link to %q, want %q (err=%v)", restored, originalTarget, err)
	}
	failCurrent = true
	if _, err := ApplyInstall(ApplyOptions{PlanOptions: opts}); err == nil || !strings.Contains(err.Error(), "injected current link failure") {
		t.Fatalf("want failure after pinning the hook link: %v", err)
	}
	if restored, err := os.Readlink(hooks); err != nil || !sameStoredLinkTarget(hooks, restored, originalTarget) {
		t.Fatalf("failed release switch left hook link at %q, want %q (err=%v)", restored, originalTarget, err)
	}

	delete(owned.ManagedSymlinks, canonicalOwnershipKey(hooks))
	if err := SaveOwnershipManifest(DefaultOwnershipPath(home), owned); err != nil {
		t.Fatal(err)
	}
	if _, err := PlanInstall(opts); err == nil || !strings.Contains(err.Error(), "unverified legacy hook link") {
		t.Fatalf("install should refuse to strand an unowned legacy link: %v", err)
	}
}
