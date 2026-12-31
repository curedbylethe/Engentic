package install

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
)

type DoctorCheck struct {
	Severity string `json:"severity"`
	Check    string `json:"check"`
	Detail   string `json:"detail"`
	Harness  string `json:"harness,omitempty"`
	Location string `json:"location,omitempty"`
	Action   string `json:"action,omitempty"`
	Command  string `json:"command,omitempty"`
	Guide    string `json:"guide,omitempty"`
	text     doctorPresentation
}

type DoctorReport struct {
	Toolchain             *ToklessVerification `json:"toolchain,omitempty"`
	Status                string               `json:"status"`
	OwnershipPath         string               `json:"ownership_path"`
	RepoRoot              *string              `json:"repo_root,omitempty"`
	ReleaseID             string               `json:"release_id,omitempty"`
	BinaryVersion         string               `json:"binary_version,omitempty"`
	Checks                []DoctorCheck        `json:"checks"`
	ForeignBrokenSymlinks []BrokenSymlink      `json:"foreign_broken_symlinks"`
}

type DoctorOptions struct {
	Home           string
	Only           []string
	OwnershipPath  string
	Assets         *AssetBundle
	LookPath       func(string) (string, error)
	SelfExecutable func() (string, error)
	GOOS           string
}

// RunDoctor validates installed rule blocks, materialized release, managed symlinks,
// skill set freshness, PATH shadowing, and hook command paths.
// Read-only: allows newer ownership manifests.
func RunDoctor(home, repoRoot string, only []string, ownershipPath string) (*DoctorReport, error) {
	opts := DoctorOptions{
		Home:          home,
		Only:          only,
		OwnershipPath: ownershipPath,
	}
	if repoRoot != "" {
		dirFS := os.DirFS(resolveNonStrict(repoRoot))
		bundle := AssetBundle{
			Version: readVersionFromFS(dirFS),
			FS:      dirFS,
		}
		opts.Assets = &bundle
	}
	return RunDoctorWithOptions(opts)
}

func RunDoctorWithOptions(opts DoctorOptions) (*DoctorReport, error) {
	home := filepath.Clean(opts.Home)
	ownershipPath := opts.OwnershipPath
	if ownershipPath != "" {
		ownershipPath = filepath.Clean(ownershipPath)
	}
	harnesses, err := NormalizeHarnesses(opts.Only)
	if err != nil {
		return nil, err
	}
	ownPath := ownershipPath
	if ownPath == "" {
		ownPath = DefaultOwnershipPath(home)
	}

	bundle := DefaultAssetBundle()
	if opts.Assets != nil {
		bundle = *opts.Assets
		if bundle.FS == nil {
			bundle.FS = DefaultAssetBundle().FS
		}
		if strings.TrimSpace(bundle.Version) == "" {
			bundle.Version = readVersionFromFS(bundle.FS)
		}
		bundle.Version = strings.TrimSpace(bundle.Version)
	}
	expectedID, expectedVer, expectedDigest, err := ReleaseIdentity(bundle)
	if err != nil {
		return nil, err
	}

	hookChecks := inspectLegacySafetyHooks(home, harnesses)
	if !isRegularFileFollow(ownPath) {
		return &DoctorReport{
			Status:        "fail",
			OwnershipPath: ownPath,
			BinaryVersion: expectedVer,
			Checks: append([]DoctorCheck{{
				Severity: "FAIL",
				Check:    "ownership-manifest",
				text:     doctorPresentation{title: "Ownership manifest is missing", fields: []doctorField{{"Path", ownPath}}, command: doctorReinstall},
				Detail:   fmt.Sprintf("Ownership manifest not found at %s; run 'engentic install --apply' first.", ownPath),
			}}, hookChecks...),
			ForeignBrokenSymlinks: []BrokenSymlink{},
		}, nil
	}

	ownership, err := LoadOwnershipManifest(ownPath, "", true)
	if err != nil {
		return &DoctorReport{
			Status:        "fail",
			OwnershipPath: ownPath,
			BinaryVersion: expectedVer,
			Checks: append([]DoctorCheck{{
				Severity: "FAIL",
				Check:    "ownership-manifest",
				text:     doctorPresentation{title: "Cannot read ownership manifest", fields: []doctorField{{"Path", ownPath}, {"Reason", err.Error()}}},
				Detail:   err.Error(),
			}}, hookChecks...),
			ForeignBrokenSymlinks: []BrokenSymlink{},
		}, nil
	}

	checks := []DoctorCheck{}
	if manifestVersionInt(ownership.Version) > OwnershipSchemaVersion {
		checks = append(checks, DoctorCheck{
			Severity: "WARN",
			Check:    "newer-ownership-manifest",
			text:     doctorPresentation{title: "Ownership manifest uses a newer schema", fields: []doctorField{{"Path", ownPath}, {"Installed", fmt.Sprint(ownership.Version)}, {"Supported", fmt.Sprint(OwnershipSchemaVersion)}}, action: "Use a compatible Engentic binary. Only read-only inspection is available."},
			Detail: fmt.Sprintf(
				"Ownership manifest %s uses version %v, newer than supported version %d; read-only inspection only.",
				ownPath, ownership.Version, OwnershipSchemaVersion,
			),
		})
	}

	assetsRoot := filepath.Join(home, ".agents", "engentic")
	currentLink := filepath.Join(assetsRoot, "current")
	hasMaterialized := ownership.ReleaseID != "" || isSymlink(currentLink)

	// 1. Check materialized release against the running binary.
	if !hasMaterialized {
		checks = append(checks, DoctorCheck{
			Severity: "WARN",
			Check:    "materialized-release",
			text:     doctorPresentation{title: "Embedded release is not materialized", action: "Materialize the embedded assets over the checkout-bound installation.", command: doctorReinstall},
			Detail: fmt.Sprintf(
				"Installed state uses checkout-bound manifest without a materialized release (binary %s); run 'engentic install --apply' to materialize embedded assets.",
				expectedVer,
			),
		})
	} else if !isSymlink(currentLink) {
		checks = append(checks, DoctorCheck{
			Severity: "FAIL",
			Check:    "materialized-release",
			text:     doctorPresentation{title: "Materialized release link is missing", fields: []doctorField{{"Path", currentLink}}, command: doctorReinstall},
			Detail:   fmt.Sprintf("Materialized release link missing: %s. Re-run 'engentic install --apply'.", currentLink),
		})
	} else {
		resolvedDir, resolveErr := resolveOwnedLink(currentLink)
		if resolveErr != nil || !isRealDir(resolvedDir) {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "materialized-release",
				text:     doctorPresentation{title: "Materialized release link does not resolve", fields: []doctorField{{"Path", currentLink}}, command: doctorReinstall},
				Detail:   fmt.Sprintf("Materialized release link %s does not resolve to a release directory. Re-run 'engentic install --apply'.", currentLink),
			})
		} else {
			meta, verifyErr := VerifyReleaseDir(resolvedDir, "", "")
			if verifyErr != nil {
				checks = append(checks, DoctorCheck{
					Severity: "FAIL",
					Check:    "materialized-release",
					text:     doctorPresentation{title: "Materialized release failed integrity check", fields: []doctorField{{"Path", resolvedDir}, {"Reason", verifyErr.Error()}}, command: doctorReinstall},
					Detail:   fmt.Sprintf("Materialized release at %s failed integrity check: %v. Re-run 'engentic install --apply'.", resolvedDir, verifyErr),
				})
			} else {
				actualID := filepath.Base(resolvedDir)
				if meta.Version != expectedVer || meta.TreeSHA256 != expectedDigest || actualID != expectedID {
					fields := []doctorField{{"Binary", expectedVer}, {"Installed", meta.Version}}
					if meta.Version == expectedVer {
						fields = append(fields, doctorField{"Expected ID", expectedID}, doctorField{"Installed ID", actualID})
					}
					checks = append(checks, DoctorCheck{
						Severity: "WARN",
						Check:    "materialized-release",
						text:     doctorPresentation{title: "Materialized release differs from binary", fields: fields, command: doctorReinstall},
						Detail: fmt.Sprintf(
							"Materialized release differs from binary: binary %s (%s), materialized %s (%s); run 'engentic install --apply' to update.",
							expectedVer, expectedID, meta.Version, actualID,
						),
					})
				} else {
					checks = append(checks, DoctorCheck{
						Severity: "PASS",
						Check:    "materialized-release",
						Detail:   fmt.Sprintf("Materialized release %s matches binary %s.", actualID, expectedVer),
					})
				}
			}
		}
	}

	// 2. Check managed rule blocks (intact, stale vs binary, or edited after apply; closes #52).
	expectedRules, err := AssembleRulesFromFS(bundle.FS)
	if err != nil {
		return nil, err
	}
	expectedBlockSHA := sha256Bytes([]byte(normalizeLineEndingsToLF(RenderManagedBlock(expectedRules))))

	mfKeys := make([]string, 0, len(ownership.ManagedFiles))
	for k := range ownership.ManagedFiles {
		mfKeys = append(mfKeys, k)
	}
	slices.Sort(mfKeys)
	checkedManagedFiles := 0
	for _, rawPath := range mfKeys {
		meta, _ := ownership.fileMeta(rawPath)
		if meta.Harness != "" && !slices.Contains(harnesses, meta.Harness) {
			continue
		}
		checkedManagedFiles++
		if !isRegularFileFollow(rawPath) || isSymlink(rawPath) {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "managed-rule-file",
				text:     doctorPresentation{title: "Managed rule file is missing or symlinked", harness: meta.Harness, fields: []doctorField{{"Path", rawPath}}, command: doctorReinstall},
				Detail:   fmt.Sprintf("Managed rule file missing or symlinked: %s. Re-run 'engentic install --apply'.", rawPath),
			})
			continue
		}
		data, err := os.ReadFile(rawPath)
		if err != nil {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "managed-rule-file",
				text:     doctorPresentation{title: "Cannot read managed rule file", harness: meta.Harness, fields: []doctorField{{"Path", rawPath}, {"Reason", err.Error()}}},
				Detail:   fmt.Sprintf("%s: %v", rawPath, err),
			})
			continue
		}
		text := string(data)
		startOff, endOff, found, err := LocateManagedBlock(text)
		if err != nil {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "managed-rule-delimiters",
				text:     doctorPresentation{title: "Managed rule delimiters are invalid", harness: meta.Harness, fields: []doctorField{{"Path", rawPath}, {"Reason", err.Error()}}},
				Detail:   fmt.Sprintf("%s: %v", rawPath, err),
			})
			continue
		}
		if !found {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "managed-rule-block",
				text:     doctorPresentation{title: "Managed rule block is missing", harness: meta.Harness, fields: []doctorField{{"Path", rawPath}}, command: doctorReinstall},
				Detail:   fmt.Sprintf("Managed engentic block missing from %s. Re-run 'engentic install --apply'.", rawPath),
			})
			continue
		}
		normalizedBlock := normalizeLineEndingsToLF(text[startOff:endOff])
		actualBlockSHA := sha256Bytes([]byte(normalizedBlock))
		switch {
		case actualBlockSHA == expectedBlockSHA:
			checks = append(checks, DoctorCheck{
				Severity: "PASS",
				Check:    "managed-rule-block",
				Detail:   fmt.Sprintf("%s (%s) managed block intact and up to date.", rawPath, meta.Harness),
			})
		case meta.BlockSHA256 != "" && actualBlockSHA == meta.BlockSHA256:
			checks = append(checks, DoctorCheck{
				Severity: "WARN",
				Check:    "managed-rule-block-stale",
				text:     doctorPresentation{title: "Managed rule block is outdated", harness: meta.Harness, fields: []doctorField{{"Path", rawPath}}, command: doctorReinstall},
				Detail: fmt.Sprintf(
					"%s (%s) managed block is stale (out of date with binary %s); run 'engentic install --apply' to update.",
					rawPath, meta.Harness, expectedVer,
				),
			})
		default:
			checks = append(checks, DoctorCheck{
				Severity: "WARN",
				Check:    "managed-rule-block-modified",
				text:     doctorPresentation{title: "Managed rule block was edited", harness: meta.Harness, fields: []doctorField{{"Path", rawPath}}, action: "Restore the managed rule block from this binary.", command: doctorReinstall},
				Detail: fmt.Sprintf(
					"%s (%s) managed block was edited after apply and differs from binary %s; run 'engentic install --apply' to restore.",
					rawPath, meta.Harness, expectedVer,
				),
			})
		}
	}

	// 3. Check managed skill & asset symlinks.
	msKeys := make([]string, 0, len(ownership.ManagedSymlinks))
	for k := range ownership.ManagedSymlinks {
		msKeys = append(msKeys, k)
	}
	slices.Sort(msKeys)
	checkedManagedLinks := 0
	checkedHarnessLinks := 0
	brokenManaged := 0
	installedHarnesses := map[string]bool{}
	for _, meta := range ownership.ManagedFiles {
		if _, ok := HarnessRuleRelpaths[meta.Harness]; ok && slices.Contains(harnesses, meta.Harness) {
			installedHarnesses[meta.Harness] = true
		}
	}
	ownedSkillsByHarness := map[string]map[string]bool{}

	for _, rawPath := range msKeys {
		meta, _ := ownership.symlinkMeta(rawPath)
		// Planning dedupes shared targets (pi+codex -> ~/.agents/skills) under
		// the first-selected harness, so attribution alone cannot scope a
		// single-sharer doctor run. Credit every selected harness whose skill
		// dir holds this link before applying the attribution skip.
		var sharers []string
		if meta.Kind == "skill" {
			dir := filepath.Dir(filepath.Clean(rawPath))
			for h, rel := range HarnessSkillDirs {
				if !samePath(harnessPath(home, h, rel), dir) {
					continue
				}
				if slices.Contains(harnesses, h) {
					sharers = append(sharers, h)
				}
			}
		}
		if isKnownHarness(meta.Harness) && !slices.Contains(harnesses, meta.Harness) && len(sharers) == 0 {
			continue
		}
		checkedManagedLinks++
		credit := sharers
		if slices.Contains(harnesses, meta.Harness) {
			checkedHarnessLinks++
			installedHarnesses[meta.Harness] = true
			if meta.Kind == "skill" && !slices.Contains(credit, meta.Harness) {
				credit = append(credit, meta.Harness)
			}
		}
		if len(sharers) > 0 && !slices.Contains(harnesses, meta.Harness) {
			// Sharer credit stands in for the unattributed harness link.
			checkedHarnessLinks++
		}
		for _, h := range credit {
			installedHarnesses[h] = true
			if ownedSkillsByHarness[h] == nil {
				ownedSkillsByHarness[h] = map[string]bool{}
			}
			ownedSkillsByHarness[h][filepath.Base(rawPath)] = true
		}
		if !isSymlink(rawPath) {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "managed-symlink",
				text:     doctorPresentation{title: "Managed symlink is missing or replaced", fields: []doctorField{{"Path", rawPath}}, command: doctorReinstall},
				Detail:   fmt.Sprintf("Managed symlink missing or replaced: %s. Re-run 'engentic install --apply'.", rawPath),
			})
			brokenManaged++
			continue
		}
		actualTarget, _ := os.Readlink(rawPath)
		if !pathExistsFollow(rawPath) {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "broken-managed-symlink",
				text:     doctorPresentation{title: "Managed symlink is broken", fields: []doctorField{{"Path", rawPath}, {"Target", actualTarget}, {"Alternative", "engentic uninstall"}}, command: doctorReinstall},
				Detail: fmt.Sprintf(
					"Managed symlink %s -> %s is broken. Re-run 'engentic install --apply' or 'engentic uninstall'.",
					rawPath, actualTarget,
				),
			})
			brokenManaged++
			continue
		}
		if meta.LinkTarget != nil && !linkMatchesAt(rawPath, actualTarget, *meta.LinkTarget) {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "managed-symlink-drift",
				text:     doctorPresentation{title: "Managed symlink drift", fields: []doctorField{{"Path", rawPath}, {"Current", actualTarget}, {"Expected", *meta.LinkTarget}}, action: "Restore the recorded target or reconcile ownership before reinstalling.", command: doctorReinstall},
				Detail: fmt.Sprintf(
					"Managed symlink %s points to '%s', expected '%s'. Restore the recorded target, or reconcile ownership, then re-run 'engentic install --apply'.",
					rawPath, actualTarget, *meta.LinkTarget,
				),
			})
			brokenManaged++
			continue
		}
		if meta.Kind == "skill" && !isRegularFileFollow(filepath.Join(rawPath, "SKILL.md")) {
			checks = append(checks, DoctorCheck{
				Severity: "FAIL",
				Check:    "skill-integrity",
				text:     doctorPresentation{title: "Managed skill is missing SKILL.md", fields: []doctorField{{"Path", rawPath}}},
				Detail:   fmt.Sprintf("Managed skill link %s does not contain SKILL.md.", rawPath),
			})
			brokenManaged++
		}
	}

	if len(opts.Only) > 0 && checkedManagedFiles == 0 && checkedHarnessLinks == 0 {
		checks = append(checks, DoctorCheck{
			Severity: "FAIL",
			Check:    "harness-not-installed",
			text:     doctorPresentation{title: "Harness installation is missing", fields: []doctorField{{"Harnesses", strings.Join(harnesses, ", ")}}, command: doctorReinstall},
			Detail:   fmt.Sprintf("No managed files or skill links tracked for %s. Run 'engentic install --apply'.", strings.Join(harnesses, ", ")),
		})
	}
	if checkedManagedLinks > 0 && brokenManaged == 0 {
		checks = append(checks, DoctorCheck{
			Severity: "PASS",
			Check:    "managed-symlinks",
			Detail:   fmt.Sprintf("All managed skill and shared asset symlinks resolve cleanly (%d checked).", checkedManagedLinks),
		})
	}

	// 4. Check skill set staleness against binary's embedded skills.
	expectedSkills := DiscoverSkillsFromFS(bundle.FS)
	expectedSkillSet := make(map[string]bool, len(expectedSkills))
	for _, s := range expectedSkills {
		expectedSkillSet[s] = true
	}
	installedHarnessList := make([]string, 0, len(installedHarnesses))
	for h := range installedHarnesses {
		installedHarnessList = append(installedHarnessList, h)
	}
	slices.Sort(installedHarnessList)
	for _, h := range installedHarnessList {
		owned := ownedSkillsByHarness[h]
		var missing, obsolete []string
		for _, s := range expectedSkills {
			if !owned[s] {
				missing = append(missing, s)
			}
		}
		for s := range owned {
			if !expectedSkillSet[s] {
				obsolete = append(obsolete, s)
			}
		}
		slices.Sort(obsolete)
		if len(missing) > 0 || len(obsolete) > 0 {
			var parts []string
			if len(missing) > 0 {
				parts = append(parts, "missing: "+strings.Join(missing, ", "))
			}
			if len(obsolete) > 0 {
				parts = append(parts, "obsolete: "+strings.Join(obsolete, ", "))
			}
			checks = append(checks, DoctorCheck{
				Severity: "WARN",
				Check:    "stale-skill-set",
				text:     doctorPresentation{title: "Outdated skill sets", harness: h, missing: missing, obsolete: obsolete, command: doctorReinstall},
				Detail: fmt.Sprintf(
					"Installed skill set for %s differs from binary %s (%s); run 'engentic install --apply' to update.",
					h, expectedVer, strings.Join(parts, "; "),
				),
			})
		}
	}

	// 5. Shared contract resolvability.
	requiredAssets := []string{
		filepath.Join(assetsRoot, "contracts", "WORKFLOW.md"),
		filepath.Join(assetsRoot, "contracts", "PLAN-FORMAT.md"),
	}
	var missingAssets []string
	for _, a := range requiredAssets {
		if !isRegularFileFollow(a) {
			missingAssets = append(missingAssets, a)
		}
	}
	if len(missingAssets) > 0 {
		checks = append(checks, DoctorCheck{
			Severity: "FAIL",
			Check:    "shared-contracts",
			text:     doctorPresentation{title: "Shared contracts are missing", fields: doctorFields("Path", missingAssets), command: doctorReinstall},
			Detail:   fmt.Sprintf("Shared contracts not resolvable: %s. Re-run 'engentic install --apply'.", strings.Join(missingAssets, ", ")),
		})
	} else {
		checks = append(checks, DoctorCheck{
			Severity: "PASS",
			Check:    "shared-contracts",
			Detail:   fmt.Sprintf("Shared contracts resolvable under %s.", assetsRoot),
		})
	}

	// 6. PATH shadowing check (read-only; never stores executable path in config).
	lookPath := opts.LookPath
	if lookPath == nil {
		lookPath = exec.LookPath
	}
	selfExe := opts.SelfExecutable
	if selfExe == nil {
		selfExe = os.Executable
	}
	if foundPath, lpErr := lookPath("engentic"); lpErr == nil && foundPath != "" {
		if selfPath, selfErr := selfExe(); selfErr == nil && selfPath != "" {
			foundInfo, err1 := os.Stat(foundPath)
			selfInfo, err2 := os.Stat(selfPath)
			if err1 != nil || err2 != nil || !os.SameFile(foundInfo, selfInfo) {
				checks = append(checks, DoctorCheck{
					Severity: "WARN",
					Check:    "path-shadowing",
					text:     doctorPresentation{title: "PATH shadowing", fields: []doctorField{{"Resolved", foundPath}, {"Running", selfPath}}, action: "Check PATH ordering and stale launcher links."},
					Detail: fmt.Sprintf(
						"PATH resolves 'engentic' to %s, which differs from the running binary; remove any stale launcher link or check PATH ordering.",
						foundPath,
					),
				})
			}
		}
	}

	// 7. Legacy safety hook migration.
	checks = append(checks, hookChecks...)
	checks = append(checks, inspectHookCommandPaths(home, harnesses)...)

	// Retain the core-only notes for JSON consumers.
	for _, h := range harnesses {
		if _, ok := safetyHookTargetPath(home, h); !ok {
			checks = append(checks, DoctorCheck{
				Severity: "INFO",
				Check:    "safety-hook",
				text:     doctorPresentation{omitFromText: true},
				Detail:   fmt.Sprintf("%s has no safety hook (core-only harness); no hook coverage is installed or claimed.", h),
			})
		}
	}

	// 7b. On Windows, adapters invoke the Go binary directly; warn only
	// when an installed config still points at the POSIX shell guard.
	goos := opts.GOOS
	if goos == "" {
		goos = runtime.GOOS
	}
	if goos == "windows" {
		for _, stalePath := range stalePOSIXHookConfigs(home, harnesses) {
			checks = append(checks, DoctorCheck{
				Severity: "WARN",
				Check:    "hooks-posix-only",
				text:     doctorPresentation{title: "POSIX safety hook configured on Windows", fields: []doctorField{{"Path", stalePath}}, action: legacySafetyHookAction},
				Detail:   fmt.Sprintf("%s invokes the legacy POSIX shell guard without a native Windows override. %s", stalePath, legacySafetyHookAction),
			})
		}
	}

	// 8. Duplicate Codex skills warning.
	codexLegacy := harnessPath(home, "codex", []string{".codex", "skills"})
	agentsSkills := harnessPath(home, "codex", HarnessSkillDirs["codex"])
	if isDirFollow(codexLegacy) && isDirFollow(agentsSkills) {
		e1, err1 := os.ReadDir(codexLegacy)
		e2, err2 := os.ReadDir(agentsSkills)
		if err1 == nil && err2 == nil {
			set1 := make(map[string]bool, len(e1))
			for _, e := range e1 {
				set1[e.Name()] = true
			}
			var dups []string
			for _, e := range e2 {
				if set1[e.Name()] {
					dups = append(dups, e.Name())
				}
			}
			slices.Sort(dups)
			if len(dups) > 0 {
				checks = append(checks, DoctorCheck{
					Severity: "WARN",
					Check:    "duplicate-skill-discovery",
					text:     doctorPresentation{title: "Duplicate skill discovery", fields: []doctorField{{"Skills", strings.Join(dups, ", ")}, {"Locations", agentsSkills}, {"", codexLegacy}}},
					Detail:   fmt.Sprintf("Skills present in both %s and %s: %s", agentsSkills, codexLegacy, strings.Join(dups, ", ")),
				})
			}
		}
	}

	// 9. Foreign broken symlinks warning.
	_, foreignBroken := scanBrokenSymlinks(home, harnesses, ownership)
	if len(foreignBroken) > 0 {
		paths := make([]string, len(foreignBroken))
		for i, x := range foreignBroken {
			paths[i] = x.Path
		}
		checks = append(checks, DoctorCheck{
			Severity: "WARN",
			Check:    "foreign-broken-symlinks",
			text:     doctorPresentation{title: "Foreign broken symlinks", fields: doctorFields("Path", paths), action: "Engentic left these links untouched."},
			Detail:   fmt.Sprintf("Foreign broken symlinks detected (left untouched): %s", strings.Join(paths, ", ")),
		})
	}

	toolchain := inspectTokless(home, ownership.Tokless, harnesses)
	status := toolchain.Status()
	for _, c := range checks {
		if c.Severity == "FAIL" {
			status = "fail"
			break
		}
	}
	var rrPtr *string
	if ownership.RepoRoot != "" {
		rr := ownership.RepoRoot
		rrPtr = &rr
	}
	return &DoctorReport{
		Status:                status,
		Toolchain:             toolchain,
		OwnershipPath:         ownPath,
		RepoRoot:              rrPtr,
		ReleaseID:             ownership.ReleaseID,
		BinaryVersion:         expectedVer,
		Checks:                checks,
		ForeignBrokenSymlinks: foreignBroken,
	}, nil
}

func normalizeLineEndingsToLF(s string) string {
	s = strings.ReplaceAll(s, "\r\n", "\n")
	return strings.ReplaceAll(s, "\r", "\n")
}

type hookConfigFile struct {
	harness string
	path    string
}

func hookConfigCandidates(home string, harnesses []string) []hookConfigFile {
	candidates := []hookConfigFile{}
	for _, harness := range harnesses {
		if harness != "claude-code" && harness != "codex" {
			continue
		}
		path, err := safetyHookRemovalTarget(home, harness)
		if err == nil && preflightWriteTarget(path, false) == nil {
			candidates = append(candidates, hookConfigFile{harness: harness, path: path})
		}
	}
	return candidates
}

// stalePOSIXHookConfigs returns config paths whose hook entries still run
// the POSIX shell guard on a host where a native Windows invocation exists.
// A hook entry with a commandWindows engentic.exe override is not stale:
// Windows uses that entry instead of the POSIX command.
func stalePOSIXHookConfigs(home string, harnesses []string) []string {
	var stale []string
	for _, cfg := range hookConfigCandidates(home, harnesses) {
		if !isRegularFileFollow(cfg.path) {
			continue
		}
		raw, err := os.ReadFile(cfg.path)
		if err != nil {
			continue
		}
		cleaned, err := stripJSONC(string(raw))
		if err != nil {
			continue
		}
		var doc map[string]any
		if err := json.Unmarshal([]byte(cleaned), &doc); err != nil {
			continue
		}
		hooksVal, ok := doc["hooks"]
		if !ok || hooksVal == nil {
			continue
		}
		if hasStalePOSIXHookEntry(hooksVal) {
			stale = append(stale, cfg.path)
		}
	}
	return stale
}

func hasStalePOSIXHookEntry(v any) bool {
	found := false
	var walk func(node any)
	walk = func(node any) {
		switch x := node.(type) {
		case map[string]any:
			cmd, _ := x["command"].(string)
			cmdWin, _ := x["commandWindows"].(string)
			if strings.Contains(cmd, "one-way-door-guard.sh") && !(strings.Contains(cmdWin, "engentic.exe") && strings.Contains(cmdWin, "one-way-door")) {
				found = true
			}
			for _, val := range x {
				walk(val)
			}
		case []any:
			for _, item := range x {
				walk(item)
			}
		}
	}
	walk(v)
	return found
}

func inspectHookCommandPaths(home string, harnesses []string) []DoctorCheck {
	candidates := hookConfigCandidates(home, harnesses)

	resolvedHome := resolveNonStrict(home)
	stableHooksDir := filepath.Join(resolvedHome, ".agents", "engentic", "hooks")
	var out []DoctorCheck

	for _, cfg := range candidates {
		if !isRegularFileFollow(cfg.path) {
			continue
		}
		raw, err := os.ReadFile(cfg.path)
		if err != nil {
			continue
		}
		cleaned, err := stripJSONC(string(raw))
		if err != nil {
			continue
		}
		var doc map[string]any
		if err := json.Unmarshal([]byte(cleaned), &doc); err != nil {
			continue
		}
		hooksVal, ok := doc["hooks"]
		if !ok || hooksVal == nil {
			continue
		}
		commands := collectHookCommands(hooksVal)
		for _, cmd := range commands {
			if !isEngenticHookCommand(cmd) {
				continue
			}
			execPath := expandHomePrefix(extractHookScriptToken(cmd), resolvedHome)
			if !isStrictlyInsideDir(execPath, stableHooksDir) {
				out = append(out, DoctorCheck{
					Severity: "WARN",
					Check:    "hook-command-path",
					text:     doctorPresentation{title: "Safety hook points outside the managed directory", harness: cfg.harness, fields: []doctorField{{"Config", cfg.path}, {"Current", cmd}}, action: legacySafetyHookAction},
					Detail: fmt.Sprintf(
						"%s (%s) hook command %q points outside %s. %s",
						cfg.path, cfg.harness, cmd, stableHooksDir, legacySafetyHookAction,
					),
				})
			}
		}
	}
	return out
}

func collectHookCommands(v any) []string {
	var cmds []string
	var walk func(node any)
	walk = func(node any) {
		switch x := node.(type) {
		case map[string]any:
			for _, key := range []string{"command", "commandWindows"} {
				if cmd, ok := x[key].(string); ok && strings.TrimSpace(cmd) != "" {
					cmds = append(cmds, cmd)
				}
			}
			keys := make([]string, 0, len(x))
			for k := range x {
				if k != "command" && k != "commandWindows" {
					keys = append(keys, k)
				}
			}
			slices.Sort(keys)
			for _, k := range keys {
				walk(x[k])
			}
		case []any:
			for _, item := range x {
				walk(item)
			}
		}
	}
	walk(v)
	return cmds
}

func isEngenticHookCommand(cmd string) bool {
	return strings.Contains(cmd, "one-way-door-guard") ||
		strings.Contains(cmd, "ENGENTIC_ROOT") ||
		(strings.Contains(cmd, "engentic") && strings.Contains(cmd, "hooks"))
}

// splitShellWords splits a command string into shell words across adjacent quoted/unquoted segments.
func splitShellWords(cmd string) []string {
	var words []string
	var cur strings.Builder
	inWord := false
	i := 0
	for i < len(cmd) {
		ch := cmd[i]
		if ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' {
			if inWord {
				words = append(words, cur.String())
				cur.Reset()
				inWord = false
			}
			i++
			continue
		}
		inWord = true
		if ch == '\'' {
			i++
			for i < len(cmd) && cmd[i] != '\'' {
				cur.WriteByte(cmd[i])
				i++
			}
			if i < len(cmd) {
				i++
			}
			continue
		}
		if ch == '"' {
			i++
			for i < len(cmd) && cmd[i] != '"' {
				// Inside double quotes a backslash escapes only " or \
				// itself; Windows paths keep their other backslashes.
				if cmd[i] == '\\' && i+1 < len(cmd) && (cmd[i+1] == '"' || cmd[i+1] == '\\') {
					i++
				}
				cur.WriteByte(cmd[i])
				i++
			}
			if i < len(cmd) {
				i++
			}
			continue
		}
		if ch == '\\' && i+1 < len(cmd) {
			i++
			cur.WriteByte(cmd[i])
			i++
			continue
		}
		cur.WriteByte(ch)
		i++
	}
	if inWord {
		words = append(words, cur.String())
	}
	return words
}

// extractHookScriptToken finds the executable in a direct hook invocation,
// including leading assignments, exec, and shell interpreter wrappers.
func extractHookScriptToken(cmd string) string {
	words := splitShellWords(cmd)
	idx := 0
	for idx < len(words) && isShellAssignment(words[idx]) {
		idx++
	}
	if idx < len(words) && words[idx] == "exec" {
		idx++
		for idx < len(words) {
			if words[idx] == "--" {
				idx++
				break
			}
			flags, ok := strings.CutPrefix(words[idx], "-")
			settings, takesName := strings.CutSuffix(flags, "a")
			if !ok || flags == "" || strings.Trim(settings, "cl") != "" {
				break
			}
			idx++
			if takesName {
				idx++
			}
		}
	}
	if idx < len(words) && filepath.Base(words[idx]) == "env" {
		idx++
		for idx < len(words) && (strings.HasPrefix(words[idx], "-") || isShellAssignment(words[idx])) {
			idx++
		}
	}
	if idx < len(words) {
		base := filepath.Base(words[idx])
		if base == "sh" || base == "bash" || base == "zsh" {
			idx++
			for idx < len(words) && strings.HasPrefix(words[idx], "-") && words[idx] != "--" {
				idx++
			}
			if idx < len(words) && words[idx] == "--" {
				idx++
			}
		}
	}
	if idx < len(words) {
		return words[idx]
	}
	return ""
}

func isShellAssignment(word string) bool {
	name, _, ok := strings.Cut(word, "=")
	name = strings.TrimSuffix(name, "+")
	return ok && name != "" && (name[0] < '0' || name[0] > '9') &&
		strings.IndexFunc(name, func(r rune) bool {
			return !(r == '_' || r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9')
		}) == -1
}

func expandHomePrefix(token, home string) string {
	switch {
	case strings.HasPrefix(token, "~/"):
		return filepath.Join(home, token[2:])
	case strings.HasPrefix(token, "$HOME/"):
		return filepath.Join(home, token[6:])
	case strings.HasPrefix(token, "${HOME}/"):
		return filepath.Join(home, token[8:])
	case strings.HasPrefix(token, "%USERPROFILE%/"):
		return filepath.Join(home, token[len("%USERPROFILE%/"):])
	case strings.HasPrefix(token, "%USERPROFILE%\\"):
		return filepath.Join(home, token[len("%USERPROFILE%\\"):])
	default:
		return token
	}
}

func isStrictlyInsideDir(candidate, dir string) bool {
	if candidate == "" || !filepath.IsAbs(candidate) {
		return false
	}
	// Resolve existing ancestor symlinks (e.g. macOS /var -> /private/var) without following the leaf hook symlink.
	candDir := resolveNonStrict(filepath.Dir(filepath.Clean(candidate)))
	cleanCand := filepath.Join(candDir, filepath.Base(filepath.Clean(candidate)))
	cleanDir := resolveNonStrict(dir)
	rel, err := filepath.Rel(cleanDir, cleanCand)
	if err != nil {
		return false
	}
	return rel != "." && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator))
}

// stripJSONC removes // and /* */ comments and trailing commas outside string literals.
func stripJSONC(text string) (string, error) {
	var noComments strings.Builder
	noComments.Grow(len(text))
	inStr := false
	escape := false
	for i := 0; i < len(text); {
		ch := text[i]
		if inStr {
			noComments.WriteByte(ch)
			if escape {
				escape = false
			} else if ch == '\\' {
				escape = true
			} else if ch == '"' {
				inStr = false
			}
			i++
			continue
		}
		if ch == '"' {
			inStr = true
			noComments.WriteByte(ch)
			i++
		} else if ch == '/' && i+1 < len(text) && text[i+1] == '/' {
			i += 2
			for i < len(text) && text[i] != '\n' {
				i++
			}
		} else if ch == '/' && i+1 < len(text) && text[i+1] == '*' {
			i += 2
			closed := false
			for i+1 < len(text) {
				if text[i] == '*' && text[i+1] == '/' {
					i += 2
					closed = true
					break
				}
				i++
			}
			if !closed {
				return "", fmt.Errorf("unclosed block comment in JSONC")
			}
		} else {
			noComments.WriteByte(ch)
			i++
		}
	}

	s := noComments.String()
	var final strings.Builder
	final.Grow(len(s))
	inStr = false
	escape = false
	for j := 0; j < len(s); {
		ch := s[j]
		if inStr {
			final.WriteByte(ch)
			if escape {
				escape = false
			} else if ch == '\\' {
				escape = true
			} else if ch == '"' {
				inStr = false
			}
			j++
			continue
		}
		if ch == '"' {
			inStr = true
			final.WriteByte(ch)
			j++
		} else if ch == ',' {
			k := j + 1
			for k < len(s) && (s[k] == ' ' || s[k] == '\t' || s[k] == '\r' || s[k] == '\n') {
				k++
			}
			if k < len(s) && (s[k] == '}' || s[k] == ']') {
				j++
			} else {
				final.WriteByte(ch)
				j++
			}
		} else {
			final.WriteByte(ch)
			j++
		}
	}
	return final.String(), nil
}
