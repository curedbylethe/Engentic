package install

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"sort"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/fsx"
	"github.com/curedbylethe/Engentic/internal/pycompat"
	"github.com/curedbylethe/Engentic/internal/tabtext"
)

var DefaultHarnesses = []string{"claude-code", "codex", "opencode", "pi", "antigravity", "copilot", "cursor"}

var HarnessAliases = map[string]string{
	"claude":         "claude-code",
	"claude-code":    "claude-code",
	"codex":          "codex",
	"opencode":       "opencode",
	"pi":             "pi",
	"antigravity":    "antigravity",
	"copilot":        "copilot",
	"github-copilot": "copilot",
	"cursor":         "cursor",
}

var HarnessRuleRelpaths = map[string][]string{
	"claude-code": {".claude", "CLAUDE.md"},
	"codex":       {".codex", "AGENTS.md"},
	"opencode":    {".config", "opencode", "AGENTS.md"},
	"pi":          {".pi", "agent", "AGENTS.md"},
	"antigravity": {".gemini", "AGENTS.md"},
}

var HarnessSkillDirs = map[string][]string{
	"claude-code": {".claude", "skills"},
	"codex":       {".agents", "skills"},
	"opencode":    {".config", "opencode", "skills"},
	"pi":          {".agents", "skills"},
	"antigravity": {".gemini", "config", "skills"},
	"copilot":     {".copilot", "skills"},
	"cursor":      {".cursor", "skills"},
}

// isKnownHarness reports whether h names a registered harness. Skills-only
// harnesses (copilot, cursor) have no rules relpath, so membership must check
// both registries, not rules alone.
func isKnownHarness(h string) bool {
	if _, ok := HarnessRuleRelpaths[h]; ok {
		return true
	}
	_, ok := HarnessSkillDirs[h]
	return ok
}

var HookSnippetRelpaths = map[string]string{
	"claude-code": "adapters/claude-code/hook-snippet.json",
	"codex":       "adapters/codex/hook-snippet.json",
	"opencode":    "adapters/opencode/one-way-door-guard.ts",
}

// HookSnippetRelpath returns the opt-in hook snippet relpath for a harness
// on the given GOOS. Claude Code gets its Windows exec-form snippet on
// Windows; every other harness (and every other OS) uses the POSIX snippet.
func HookSnippetRelpath(harness, goos string) (string, bool) {
	if harness == "claude-code" && goos == "windows" {
		return "adapters/claude-code/hook-snippet.windows.json", true
	}
	rel, ok := HookSnippetRelpaths[harness]
	return rel, ok
}

func NormalizeHarnesses(only []string) ([]string, error) {
	if len(only) == 0 {
		out := make([]string, len(DefaultHarnesses))
		copy(out, DefaultHarnesses)
		return out, nil
	}
	selected := make([]string, 0, len(only))
	for _, raw := range only {
		key, ok := HarnessAliases[strings.ToLower(strings.TrimSpace(raw))]
		if !ok {
			return nil, fmt.Errorf("Unsupported harness %q; expected one of: claude-code, codex, opencode, pi, antigravity, copilot, cursor", raw)
		}
		if !slices.Contains(selected, key) {
			selected = append(selected, key)
		}
	}
	return selected, nil
}

type SymlinkSpec struct {
	Path           string `json:"path"`
	LinkTarget     string `json:"link_target"`
	Harness        string `json:"harness"`
	Kind           string `json:"kind"`
	PreviousTarget string `json:"previous_target,omitempty"`
}

func desiredStoreSymlinks(home string, harnesses []string, bundle AssetBundle, releaseID string) []SymlinkSpec {
	var desired []SymlinkSpec

	assetsRoot := filepath.Join(home, ".agents", "engentic")
	currentLink := filepath.Join(assetsRoot, "current")
	desired = append(desired, SymlinkSpec{
		Path:       currentLink,
		LinkTarget: desiredLinkTarget(currentLink, filepath.Join("releases", releaseID)),
		Harness:    "shared",
		Kind:       "release",
	})

	for _, name := range SharedStoreAssets {
		if _, err := fs.Stat(bundle.FS, name); err == nil {
			assetLink := filepath.Join(assetsRoot, name)
			desired = append(desired, SymlinkSpec{
				Path:       assetLink,
				LinkTarget: desiredLinkTarget(assetLink, filepath.Join("current", name)),
				Harness:    "shared",
				Kind:       "asset",
			})
		}
	}

	skillNames := DiscoverSkillsFromFS(bundle.FS)
	seen := map[string]bool{}
	for _, harness := range harnesses {
		destRoot := filepath.Join(append([]string{home}, HarnessSkillDirs[harness]...)...)
		for _, name := range skillNames {
			linkPath := filepath.Join(destRoot, name)
			if seen[linkPath] {
				continue
			}
			seen[linkPath] = true
			desired = append(desired, SymlinkSpec{
				Path:       linkPath,
				LinkTarget: desiredLinkTarget(linkPath, filepath.Join(currentLink, "skills", name)),
				Harness:    harness,
				Kind:       "skill",
			})
		}
	}

	return desired
}

type BrokenSymlink struct {
	Path       string `json:"path"`
	LinkTarget string `json:"link_target"`
	Owned      string `json:"owned,omitempty"`
	Obsolete   string `json:"obsolete,omitempty"`
	Harness    string `json:"harness,omitempty"`
}

func scanBrokenSymlinks(home string, harnesses []string, ownership *OwnershipManifest) (managed, foreign []BrokenSymlink) {
	managed = []BrokenSymlink{}
	foreign = []BrokenSymlink{}
	seen := map[string]bool{}

	ownedPaths := make([]string, 0, len(ownership.ManagedSymlinks))
	for p := range ownership.ManagedSymlinks {
		ownedPaths = append(ownedPaths, p)
	}
	slices.Sort(ownedPaths)

	for _, rawPath := range ownedPaths {
		meta, _ := ownership.symlinkMeta(rawPath)
		if isKnownHarness(meta.Harness) && !slices.Contains(harnesses, meta.Harness) {
			continue
		}
		p := filepath.Clean(rawPath)
		seen[canonicalOwnershipKey(p)] = true
		if meta.Kind == "bin" {
			// Launcher link removal is governed strictly by planInstallInternal's
			// verified target-equality check; never auto-prune via --prune-managed-broken.
			continue
		}
		if isSymlink(p) && !pathExistsFollow(p) {
			lt, err := os.Readlink(p)
			if err != nil {
				continue
			}
			if meta.LinkTarget != nil && !linkMatchesAt(p, lt, *meta.LinkTarget) {
				continue
			}
			managed = append(managed, BrokenSymlink{
				Path:       p,
				LinkTarget: lt,
				Owned:      "true",
			})
		}
	}

	for _, harness := range harnesses {
		rel, ok := HarnessSkillDirs[harness]
		if !ok {
			continue
		}
		skillsDir := filepath.Join(append([]string{home}, rel...)...)
		if !isDirFollow(skillsDir) {
			continue
		}
		entries, err := os.ReadDir(skillsDir)
		if err != nil {
			continue
		}
		names := make([]string, 0, len(entries))
		for _, e := range entries {
			names = append(names, e.Name())
		}
		slices.Sort(names)
		for _, name := range names {
			key := filepath.Join(skillsDir, name)
			if seen[canonicalOwnershipKey(key)] {
				continue
			}
			if isSymlink(key) && !pathExistsFollow(key) {
				seen[canonicalOwnershipKey(key)] = true
				lt, _ := os.Readlink(key)
				rec := BrokenSymlink{
					Path:       key,
					LinkTarget: lt,
					Harness:    harness,
				}
				if _, isOwned := ownership.symlinkMeta(key); isOwned {
					managed = append(managed, rec)
				} else {
					foreign = append(foreign, rec)
				}
			}
		}
	}
	return managed, foreign
}

type PlanOptions struct {
	Home               string
	RepoRoot           string
	Assets             *AssetBundle
	Only               []string
	OwnershipPath      string
	PruneManagedBroken bool
	WithHooks          bool
	InstallSafetyHooks bool
	FullDiff           bool
	LinkBin            bool
}

type WritePlan struct {
	Harness       string  `json:"harness"`
	Target        string  `json:"target"`
	Exists        bool    `json:"exists"`
	SymlinkTarget string  `json:"symlink_target,omitempty"`
	Error         string  `json:"error,omitempty"`
	BeforeBytes   int     `json:"before_bytes"`
	AfterBytes    int     `json:"after_bytes"`
	BeforeSHA256  *string `json:"before_sha256,omitempty"`
	AfterSHA256   string  `json:"after_sha256,omitempty"`
	Diff          string  `json:"diff,omitempty"`
	hasSHAs       bool
	safetyHook    []byte
}

func (w WritePlan) MarshalJSON() ([]byte, error) {
	m := map[string]any{
		"harness":      w.Harness,
		"target":       w.Target,
		"exists":       w.Exists,
		"before_bytes": w.BeforeBytes,
		"after_bytes":  w.AfterBytes,
	}
	if w.SymlinkTarget != "" {
		m["symlink_target"] = w.SymlinkTarget
	}
	if w.Error != "" {
		m["error"] = w.Error
	}
	if w.hasSHAs {
		m["before_sha256"] = w.BeforeSHA256
		m["after_sha256"] = w.AfterSHA256
		m["diff"] = w.Diff
	}
	return json.Marshal(m)
}

type Collision struct {
	Path   string `json:"path"`
	Reason string `json:"reason"`
}

type OptInHook struct {
	Harness     string `json:"harness"`
	SnippetPath string `json:"snippet_path"`
	Note        string `json:"note"`
}

type MigrationItem struct {
	Path        string `json:"path"`
	Type        string `json:"type"`
	Action      string `json:"action"`
	Equivalence string `json:"equivalence"`
	Reason      string `json:"reason"`
}

type InstallPlan struct {
	Harnesses                 []string         `json:"harnesses"`
	RepoRoot                  string           `json:"repo_root,omitempty"`
	ReleaseID                 string           `json:"release_id,omitempty"`
	ReleaseVersion            string           `json:"release_version,omitempty"`
	ReleaseDigest             string           `json:"release_digest,omitempty"`
	ReleaseDir                string           `json:"release_dir,omitempty"`
	OwnershipPath             string           `json:"ownership_path"`
	Writes                    []WritePlan      `json:"writes"`
	CreateSymlinks            []SymlinkSpec    `json:"create_symlinks"`
	UpdateSymlinks            []SymlinkSpec    `json:"update_symlinks"`
	AlreadyLinkedCount        int              `json:"already_linked_count"`
	PreexistingUnmanagedLinks []string         `json:"preexisting_unmanaged_links"`
	DriftedManagedLinks       []SymlinkSpec    `json:"drifted_managed_links"`
	Collisions                []Collision      `json:"collisions"`
	RemoveBrokenSymlinks      []BrokenSymlink  `json:"remove_broken_symlinks"`
	ManagedBrokenSymlinks     []BrokenSymlink  `json:"managed_broken_symlinks"`
	ForeignBrokenSymlinks     []BrokenSymlink  `json:"foreign_broken_symlinks"`
	OptInHooks                []OptInHook      `json:"opt_in_hooks"`
	Migrations                *[]MigrationItem `json:"migrations,omitempty"`
	ReviewToken               string           `json:"review_token,omitempty"`
}

func (p *InstallPlan) migrationItems() []MigrationItem {
	if p == nil || p.Migrations == nil {
		return nil
	}
	return *p.Migrations
}

type syncPlanResult struct {
	Writes                []WritePlan
	RemoveBrokenSymlinks  []BrokenSymlink
	ManagedBrokenSymlinks []BrokenSymlink
	ForeignBrokenSymlinks []BrokenSymlink
}

func planSyncInternal(opts PlanOptions, bundle AssetBundle, harnesses []string, ownPath string, ownership *OwnershipManifest, createMissingParents bool) (*syncPlanResult, error) {
	assembled, err := AssembleRulesFromFS(bundle.FS)
	if err != nil {
		return nil, err
	}
	block := RenderManagedBlock(assembled)
	blockBytesLen := len([]byte(block))

	writes := []WritePlan{}
	for _, harness := range harnesses {
		rel, ok := HarnessRuleRelpaths[harness]
		if !ok {
			continue // skills-only harness: no rules file to sync
		}
		t := filepath.Join(append([]string{opts.Home}, rel...)...)
		if !pathExistsFollow(filepath.Dir(t)) && !createMissingParents {
			continue
		}
		if isSymlink(t) {
			lt, _ := os.Readlink(t)
			beforeBytes := 0
			if info, err := os.Stat(t); err == nil && info.Mode().IsRegular() {
				beforeBytes = int(info.Size())
			}
			writes = append(writes, WritePlan{
				Harness:       harness,
				Target:        t,
				Exists:        pathExistsFollow(t),
				SymlinkTarget: lt,
				Error:         "target is a symlink",
				BeforeBytes:   beforeBytes,
				AfterBytes:    blockBytesLen + 1,
			})
			continue
		}
		if isDirFollow(t) {
			writes = append(writes, WritePlan{
				Harness:     harness,
				Target:      t,
				Exists:      true,
				Error:       "target is a directory",
				BeforeBytes: 0,
				AfterBytes:  blockBytesLen + 1,
			})
			continue
		}

		var currentPtr *string
		var exists bool
		if isRegularFileFollow(t) {
			data, err := os.ReadFile(t)
			if err != nil {
				return nil, err
			}
			if !utf8.Valid(data) {
				return nil, fmt.Errorf("invalid UTF-8 in %s", t)
			}
			s := string(data)
			currentPtr = &s
			exists = true
		}

		merged, err := MergeManagedBlock(currentPtr, assembled)
		if err != nil {
			beforeLen := 0
			if currentPtr != nil {
				beforeLen = len([]byte(*currentPtr))
			}
			writes = append(writes, WritePlan{
				Harness:     harness,
				Target:      t,
				Exists:      exists,
				Error:       err.Error(),
				BeforeBytes: beforeLen,
				AfterBytes:  0,
			})
			continue
		}

		if currentPtr == nil || *currentPtr != merged {
			beforeStr := ""
			if currentPtr != nil {
				beforeStr = *currentPtr
			}
			beforeBytes := []byte(beforeStr)
			afterBytes := []byte(merged)
			var beforeSHA *string
			if exists {
				s := sha256Bytes(beforeBytes)
				beforeSHA = &s
			}
			writes = append(writes, WritePlan{
				Harness:      harness,
				Target:       t,
				Exists:       exists,
				BeforeBytes:  len(beforeBytes),
				AfterBytes:   len(afterBytes),
				BeforeSHA256: beforeSHA,
				AfterSHA256:  sha256Bytes(afterBytes),
				Diff:         BuildUnifiedDiff(filepath.Base(t), beforeStr, merged, opts.FullDiff),
				hasSHAs:      true,
			})
		}
	}

	managedBroken, foreignBroken := scanBrokenSymlinks(opts.Home, harnesses, ownership)
	removeBroken := []BrokenSymlink{}
	if opts.PruneManagedBroken {
		removeBroken = append(removeBroken, managedBroken...)
	}

	return &syncPlanResult{
		Writes:                writes,
		RemoveBrokenSymlinks:  removeBroken,
		ManagedBrokenSymlinks: managedBroken,
		ForeignBrokenSymlinks: foreignBroken,
	}, nil
}

// PlanInstall computes the dry-run install plan. Read-only: allows newer ownership manifests.
func PlanInstall(opts PlanOptions) (*InstallPlan, error) {
	return planInstallInternal(opts, true)
}

func planInstallInternal(opts PlanOptions, allowNewer bool) (*InstallPlan, error) {
	if opts.LinkBin {
		return nil, errors.New("--link-bin is not supported by the standalone binary; place engentic on PATH through your package manager or ~/.local/bin directly")
	}
	opts.Home = filepath.Clean(opts.Home)
	if opts.OwnershipPath != "" {
		opts.OwnershipPath = filepath.Clean(opts.OwnershipPath)
	}
	harnesses, err := NormalizeHarnesses(opts.Only)
	if err != nil {
		return nil, err
	}
	ownPath := opts.OwnershipPath
	if ownPath == "" {
		ownPath = DefaultOwnershipPath(opts.Home)
	}
	bundle := resolveAssetBundle(opts)
	releaseID, releaseVersion, releaseDigest, err := ReleaseIdentity(bundle)
	if err != nil {
		return nil, err
	}
	assetsRoot := filepath.Join(opts.Home, ".agents", "engentic")
	releaseDir := filepath.Join(assetsRoot, "releases", releaseID)

	ownership, err := LoadOwnershipManifest(ownPath, "", allowNewer)
	if err != nil {
		return nil, err
	}

	rulePlan, err := planSyncInternal(opts, bundle, harnesses, ownPath, ownership, true)
	if err != nil {
		return nil, err
	}

	desired := desiredStoreSymlinks(opts.Home, harnesses, bundle, releaseID)
	desiredPaths := make(map[string]bool, len(desired))
	for _, d := range desired {
		desiredPaths[canonicalOwnershipKey(d.Path)] = true
	}

	createSymlinks := []SymlinkSpec{}
	updateSymlinks := []SymlinkSpec{}
	collisions := []Collision{}
	alreadyLinked := 0
	preexistingUnmanaged := []string{}
	driftedManaged := []SymlinkSpec{}

	for _, item := range desired {
		p := item.Path
		target := item.LinkTarget
		if isSymlink(p) {
			cur, err := os.Readlink(p)
			if err != nil {
				return nil, err
			}
			_, owned := ownership.symlinkMeta(p)
			if linkMatchesAt(p, cur, target) {
				alreadyLinked++
			} else if owned {
				spec := item
				spec.PreviousTarget = cur
				updateSymlinks = append(updateSymlinks, spec)
			} else {
				collisions = append(collisions, Collision{
					Path:   p,
					Reason: fmt.Sprintf("existing non-owned symlink points to '%s'", cur),
				})
			}
		} else if pathExistsFollow(p) {
			collisions = append(collisions, Collision{
				Path:   p,
				Reason: "existing non-owned file or directory at target path",
			})
		} else {
			createSymlinks = append(createSymlinks, item)
		}
	}

	removeBroken := []BrokenSymlink{}
	for _, sym := range rulePlan.RemoveBrokenSymlinks {
		if !desiredPaths[canonicalOwnershipKey(sym.Path)] {
			removeBroken = append(removeBroken, sym)
		}
	}
	managedBroken := []BrokenSymlink{}
	for _, sym := range rulePlan.ManagedBrokenSymlinks {
		if !desiredPaths[canonicalOwnershipKey(sym.Path)] {
			managedBroken = append(managedBroken, sym)
		}
	}

	// Plan removal of owned obsolete links:
	// - owned Python-era scripts asset link (when target matches recorded target)
	// - owned $HOME/.local/bin/engentic launcher link ONLY when manifest records it as owned
	//   AND its current target equals the recorded target (otherwise report and leave alone)
	// - obsolete managed skill symlinks (logo-generator or store-linked skills removed in a newer release)
	seenRemove := make(map[string]bool, len(removeBroken))
	for _, sym := range removeBroken {
		seenRemove[canonicalOwnershipKey(sym.Path)] = true
	}
	ownedKeys := make([]string, 0, len(ownership.ManagedSymlinks))
	for k := range ownership.ManagedSymlinks {
		ownedKeys = append(ownedKeys, k)
	}
	slices.Sort(ownedKeys)
	binLinkPath := filepath.Join(opts.Home, ".local", "bin", "engentic")
	binOwned := false

	for _, rawPath := range ownedKeys {
		meta, _ := ownership.symlinkMeta(rawPath)
		cleanPath := filepath.Clean(rawPath)
		if cleanPath == binLinkPath || meta.Kind == "bin" {
			binOwned = true
		}
		if isKnownHarness(meta.Harness) && !slices.Contains(harnesses, meta.Harness) {
			continue
		}
		if desiredPaths[canonicalOwnershipKey(rawPath)] || seenRemove[canonicalOwnershipKey(rawPath)] {
			continue
		}

		switch {
		case meta.Kind == "bin":
			if isSymlink(cleanPath) {
				actualTarget, err := os.Readlink(cleanPath)
				if err != nil {
					continue
				}
				if meta.LinkTarget != nil && linkMatchesAt(cleanPath, actualTarget, *meta.LinkTarget) {
					removeBroken = append(removeBroken, BrokenSymlink{
						Path:       cleanPath,
						LinkTarget: actualTarget,
						Owned:      "true",
						Obsolete:   "true",
					})
					seenRemove[canonicalOwnershipKey(cleanPath)] = true
				} else {
					recorded := ""
					if meta.LinkTarget != nil {
						recorded = *meta.LinkTarget
					}
					driftedManaged = append(driftedManaged, SymlinkSpec{
						Path:           cleanPath,
						LinkTarget:     recorded,
						Harness:        meta.Harness,
						Kind:           meta.Kind,
						PreviousTarget: actualTarget,
					})
				}
			} else if pathExistsNoFollow(cleanPath) {
				recorded := ""
				if meta.LinkTarget != nil {
					recorded = *meta.LinkTarget
				}
				driftedManaged = append(driftedManaged, SymlinkSpec{
					Path:       cleanPath,
					LinkTarget: recorded,
					Harness:    meta.Harness,
					Kind:       meta.Kind,
				})
			}

		case meta.Kind == "asset" && filepath.Base(cleanPath) == "scripts":
			if isSymlink(cleanPath) {
				actualTarget, err := os.Readlink(cleanPath)
				if err != nil {
					continue
				}
				if meta.LinkTarget == nil || linkMatchesAt(cleanPath, actualTarget, *meta.LinkTarget) {
					removeBroken = append(removeBroken, BrokenSymlink{
						Path:       cleanPath,
						LinkTarget: actualTarget,
						Owned:      "true",
						Obsolete:   "true",
					})
					seenRemove[canonicalOwnershipKey(cleanPath)] = true
				} else {
					driftedManaged = append(driftedManaged, SymlinkSpec{
						Path:           cleanPath,
						LinkTarget:     *meta.LinkTarget,
						Harness:        meta.Harness,
						Kind:           meta.Kind,
						PreviousTarget: actualTarget,
					})
				}
			} else if pathExistsNoFollow(cleanPath) {
				recorded := ""
				if meta.LinkTarget != nil {
					recorded = *meta.LinkTarget
				}
				driftedManaged = append(driftedManaged, SymlinkSpec{
					Path:       cleanPath,
					LinkTarget: recorded,
					Harness:    meta.Harness,
					Kind:       meta.Kind,
				})
			}

		case meta.Kind == "skill":
			if isSymlink(cleanPath) {
				actualTarget, err := os.Readlink(cleanPath)
				if err != nil {
					continue
				}
				if meta.LinkTarget == nil || linkMatchesAt(cleanPath, actualTarget, *meta.LinkTarget) {
					removeBroken = append(removeBroken, BrokenSymlink{
						Path:       cleanPath,
						LinkTarget: actualTarget,
						Owned:      "true",
						Obsolete:   "true",
					})
					seenRemove[canonicalOwnershipKey(cleanPath)] = true
				} else {
					driftedManaged = append(driftedManaged, SymlinkSpec{
						Path:           cleanPath,
						LinkTarget:     *meta.LinkTarget,
						Harness:        meta.Harness,
						Kind:           meta.Kind,
						PreviousTarget: actualTarget,
					})
				}
			}
		}
	}

	if !binOwned && pathExistsNoFollow(binLinkPath) {
		preexistingUnmanaged = append(preexistingUnmanaged, binLinkPath)
	}

	if opts.InstallSafetyHooks {
		hookWrites, err := planSafetyHooks(opts.Home, harnesses, bundle.FS)
		if err != nil {
			return nil, err
		}
		rulePlan.Writes = append(rulePlan.Writes, hookWrites...)
	}

	optInHooks := []OptInHook{}
	if opts.InstallSafetyHooks {
		for _, h := range harnesses {
			if _, ok := HookSnippetRelpath(h, runtime.GOOS); !ok {
				optInHooks = append(optInHooks, OptInHook{
					Harness: h,
					Note:    "No safety hook available for this harness (core-only support); no hook is installed.",
				})
			}
		}
	}
	if opts.WithHooks {
		currentLink := filepath.Join(assetsRoot, "current")
		for _, h := range harnesses {
			rel, ok := HookSnippetRelpath(h, runtime.GOOS)
			if !ok {
				if !opts.InstallSafetyHooks {
					optInHooks = append(optInHooks, OptInHook{
						Harness: h,
						Note:    "No safety hook available for this harness (core-only support); no hook is installed.",
					})
				}
				continue
			}
			if _, err := fs.Stat(bundle.FS, rel); err == nil {
				optInHooks = append(optInHooks, OptInHook{
					Harness:     h,
					SnippetPath: filepath.Join(currentLink, filepath.FromSlash(rel)),
					Note:        "Review and merge into your harness config explicitly; installer does not rewrite MCP or plugin settings.",
				})
			}
		}
	}

	return &InstallPlan{
		Harnesses:                 harnesses,
		ReleaseID:                 releaseID,
		ReleaseVersion:            releaseVersion,
		ReleaseDigest:             releaseDigest,
		ReleaseDir:                releaseDir,
		OwnershipPath:             ownPath,
		Writes:                    rulePlan.Writes,
		CreateSymlinks:            createSymlinks,
		UpdateSymlinks:            updateSymlinks,
		AlreadyLinkedCount:        alreadyLinked,
		PreexistingUnmanagedLinks: preexistingUnmanaged,
		DriftedManagedLinks:       driftedManaged,
		Collisions:                collisions,
		RemoveBrokenSymlinks:      removeBroken,
		ManagedBrokenSymlinks:     managedBroken,
		ForeignBrokenSymlinks:     rulePlan.ForeignBrokenSymlinks,
		OptInHooks:                optInHooks,
	}, nil
}

// PlanMigrate computes a migration preview and deterministic review token. Read-only.
func PlanMigrate(opts PlanOptions) (*InstallPlan, error) {
	return planMigrateInternal(opts, true)
}

func planMigrateInternal(opts PlanOptions, allowNewer bool) (*InstallPlan, error) {
	plan, err := planInstallInternal(opts, allowNewer)
	if err != nil {
		return nil, err
	}
	bundle := resolveAssetBundle(opts)
	desiredList := desiredStoreSymlinks(opts.Home, plan.Harnesses, bundle, plan.ReleaseID)
	desiredByPath := make(map[string]SymlinkSpec, len(desiredList))
	for _, item := range desiredList {
		desiredByPath[filepath.ToSlash(item.Path)] = item
	}

	ownership, err := LoadOwnershipManifest(plan.OwnershipPath, "", allowNewer)
	if err != nil {
		return nil, err
	}

	for _, item := range desiredList {
		_, owned := ownership.symlinkMeta(item.Path)
		if item.Kind == "skill" && !owned && isSymlink(item.Path) {
			if lt, err := os.Readlink(item.Path); err == nil && linkMatchesAt(item.Path, lt, item.LinkTarget) {
				plan.Collisions = append(plan.Collisions, Collision{
					Path:   item.Path,
					Reason: "existing non-owned symlink",
				})
			}
		}
	}

	migrations := []MigrationItem{}
	reviewed := []map[string]any{}

	for _, collision := range plan.Collisions {
		p := collision.Path
		item := desiredByPath[filepath.ToSlash(p)]
		result := MigrationItem{
			Path:        p,
			Type:        "unknown",
			Action:      "refuse",
			Equivalence: "unknown",
			Reason:      collision.Reason,
		}
		state := map[string]any{
			"path":   p,
			"source": item.LinkTarget,
			"kind":   item.Kind,
		}
		if item.Kind != "skill" {
			result.Reason = "outside migration scope"
		} else {
			skillName := filepath.Base(p)
			if err := checkMigrationAncestors(p, opts.Home); err != nil {
				result.Reason = err.Error()
			} else if info, err := os.Lstat(p); err != nil {
				result.Reason = err.Error()
			} else {
				state["mode"] = int(unixModeFromFS(info.Mode()))
				switch {
				case isLinkInfo(info):
					link, err := os.Readlink(p)
					if err != nil {
						result.Reason = err.Error()
					} else {
						state["type"] = "symlink"
						state["link"] = link
						if filepath.IsAbs(link) {
							result.Type = "absolute-symlink"
						} else {
							result.Type = "relative-symlink"
						}
						result.Action = "replace"
						if resolved, err1 := resolveOwnedLink(p); err1 == nil {
							if srcResolved, err2 := filepath.EvalSymlinks(item.LinkTarget); err2 == nil && samePath(resolved, srcResolved) {
								result.Equivalence = "equivalent"
							} else if isRealDir(resolved) {
								if before, errA := migrationSnapshot(resolved); errA == nil {
									if source, errB := embeddedSkillSnapshot(bundle.FS, skillName); errB == nil {
										if snapshotsEqual(before, source) {
											result.Equivalence = "equivalent"
										} else {
											result.Equivalence = "different"
										}
									}
								}
							} else {
								result.Equivalence = "different"
							}
						}
					}
				case info.IsDir():
					result.Type = "directory"
					before, err1 := migrationSnapshot(p)
					if err1 != nil {
						result.Reason = err1.Error()
					} else {
						source, err2 := embeddedSkillSnapshot(bundle.FS, skillName)
						if err2 != nil {
							result.Reason = err2.Error()
						} else {
							state["type"] = "directory"
							state["entries"] = before
							state["source_entries"] = source
							if snapshotsEqual(before, source) {
								result.Equivalence = "equivalent"
							} else {
								result.Equivalence = "different"
							}
							result.Action = "replace"
						}
					}
				case info.Mode().IsRegular():
					state["type"] = "file"
					result.Type = "file"
					result.Reason = "regular files are unsupported"
				default:
					state["type"] = "unsupported"
					result.Reason = "unsupported file type"
				}
			}
		}
		migrations = append(migrations, result)
		reviewed = append(reviewed, state)
	}

	plan.Migrations = &migrations

	payload := map[string]any{
		"harnesses":  plan.Harnesses,
		"release_id": plan.ReleaseID,
		"collisions": reviewed,
	}
	rawJSON, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	canonical, err := pycompat.CanonicalJSON(rawJSON)
	if err != nil {
		return nil, err
	}
	plan.ReviewToken = sha256Bytes(canonical)
	return plan, nil
}

type ApplyOptions struct {
	PlanOptions
	BackupRoot  string
	Migrate     bool
	ReviewToken string
}

func manifestVersionInt(v any) int {
	switch n := v.(type) {
	case int:
		return n
	case int64:
		return int(n)
	case float64:
		return int(n)
	case json.Number:
		if i, err := n.Int64(); err == nil {
			return int(i)
		}
		if f, err := n.Float64(); err == nil {
			return int(f)
		}
	}
	return 0
}

type ApplyResult struct {
	Timestamp                 *string         `json:"timestamp"`
	ManifestPath              *string         `json:"manifest_path"`
	ReleaseID                 string          `json:"release_id,omitempty"`
	ReleaseDir                string          `json:"release_dir,omitempty"`
	AppliedFiles              int             `json:"applied_files"`
	CreatedSymlinks           int             `json:"created_symlinks"`
	UpdatedSymlinks           int             `json:"updated_symlinks"`
	RemovedSymlinks           int             `json:"removed_symlinks"`
	PreexistingUnmanagedLinks []string        `json:"preexisting_unmanaged_links"`
	DriftedManagedLinks       []SymlinkSpec   `json:"drifted_managed_links"`
	ForeignBrokenSymlinks     []BrokenSymlink `json:"foreign_broken_symlinks"`
	OptInHooks                []OptInHook     `json:"opt_in_hooks"`
	MigratedSkills            int             `json:"migrated_skills"`
	RetainedMigrationDirs     []string        `json:"retained_migration_directories,omitempty"`
}

// collisionError renders blocked targets readably (grouped by directory
// when there are many) and tells the user the exact commands to run
// themselves. It never changes anything on disk.
func collisionError(blocked []Collision, opts ApplyOptions, ownPath string) error {
	flags := installFlagSuffix(opts, ownPath)
	var b strings.Builder
	fmt.Fprintf(&b, "Refusing install due to non-owned target collisions: %d target(s) already exist and are not owned by Engentic. Nothing was changed.\n\nBlocked targets:\n", len(blocked))
	b.WriteString(blockedTargetsTable(blocked))
	b.WriteByte('\n')
	if opts.Migrate {
		b.WriteString("What to do next (run these yourself, in order):\n")
		b.WriteString("  1. For each target above, move the existing target manually to a safe location.\n     Migration cannot replace these targets; the preview already showed why.\n")
		fmt.Fprintf(&b, "  2. Preview again (moving targets changes the reviewed state, so any earlier token is stale):\n       engentic install --migrate --dry-run%s\n", flags)
		fmt.Fprintf(&b, "  3. Apply the new preview for any targets it marks \"replace\":\n       engentic install --migrate --apply --review-token <TOKEN from step 2>%s\n", flags)
		fmt.Fprintf(&b, "  4. If the new preview marks nothing \"replace\", re-run the normal install:\n       engentic install --apply%s\n", flags)
	} else {
		fmt.Fprintf(&b, "What to do next (run these yourself, in order):\n")
		fmt.Fprintf(&b, "  1. Preview which collisions migration can replace (changes nothing):\n       engentic install --migrate --dry-run%s\n", flags)
		b.WriteString("  2. For each target the preview marks \"refuse\", move the existing target manually to a safe location.\n     Migration cannot replace regular files or non-skill targets (such as a binary link).\n")
		fmt.Fprintf(&b, "  3. If any target is marked \"replace\", preview once more if step 2 moved anything (the review token covers the collision state), then apply that preview:\n       engentic install --migrate --apply --review-token <TOKEN from the latest preview>%s\n", flags)
		fmt.Fprintf(&b, "  4. If every target was \"refuse\", re-run the normal install:\n       engentic install --apply%s\n", flags)
	}
	return errors.New(strings.TrimRight(b.String(), "\n"))
}

// blockedTargetsTable renders blocked targets as aligned columns via
// text/tabwriter: full paths for a few targets, or locations with grouped
// target names when there are many. Cell values are sanitized first
// because tabwriter treats tab/newline as structure.
func blockedTargetsTable(blocked []Collision) string {
	var b strings.Builder
	w := tabtext.NewWriter(&b)
	if len(blocked) <= 5 {
		fmt.Fprintln(w, "  TARGET\tSTATE")
		for _, c := range blocked {
			fmt.Fprintf(w, "  %s\t%s\n", tabtext.Cell(c.Path), tabtext.Cell(c.Reason))
		}
		_ = w.Flush() // strings.Builder writes cannot fail
		return b.String()
	}
	type group struct {
		dir, reason string
		names       []string
	}
	var groups []*group
	byKey := map[string]*group{}
	for _, c := range blocked {
		reason := c.Reason
		if strings.HasPrefix(reason, "existing non-owned symlink") {
			reason = "existing non-owned symlink"
		}
		dir := filepath.Dir(c.Path)
		key := dir + "\x00" + reason
		g := byKey[key]
		if g == nil {
			g = &group{dir: dir, reason: reason}
			byKey[key] = g
			groups = append(groups, g)
		}
		g.names = append(g.names, filepath.Base(c.Path))
	}
	fmt.Fprintln(w, "  LOCATION\tTARGETS\tSTATE")
	for _, g := range groups {
		fmt.Fprintf(w, "  %s/\t%s\t%s\n", tabtext.Cell(filepath.ToSlash(g.dir)), tabtext.Cell(strings.Join(g.names, ", ")), tabtext.Cell(g.reason))
	}
	_ = w.Flush() // strings.Builder writes cannot fail
	return b.String()
}

// installFlagSuffix reproduces the --home, --only, and --ownership-file
// flags of the failed invocation so the suggested commands can be pasted as-is.
func installFlagSuffix(opts ApplyOptions, ownPath string) string {
	var b strings.Builder
	if home := filepath.Clean(opts.Home); home != "" && home != "." {
		if userHome, err := os.UserHomeDir(); err != nil || filepath.Clean(userHome) != home {
			b.WriteString(flagArg("home", home))
		}
	}
	for _, only := range opts.Only {
		b.WriteString(flagArg("only", only))
	}
	if ownPath != "" && ownPath != DefaultOwnershipPath(opts.Home) {
		b.WriteString(flagArg("ownership-file", ownPath))
	}
	return b.String()
}

// flagArg renders one reproduced flag. A dash-leading value must use the
// attached --name=value form: the CLI parser rejects a following token
// starting with '-' as a missing value (e.g. `--home -foo`), even though
// the original `--home=-foo` invocation was accepted.
func flagArg(name, value string) string {
	if strings.HasPrefix(value, "-") {
		return " --" + name + "=" + shellQuoteForError(value)
	}
	return " --" + name + " " + shellQuoteForError(value)
}

func shellQuoteForError(s string) string {
	return quoteShellValue(s, usePowerShellQuoting(runtime.GOOS, os.Getenv("MSYSTEM"), os.Getenv("SHELL")))
}

// usePowerShellQuoting reports whether apostrophes must be escaped the
// PowerShell way. No single escaping serves both PowerShell and POSIX
// shells (verified: the POSIX escaped-apostrophe form is a PowerShell
// ParserError, and the double-quoted-apostrophe form
// splits into three argv tokens for PowerShell native-command calls), so
// Windows defaults to PowerShell unless the environment shows a POSIX
// shell (Git Bash/MSYS sets MSYSTEM and SHELL).
func usePowerShellQuoting(goos, msystem, shell string) bool {
	if goos != "windows" || msystem != "" {
		return false
	}
	shell = strings.ToLower(strings.ReplaceAll(shell, "\\", "/"))
	if fields := strings.Fields(shell); len(fields) > 0 {
		shell = fields[0]
	} else {
		shell = ""
	}
	if i := strings.LastIndex(shell, "/"); i >= 0 {
		shell = shell[i+1:]
	}
	switch strings.TrimSuffix(shell, ".exe") {
	case "bash", "zsh", "fish", "sh":
		return false
	}
	return true
}

func quoteShellValue(s string, powershell bool) string {
	if s == "" {
		return "''"
	}
	needsQuote := strings.ContainsAny(s, " \t\n\v\f\r'\"$`\\!#&|;<>(){}[]*?~")
	if !needsQuote {
		// zsh expands a leading =, %, or ^ in an unquoted word.
		switch s[0] {
		case '=', '%', '^':
			needsQuote = true
		}
	}
	if !needsQuote {
		return s
	}
	// Single quotes disable expansion. PowerShell escapes an apostrophe
	// by doubling it; POSIX shells close, escape, and reopen ('\'').
	if powershell {
		return "'" + strings.ReplaceAll(s, "'", "''") + "'"
	}
	return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'"
}

func ApplyInstall(opts ApplyOptions) (*ApplyResult, error) {
	return applyInstall(opts, false)
}

// Preflight the same core targets before allowing the external provider to write.
func PreflightToklessCore(opts ApplyOptions) error {
	_, err := applyInstall(opts, true)
	return err
}

func applyInstall(opts ApplyOptions, preflightOnly bool) (*ApplyResult, error) {
	opts.Home = filepath.Clean(opts.Home)
	ownPath := opts.OwnershipPath
	if ownPath == "" {
		ownPath = DefaultOwnershipPath(opts.Home)
	} else {
		ownPath = filepath.Clean(ownPath)
	}
	opts.OwnershipPath = ownPath
	backupRoot := opts.BackupRoot
	if backupRoot == "" {
		backupRoot = filepath.Join(opts.Home, ".agents", "backups")
	} else {
		backupRoot = filepath.Clean(backupRoot)
	}

	var plan *InstallPlan
	var err error
	if opts.Migrate {
		plan, err = planMigrateInternal(opts.PlanOptions, false)
	} else {
		plan, err = planInstallInternal(opts.PlanOptions, false)
	}
	if err != nil {
		return nil, err
	}

	var blocked []Collision
	migrations := plan.migrationItems()
	if opts.Migrate {
		for _, item := range migrations {
			if item.Action != "replace" {
				blocked = append(blocked, Collision{Path: item.Path, Reason: item.Reason})
			}
		}
	} else {
		blocked = plan.Collisions
	}
	if len(blocked) > 0 {
		return nil, collisionError(blocked, opts, ownPath)
	}
	if opts.Migrate && (opts.ReviewToken == "" || opts.ReviewToken != plan.ReviewToken) {
		return nil, errors.New("Migration review token missing or changed; run --migrate --dry-run again")
	}

	bundle := resolveAssetBundle(opts.PlanOptions)
	assetsRoot := filepath.Join(opts.Home, ".agents", "engentic")
	releasesDir := filepath.Join(assetsRoot, "releases")
	releaseDir := plan.ReleaseDir

	// Preflight release store integrity before creating any backup or mutating disk.
	if pathExistsNoFollow(assetsRoot) && (isSymlink(assetsRoot) || !isRealDir(assetsRoot)) {
		return nil, fmt.Errorf("Refusing release materialization: %s is a symlink or not a directory", assetsRoot)
	}
	if pathExistsNoFollow(releasesDir) && (isSymlink(releasesDir) || !isRealDir(releasesDir)) {
		return nil, fmt.Errorf("Refusing release materialization: %s is a symlink or not a directory", releasesDir)
	}
	if pathExistsNoFollow(releaseDir) {
		if _, err := VerifyReleaseDir(releaseDir, plan.ReleaseVersion, plan.ReleaseDigest); err != nil {
			return nil, fmt.Errorf("Refusing release materialization: existing release %s differs: %w", releaseDir, err)
		}
	}

	type dirState struct {
		mode     uint32
		snapshot []MigrationSnapshotEntry
	}
	migrationDirStates := map[string]dirState{}
	migrationLinkStates := map[string]string{}

	if opts.Migrate {
		ownLoc := targetIdentity(ownPath)
		protected := []struct {
			label string
			path  string
		}{
			{"ownership manifest", ownPath},
			{"backup root", backupRoot},
			{"release store", assetsRoot},
		}
		for _, item := range migrations {
			target := targetIdentity(item.Path)
			for _, p := range protected {
				if within(target, resolveNonStrict(p.path)) {
					return nil, fmt.Errorf("Refusing migration: %s resolves inside target: %s", p.label, target)
				}
			}
			if within(target, ownLoc) {
				return nil, fmt.Errorf("Refusing migration: ownership manifest path is inside target: %s", target)
			}
			if within(resolveNonStrict(assetsRoot), target) {
				return nil, fmt.Errorf("Refusing migration: target is inside release store: %s", target)
			}
		}

		ancestorCheckPaths := []string{ownPath, filepath.Join(backupRoot, "placeholder")}
		for _, w := range plan.Writes {
			ancestorCheckPaths = append(ancestorCheckPaths, w.Target)
		}
		for _, s := range plan.CreateSymlinks {
			ancestorCheckPaths = append(ancestorCheckPaths, s.Path)
		}
		for _, s := range plan.UpdateSymlinks {
			ancestorCheckPaths = append(ancestorCheckPaths, s.Path)
		}
		for _, s := range plan.RemoveBrokenSymlinks {
			ancestorCheckPaths = append(ancestorCheckPaths, s.Path)
		}
		for _, m := range migrations {
			ancestorCheckPaths = append(ancestorCheckPaths, m.Path)
		}
		for _, p := range ancestorCheckPaths {
			if err := checkMigrationAncestors(p, opts.Home); err != nil {
				return nil, err
			}
		}

		for _, item := range migrations {
			if item.Type == "directory" {
				info, err := os.Stat(item.Path)
				if err != nil {
					return nil, err
				}
				snap, err := migrationSnapshot(item.Path)
				if err != nil {
					return nil, err
				}
				migrationDirStates[item.Path] = dirState{
					mode:     unixModeFromFS(info.Mode()),
					snapshot: snap,
				}
			} else {
				lt, err := os.Readlink(item.Path)
				if err != nil {
					return nil, err
				}
				migrationLinkStates[item.Path] = lt
			}
		}
	}

	assembled, err := AssembleRulesFromFS(bundle.FS)
	if err != nil {
		return nil, err
	}
	blockSHA := sha256Bytes([]byte(normalizeLineEndingsToLF(RenderManagedBlock(assembled))))

	type stagedWrite struct {
		harness           string
		target            string
		existed           bool
		expectedBeforeSHA *string
		afterBytes        []byte
		afterSHA          string
		safetyHook        bool
	}
	stagedWrites := make([]stagedWrite, 0, len(plan.Writes))
	for _, w := range plan.Writes {
		if w.safetyHook != nil {
			stagedWrites = append(stagedWrites, stagedWrite{
				harness: w.Harness, target: w.Target, existed: w.Exists,
				expectedBeforeSHA: w.BeforeSHA256, afterBytes: w.safetyHook,
				afterSHA: w.AfterSHA256, safetyHook: true,
			})
			continue
		}
		if err := preflightWriteTarget(w.Target, true); err != nil {
			return nil, err
		}
		if w.Error != "" {
			return nil, fmt.Errorf("Preflight failed for %s: %s", w.Target, w.Error)
		}
		var currentPtr *string
		if isRegularFileFollow(w.Target) {
			data, err := os.ReadFile(w.Target)
			if err != nil {
				return nil, err
			}
			s := string(data)
			currentPtr = &s
		}
		merged, err := MergeManagedBlock(currentPtr, assembled)
		if err != nil {
			return nil, err
		}
		mergedBytes := []byte(merged)
		stagedWrites = append(stagedWrites, stagedWrite{
			harness:           w.Harness,
			target:            w.Target,
			existed:           w.Exists,
			expectedBeforeSHA: w.BeforeSHA256,
			afterBytes:        mergedBytes,
			afterSHA:          sha256Bytes(mergedBytes),
		})
	}

	for _, sym := range append(slices.Clone(plan.CreateSymlinks), plan.UpdateSymlinks...) {
		anc := filepath.Dir(sym.Path)
		for !pathExistsFollow(anc) && anc != filepath.Dir(anc) {
			anc = filepath.Dir(anc)
		}
		if !isDirFollow(anc) || !isWritable(anc) {
			return nil, fmt.Errorf("Symlink ancestor directory is not writable: %s", anc)
		}
	}
	for _, sym := range plan.RemoveBrokenSymlinks {
		parent := filepath.Dir(sym.Path)
		if !isWritable(parent) {
			return nil, fmt.Errorf("Symlink parent directory is not writable: %s", parent)
		}
	}

	if preflightOnly {
		if err := preflightWriteTarget(ownPath, true); err != nil {
			return nil, err
		}
		return nil, preflightWriteTarget(filepath.Join(backupRoot, "placeholder"), true)
	}

	ownership, err := LoadOwnershipManifest(ownPath, "", false)
	if err != nil {
		return nil, err
	}
	desired := desiredStoreSymlinks(opts.Home, plan.Harnesses, bundle, plan.ReleaseID)
	unmanagedSet := make(map[string]bool, len(plan.PreexistingUnmanagedLinks))
	for _, p := range plan.PreexistingUnmanagedLinks {
		unmanagedSet[p] = true
	}
	var missingOwnershipLinks []SymlinkSpec
	for _, item := range desired {
		if _, owned := ownership.symlinkMeta(item.Path); !owned && !unmanagedSet[item.Path] {
			missingOwnershipLinks = append(missingOwnershipLinks, item)
		}
	}

	// Prune dead ownership entries for obsolete bin, scripts, or removed skill links already absent on disk.
	desiredSet := make(map[string]bool, len(desired))
	for _, item := range desired {
		desiredSet[filepath.Clean(item.Path)] = true
	}
	var staleOwnershipKeys []string
	for rawPath, meta := range ownership.ManagedSymlinks {
		cleanPath := filepath.Clean(rawPath)
		if desiredSet[cleanPath] {
			continue
		}
		if isKnownHarness(meta.Harness) && !slices.Contains(plan.Harnesses, meta.Harness) {
			continue
		}
		obsoleteKind := meta.Kind == "bin" ||
			(meta.Kind == "asset" && filepath.Base(cleanPath) == "scripts") ||
			meta.Kind == "skill"
		if obsoleteKind && !isSymlink(cleanPath) && !pathExistsNoFollow(cleanPath) {
			staleOwnershipKeys = append(staleOwnershipKeys, rawPath)
		}
	}
	slices.Sort(staleOwnershipKeys)

	releaseMissing := !pathExistsNoFollow(releaseDir)
	_, hasRel := ownership.releaseMeta(releaseDir)
	needsManifestUpdate := manifestVersionInt(ownership.Version) != OwnershipSchemaVersion ||
		ownership.RepoRoot != "" ||
		ownership.ReleaseID != plan.ReleaseID ||
		ownership.ReleaseVersion != plan.ReleaseVersion ||
		ownership.ReleaseDigest != plan.ReleaseDigest ||
		!hasRel

	if len(stagedWrites) == 0 &&
		len(plan.CreateSymlinks) == 0 &&
		len(plan.UpdateSymlinks) == 0 &&
		len(plan.RemoveBrokenSymlinks) == 0 &&
		len(missingOwnershipLinks) == 0 &&
		len(migrations) == 0 &&
		len(staleOwnershipKeys) == 0 &&
		!releaseMissing &&
		!needsManifestUpdate {
		return &ApplyResult{
			Timestamp:                 nil,
			ManifestPath:              nil,
			ReleaseID:                 plan.ReleaseID,
			ReleaseDir:                releaseDir,
			AppliedFiles:              0,
			CreatedSymlinks:           0,
			UpdatedSymlinks:           0,
			RemovedSymlinks:           0,
			PreexistingUnmanagedLinks: plan.PreexistingUnmanagedLinks,
			DriftedManagedLinks:       plan.DriftedManagedLinks,
			ForeignBrokenSymlinks:     plan.ForeignBrokenSymlinks,
			OptInHooks:                plan.OptInHooks,
			MigratedSkills:            0,
		}, nil
	}

	// TOCTOU verification before backup/mutation.
	if beforeTOCTOUCheckHook != nil {
		beforeTOCTOUCheckHook()
	}
	for _, item := range stagedWrites {
		if item.safetyHook {
			if err := checkMigrationAncestors(item.target, opts.Home); err != nil {
				return nil, err
			}
		}
		if err := verifyUnchangedBeforeWrite(item.target, item.existed, item.expectedBeforeSHA); err != nil {
			return nil, err
		}
	}
	for _, sym := range plan.UpdateSymlinks {
		lt, err := os.Readlink(sym.Path)
		if err != nil || !linkMatchesAt(sym.Path, lt, sym.PreviousTarget) {
			return nil, fmt.Errorf("Symlink target changed between planning and mutation: %s", sym.Path)
		}
	}
	for _, sym := range plan.CreateSymlinks {
		if pathExistsFollow(sym.Path) || isSymlink(sym.Path) {
			return nil, fmt.Errorf("Symlink path appeared between planning and mutation: %s", sym.Path)
		}
	}
	for _, sym := range plan.RemoveBrokenSymlinks {
		if sym.Obsolete == "true" {
			lt, err := os.Readlink(sym.Path)
			if err != nil || !linkMatchesAt(sym.Path, lt, sym.LinkTarget) {
				return nil, fmt.Errorf("Symlink target changed between planning and mutation: %s", sym.Path)
			}
		}
	}

	ts, bdir, filesDir, err := createBackupDir(backupRoot)
	if err != nil {
		return nil, err
	}
	op := "install"
	if opts.Migrate {
		op = "migrate"
	}
	manifest := &BackupManifest{
		Timestamp:   ts,
		Home:        opts.Home,
		Operation:   op,
		SafetyHooks: opts.InstallSafetyHooks,
		Status:      "in_progress",
		Files:       []BackupFileRecord{},
		Symlinks:    []BackupSymlinkRecord{},
		Directories: []BackupDirRecord{},
	}
	if releaseMissing {
		manifest.CreatedReleases = []string{releaseDir}
	}

	if isRegularFileFollow(ownPath) {
		ownBak := filepath.Join(filesDir, "ownership.json")
		ownMode, err := fsx.BackupFile(ownPath, ownBak)
		if err != nil {
			return nil, err
		}
		ownSHA, err := sha256File(ownBak)
		if err != nil {
			return nil, err
		}
		uMode := unixModeFromFS(ownMode)
		manifest.OwnershipBackup = &OwnershipBackupRecord{
			Target:       ownPath,
			Existed:      true,
			BackupFile:   ownBak,
			SHA256Before: ownSHA,
			ModeBefore:   &uMode,
		}
	} else {
		manifest.OwnershipBackup = &OwnershipBackupRecord{
			Target:  ownPath,
			Existed: false,
		}
	}

	for idx, item := range stagedWrites {
		afterSHA := item.afterSHA
		rec := BackupFileRecord{
			Target:      item.target,
			Harness:     item.harness,
			Existed:     item.existed,
			Applied:     false,
			SHA256After: &afterSHA,
		}
		if item.existed {
			backupFile := filepath.Join(filesDir, fmt.Sprintf("%03d_%s", idx, filepath.Base(item.target)))
			origMode, err := fsx.BackupFile(item.target, backupFile)
			if err != nil {
				return nil, err
			}
			beforeSHA, err := sha256File(backupFile)
			if err != nil {
				return nil, err
			}
			if item.expectedBeforeSHA != nil && beforeSHA != *item.expectedBeforeSHA {
				return nil, fmt.Errorf("Target changed between planning and mutation: %s", item.target)
			}
			uMode := unixModeFromFS(origMode)
			rec.BackupFile = backupFile
			rec.SHA256Before = &beforeSHA
			rec.ModeBefore = &uMode
		}
		manifest.Files = append(manifest.Files, rec)
	}

	type symRecRef struct {
		idx int
		sym SymlinkSpec
	}
	updateRefs := make([]symRecRef, 0, len(plan.UpdateSymlinks))
	for _, sym := range plan.UpdateSymlinks {
		prev := sym.PreviousTarget
		after := sym.LinkTarget
		manifest.Symlinks = append(manifest.Symlinks, BackupSymlinkRecord{
			Path:         sym.Path,
			BeforeTarget: &prev,
			AfterTarget:  &after,
			Applied:      false,
		})
		updateRefs = append(updateRefs, symRecRef{idx: len(manifest.Symlinks) - 1, sym: sym})
	}
	createRefs := make([]symRecRef, 0, len(plan.CreateSymlinks))
	for _, sym := range plan.CreateSymlinks {
		after := sym.LinkTarget
		manifest.Symlinks = append(manifest.Symlinks, BackupSymlinkRecord{
			Path:         sym.Path,
			BeforeTarget: nil,
			AfterTarget:  &after,
			Applied:      false,
		})
		createRefs = append(createRefs, symRecRef{idx: len(manifest.Symlinks) - 1, sym: sym})
	}
	type brokenRef struct {
		idx int
		sym BrokenSymlink
	}
	removeRefs := make([]brokenRef, 0, len(plan.RemoveBrokenSymlinks))
	for _, sym := range plan.RemoveBrokenSymlinks {
		prev := sym.LinkTarget
		manifest.Symlinks = append(manifest.Symlinks, BackupSymlinkRecord{
			Path:         sym.Path,
			BeforeTarget: &prev,
			AfterTarget:  nil,
			Applied:      false,
		})
		removeRefs = append(removeRefs, brokenRef{idx: len(manifest.Symlinks) - 1, sym: sym})
	}

	desiredByPath := make(map[string]SymlinkSpec, len(desired))
	for _, d := range desired {
		desiredByPath[d.Path] = d
	}
	type migrationRef struct {
		kind    string
		dirIdx  int
		symIdx  int
		desired SymlinkSpec
	}
	migrationRefs := make([]migrationRef, 0, len(migrations))
	for idx, item := range migrations {
		desiredItem := desiredByPath[item.Path]
		if err := checkMigrationAncestors(item.Path, opts.Home); err != nil {
			return nil, err
		}
		if item.Type == "directory" {
			info, err := os.Stat(item.Path)
			if err != nil {
				return nil, err
			}
			snap, err := migrationSnapshot(item.Path)
			if err != nil {
				return nil, err
			}
			prev := migrationDirStates[item.Path]
			if unixModeFromFS(info.Mode()) != prev.mode || !snapshotsEqual(snap, prev.snapshot) {
				return nil, fmt.Errorf("Migration target changed before backup: %s", item.Path)
			}
			rec, err := createPrivateBackupDirectory(item.Path, filepath.Join(bdir, fmt.Sprintf("directory-%03d", idx)))
			if err != nil {
				return nil, err
			}
			rec.AfterTarget = desiredItem.LinkTarget
			rec.StagedDirectory = filepath.Join(filepath.Dir(item.Path), ".engentic-migration-"+randomHex(16))

			info2, err := os.Stat(item.Path)
			if err != nil {
				return nil, err
			}
			snap2, err := migrationSnapshot(item.Path)
			if err != nil {
				return nil, err
			}
			if !directoryMatchesBackup(item.Path, rec) || unixModeFromFS(info2.Mode()) != prev.mode || !snapshotsEqual(snap2, prev.snapshot) {
				return nil, fmt.Errorf("Migration target changed during backup: %s", item.Path)
			}
			manifest.Directories = append(manifest.Directories, *rec)
			migrationRefs = append(migrationRefs, migrationRef{
				kind:    "directory",
				dirIdx:  len(manifest.Directories) - 1,
				symIdx:  -1,
				desired: desiredItem,
			})
		} else {
			before := migrationLinkStates[item.Path]
			lt, err := os.Readlink(item.Path)
			if err != nil || !linkMatchesAt(item.Path, lt, before) {
				return nil, fmt.Errorf("Migration target changed before backup: %s", item.Path)
			}
			after := desiredItem.LinkTarget
			manifest.Symlinks = append(manifest.Symlinks, BackupSymlinkRecord{
				Path:         item.Path,
				BeforeTarget: &before,
				AfterTarget:  &after,
				Applied:      false,
			})
			migrationRefs = append(migrationRefs, migrationRef{
				kind:    item.Type,
				dirIdx:  -1,
				symIdx:  len(manifest.Symlinks) - 1,
				desired: desiredItem,
			})
		}
	}

	manifestPath := filepath.Join(bdir, "manifest.json")
	if err := writeBackupManifest(manifestPath, manifest); err != nil {
		return nil, err
	}

	if opts.Migrate {
		checked, err := planMigrateInternal(opts.PlanOptions, false)
		if err != nil {
			return nil, err
		}
		if checked.ReviewToken != opts.ReviewToken {
			manifest.Status = "rolled_back"
			_ = writeBackupManifest(manifestPath, manifest)
			return nil, errors.New("Migration targets changed after preview; run --migrate --dry-run again")
		}
	}

	var updatedCount, createdCount, removedBroken int
	mutateErr := func() error {
		// 0. Materialize immutable embedded release directory before linking through current.
		matDir, matID, matSHA, matCreated, err := MaterializeRelease(opts.Home, bundle)
		if err != nil {
			return err
		}
		if matDir != releaseDir || matID != plan.ReleaseID || matSHA != plan.ReleaseDigest {
			return fmt.Errorf("Materialized release identity mismatch: got %s, want %s", matID, plan.ReleaseID)
		}
		if !matCreated && len(manifest.CreatedReleases) > 0 {
			manifest.CreatedReleases = nil
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}
		}

		// 0b. Create the release selector symlink (current) before any link, including
		// migration targets, points through it.
		for _, ref := range createRefs {
			if ref.sym.Kind != "release" {
				continue
			}
			srec := &manifest.Symlinks[ref.idx]
			if err := os.MkdirAll(filepath.Dir(ref.sym.Path), 0o755); err != nil {
				return err
			}
			if err := createSymlink(ref.sym.LinkTarget, ref.sym.Path); err != nil {
				return err
			}
			srec.Applied = true
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}
			ltCopy := ref.sym.LinkTarget
			ownership.ManagedSymlinks[canonicalOwnershipKey(ref.sym.Path)] = ManagedSymlinkMeta{
				Harness:    ref.sym.Harness,
				Kind:       ref.sym.Kind,
				LinkTarget: &ltCopy,
			}
			createdCount++
		}

		for _, mref := range migrationRefs {
			p := mref.desired.Path
			if err := checkMigrationAncestors(p, opts.Home); err != nil {
				return err
			}
			if mref.kind == "directory" {
				rec := &manifest.Directories[mref.dirIdx]
				if !directoryMatchesBackup(p, rec) {
					return fmt.Errorf("Migration target changed before replacement: %s", p)
				}
				if err := os.Rename(p, rec.StagedDirectory); err != nil {
					return err
				}
				if err := createSymlink(mref.desired.LinkTarget, p); err != nil {
					return err
				}
			} else {
				rec := &manifest.Symlinks[mref.symIdx]
				lt, err := os.Readlink(p)
				if err != nil || rec.BeforeTarget == nil || !linkMatchesAt(p, lt, *rec.BeforeTarget) {
					return fmt.Errorf("Migration target changed before replacement: %s", p)
				}
				if err := atomicSymlinkReplace(p, mref.desired.LinkTarget); err != nil {
					return err
				}
				rec.Applied = true
			}
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}
			ltCopy := mref.desired.LinkTarget
			ownership.ManagedSymlinks[canonicalOwnershipKey(p)] = ManagedSymlinkMeta{
				Harness:    mref.desired.Harness,
				Kind:       "skill",
				LinkTarget: &ltCopy,
			}
		}

		// 1. Write rule blocks
		for i, item := range stagedWrites {
			rec := &manifest.Files[i]
			if item.safetyHook {
				if err := checkMigrationAncestors(item.target, opts.Home); err != nil {
					return err
				}
			}
			if err := preflightWriteTarget(item.target, true); err != nil {
				return err
			}
			if err := verifyUnchangedBeforeWrite(item.target, item.existed, rec.SHA256Before); err != nil {
				return err
			}
			mode := fs.FileMode(0o600)
			if item.existed {
				if info, err := os.Lstat(item.target); err == nil && info.Mode().IsRegular() {
					mode = info.Mode() & (fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky)
				}
			}
			if err := atomicWriteBytes(item.target, item.afterBytes, mode, false); err != nil {
				return err
			}
			actualAfter, err := sha256File(item.target)
			if err != nil {
				return err
			}
			rec.Applied = true
			rec.SHA256After = &actualAfter
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}

			// Hook changes are backed up for rollback. ManagedFiles tracks rule blocks.
			if item.safetyHook {
				continue
			}
			createdByUs := !item.existed
			if prev, exists := ownership.fileMeta(item.target); exists {
				createdByUs = prev.CreatedByEngentic
			}
			ownership.ManagedFiles[canonicalOwnershipKey(item.target)] = ManagedFileMeta{
				Harness:           item.harness,
				CreatedByEngentic: createdByUs,
				BlockSHA256:       blockSHA,
				FileSHA256:        actualAfter,
			}
		}

		// 2. Update owned symlinks atomically
		for _, ref := range updateRefs {
			srec := &manifest.Symlinks[ref.idx]
			lt, err := os.Readlink(ref.sym.Path)
			if err != nil || !linkMatchesAt(ref.sym.Path, lt, ref.sym.PreviousTarget) {
				return fmt.Errorf("Symlink target changed before update: %s", ref.sym.Path)
			}
			if err := atomicSymlinkReplace(ref.sym.Path, ref.sym.LinkTarget); err != nil {
				return err
			}
			srec.Applied = true
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}
			ltCopy := ref.sym.LinkTarget
			ownership.ManagedSymlinks[canonicalOwnershipKey(ref.sym.Path)] = ManagedSymlinkMeta{
				Harness:    ref.sym.Harness,
				Kind:       ref.sym.Kind,
				LinkTarget: &ltCopy,
			}
			updatedCount++
		}

		// 3. Create remaining new symlinks
		for _, ref := range createRefs {
			if ref.sym.Kind == "release" {
				continue
			}
			srec := &manifest.Symlinks[ref.idx]
			if err := os.MkdirAll(filepath.Dir(ref.sym.Path), 0o755); err != nil {
				return err
			}
			if err := createSymlink(ref.sym.LinkTarget, ref.sym.Path); err != nil {
				return err
			}
			srec.Applied = true
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}
			ltCopy := ref.sym.LinkTarget
			ownership.ManagedSymlinks[canonicalOwnershipKey(ref.sym.Path)] = ManagedSymlinkMeta{
				Harness:    ref.sym.Harness,
				Kind:       ref.sym.Kind,
				LinkTarget: &ltCopy,
			}
			createdCount++
		}

		// 4. Prune requested managed broken symlinks and obsolete links (scripts, verified bin, removed skills)
		for _, ref := range removeRefs {
			srec := &manifest.Symlinks[ref.idx]
			p := ref.sym.Path
			if isSymlink(p) && (!pathExistsFollow(p) || ref.sym.Obsolete == "true") {
				lt, err := os.Readlink(p)
				if err != nil || !linkMatchesAt(p, lt, ref.sym.LinkTarget) {
					return fmt.Errorf("Symlink target changed before removal: %s", p)
				}
				if err := os.Remove(p); err != nil {
					return err
				}
				removedBroken++
			}
			srec.Applied = true
			delete(ownership.ManagedSymlinks, canonicalOwnershipKey(p))
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return err
			}
		}

		for _, staleKey := range staleOwnershipKeys {
			delete(ownership.ManagedSymlinks, canonicalOwnershipKey(staleKey))
		}

		for _, item := range missingOwnershipLinks {
			if isSymlink(item.Path) {
				if lt, err := os.Readlink(item.Path); err == nil && linkMatchesAt(item.Path, lt, item.LinkTarget) {
					ltCopy := item.LinkTarget
					ownership.ManagedSymlinks[canonicalOwnershipKey(item.Path)] = ManagedSymlinkMeta{
						Harness:    item.Harness,
						Kind:       item.Kind,
						LinkTarget: &ltCopy,
					}
				}
			}
		}

		ownership.Version = OwnershipSchemaVersion
		ownership.RepoRoot = ""
		ownership.ReleaseID = plan.ReleaseID
		ownership.ReleaseVersion = plan.ReleaseVersion
		ownership.ReleaseDigest = plan.ReleaseDigest
		if ownership.ManagedReleases == nil {
			ownership.ManagedReleases = map[string]ManagedReleaseMeta{}
		}
		ownership.ManagedReleases[canonicalOwnershipKey(releaseDir)] = ManagedReleaseMeta{
			Version:    plan.ReleaseVersion,
			TreeSHA256: plan.ReleaseDigest,
		}
		return SaveOwnershipManifest(ownPath, ownership)
	}()

	if mutateErr != nil {
		if opts.Migrate || opts.InstallSafetyHooks {
			operation := "Install"
			if opts.Migrate {
				operation = "Migration"
			}
			rolledBack, rbErr := Rollback(backupRoot, ts, false, true)
			if rbErr != nil {
				return nil, fmt.Errorf("%s failed: %v; rollback failed: %v; backup: %s", operation, mutateErr, rbErr, bdir)
			}
			if len(rolledBack.Skipped) > 0 {
				return nil, fmt.Errorf("%s failed: %v; left concurrently modified targets: %s; backup: %s",
					operation, mutateErr, strings.Join(rolledBack.Skipped, ", "), bdir)
			}
		}
		return nil, mutateErr
	}

	manifest.Status = "completed"
	if err := writeBackupManifest(manifestPath, manifest); err != nil {
		return nil, err
	}

	var retained []string
	for _, mref := range migrationRefs {
		if mref.kind != "directory" {
			continue
		}
		rec := &manifest.Directories[mref.dirIdx]
		staged := rec.StagedDirectory
		if directoryMatchesBackup(staged, rec) {
			if err := removeAllStaged(staged); err != nil {
				retained = append(retained, staged)
			}
		} else {
			retained = append(retained, staged)
		}
	}

	appliedFiles := 0
	for _, f := range manifest.Files {
		if f.Applied {
			appliedFiles++
		}
	}
	return &ApplyResult{
		Timestamp:                 &ts,
		ManifestPath:              &manifestPath,
		ReleaseID:                 plan.ReleaseID,
		ReleaseDir:                releaseDir,
		AppliedFiles:              appliedFiles,
		CreatedSymlinks:           createdCount,
		UpdatedSymlinks:           updatedCount,
		RemovedSymlinks:           removedBroken,
		PreexistingUnmanagedLinks: plan.PreexistingUnmanagedLinks,
		DriftedManagedLinks:       plan.DriftedManagedLinks,
		ForeignBrokenSymlinks:     plan.ForeignBrokenSymlinks,
		OptInHooks:                plan.OptInHooks,
		MigratedSkills:            len(migrationRefs),
		RetainedMigrationDirs:     retained,
	}, nil
}

func shouldIncludeSharedSymlinks(ownership *OwnershipManifest, selectedHarnesses []string, only []string) bool {
	if len(only) == 0 {
		return true
	}
	installed := map[string]bool{}
	for _, meta := range ownership.ManagedFiles {
		if isKnownHarness(meta.Harness) {
			installed[meta.Harness] = true
		}
	}
	for _, meta := range ownership.ManagedSymlinks {
		if isKnownHarness(meta.Harness) {
			installed[meta.Harness] = true
		}
	}
	for _, h := range selectedHarnesses {
		delete(installed, h)
	}
	return len(installed) == 0
}

type UninstallFileAction struct {
	Harness      string  `json:"harness"`
	Target       string  `json:"target"`
	Action       string  `json:"action"`
	Error        string  `json:"error,omitempty"`
	BeforeSHA256 string  `json:"before_sha256,omitempty"`
	AfterSHA256  *string `json:"after_sha256,omitempty"`
	BeforeBytes  int     `json:"before_bytes,omitempty"`
	AfterBytes   int     `json:"after_bytes,omitempty"`
	Diff         string  `json:"diff,omitempty"`
}

type UninstallSymlink struct {
	Path       string `json:"path"`
	LinkTarget string `json:"link_target"`
	Kind       string `json:"kind"`
}

type SkippedSymlink struct {
	Path   string `json:"path"`
	Reason string `json:"reason"`
}

type UninstallPlan struct {
	Harnesses          []string              `json:"harnesses"`
	IncludeShared      bool                  `json:"include_shared"`
	OwnershipPath      string                `json:"ownership_path"`
	FileActions        []UninstallFileAction `json:"file_actions"`
	RemoveSymlinks     []UninstallSymlink    `json:"remove_symlinks"`
	PruneStaleSymlinks []UninstallSymlink    `json:"prune_stale_symlinks"`
	SkippedSymlinks    []SkippedSymlink      `json:"skipped_symlinks"`
	RemoveReleases     []string              `json:"remove_releases,omitempty"`
	PruneStaleReleases []string              `json:"prune_stale_releases,omitempty"`
	SkippedReleases    []SkippedSymlink      `json:"skipped_releases,omitempty"`
	HookSkipped        []SafetyHookSkip      `json:"hook_skipped,omitempty"`
}

func planUninstallInternal(home string, only []string, ownershipPath string, fullDiff, allowNewer bool) (*UninstallPlan, error) {
	home = filepath.Clean(home)
	harnesses, err := NormalizeHarnesses(only)
	if err != nil {
		return nil, err
	}
	ownPath := ownershipPath
	if ownPath == "" {
		ownPath = DefaultOwnershipPath(home)
	} else {
		ownPath = filepath.Clean(ownPath)
	}
	ownership, err := LoadOwnershipManifest(ownPath, "", allowNewer)
	if err != nil {
		return nil, err
	}

	type candidate struct {
		harness string
		target  string
	}
	var candidates []candidate
	seenFiles := map[string]bool{}
	mfKeys := make([]string, 0, len(ownership.ManagedFiles))
	for k := range ownership.ManagedFiles {
		mfKeys = append(mfKeys, k)
	}
	slices.Sort(mfKeys)
	for _, rawPath := range mfKeys {
		meta, _ := ownership.fileMeta(rawPath)
		if meta.Harness != "" && !slices.Contains(harnesses, meta.Harness) {
			continue
		}
		seenFiles[canonicalOwnershipKey(rawPath)] = true
		candidates = append(candidates, candidate{harness: meta.Harness, target: rawPath})
	}
	for _, h := range harnesses {
		rel, ok := HarnessRuleRelpaths[h]
		if !ok {
			continue
		}
		t := filepath.Join(append([]string{home}, rel...)...)
		if !seenFiles[canonicalOwnershipKey(t)] && isRegularFileFollow(t) && !isSymlink(t) {
			candidates = append(candidates, candidate{harness: h, target: t})
		}
	}

	fileActions := []UninstallFileAction{}
	for _, cand := range candidates {
		t := cand.target
		if !pathExistsFollow(t) && !isSymlink(t) {
			continue
		}
		if isSymlink(t) {
			fileActions = append(fileActions, UninstallFileAction{
				Harness: cand.harness,
				Target:  t,
				Action:  "error",
				Error:   "target is a symlink",
			})
			continue
		}
		if !isRegularFileFollow(t) {
			continue
		}
		data, err := os.ReadFile(t)
		if err != nil {
			return nil, err
		}
		if !utf8.Valid(data) {
			fileActions = append(fileActions, UninstallFileAction{
				Harness: cand.harness,
				Target:  t,
				Action:  "error",
				Error:   "invalid UTF-8",
			})
			continue
		}
		current := string(data)
		remaining, hadBlock, err := StripManagedBlock(current)
		if err != nil {
			fileActions = append(fileActions, UninstallFileAction{
				Harness: cand.harness,
				Target:  t,
				Action:  "error",
				Error:   err.Error(),
			})
			continue
		}
		if !hadBlock {
			continue
		}
		meta, _ := ownership.fileMeta(t)
		deleteFile := meta.CreatedByEngentic && pyTrimSpace(remaining) == ""
		action := "strip_block"
		var afterSHA *string
		afterBytes := len([]byte(remaining))
		diffAfter := remaining
		if deleteFile {
			action = "delete"
			afterBytes = 0
			diffAfter = ""
		} else {
			s := sha256Bytes([]byte(remaining))
			afterSHA = &s
		}
		fileActions = append(fileActions, UninstallFileAction{
			Harness:      cand.harness,
			Target:       t,
			Action:       action,
			BeforeSHA256: sha256Bytes(data),
			AfterSHA256:  afterSHA,
			BeforeBytes:  len(data),
			AfterBytes:   afterBytes,
			Diff:         BuildUnifiedDiff(filepath.Base(t), current, diffAfter, fullDiff),
		})
	}

	includeShared := shouldIncludeSharedSymlinks(ownership, harnesses, only)
	removeSymlinks := []UninstallSymlink{}
	skippedSymlinks := []SkippedSymlink{}
	pruneStale := []UninstallSymlink{}

	msKeys := make([]string, 0, len(ownership.ManagedSymlinks))
	for k := range ownership.ManagedSymlinks {
		msKeys = append(msKeys, k)
	}
	slices.Sort(msKeys)
	// Shared skill targets (pi+codex -> ~/.agents/skills, GAP-2): planning
	// records one symlink per skill attributed to the first selected harness,
	// so attribution alone cannot express sharing. A skill link is removed
	// only when no harness sharing its skill dir remains installed outside
	// this uninstall. A rules-bearing harness counts as installed via its
	// managed files (its file record is deleted by its own uninstall, unlike
	// the shared symlink records); a skills-only harness counts via symlink
	// records attributed to itself.
	sharerInstalled := func(h string) bool {
		if slices.Contains(harnesses, h) {
			return false
		}
		if _, ok := HarnessRuleRelpaths[h]; ok {
			for _, meta := range ownership.ManagedFiles {
				if meta.Harness == h {
					return true
				}
			}
			return false
		}
		for _, meta := range ownership.ManagedSymlinks {
			if meta.Harness == h {
				return true
			}
		}
		return false
	}
	for _, rawPath := range msKeys {
		meta, _ := ownership.symlinkMeta(rawPath)
		if meta.Harness == "shared" && !includeShared {
			continue
		}
		attributedElsewhere := isKnownHarness(meta.Harness) && !slices.Contains(harnesses, meta.Harness)
		if meta.Kind == "skill" {
			dir := filepath.Dir(filepath.Clean(rawPath))
			sharedWith, selectedSharer := "", false
			for h, rel := range HarnessSkillDirs {
				if !samePath(filepath.Join(append([]string{home}, rel...)...), dir) {
					continue
				}
				if slices.Contains(harnesses, h) {
					selectedSharer = true
				} else if sharerInstalled(h) && sharedWith == "" {
					sharedWith = h
				}
			}
			if sharedWith != "" {
				skippedSymlinks = append(skippedSymlinks, SkippedSymlink{
					Path:   rawPath,
					Reason: fmt.Sprintf("shared skill target still used by %s", sharedWith),
				})
				continue
			}
			if selectedSharer {
				attributedElsewhere = false
			}
		}
		if attributedElsewhere {
			continue
		}
		kind := meta.Kind
		if kind == "" {
			kind = "symlink"
		}
		if !isSymlink(rawPath) {
			if !pathExistsFollow(rawPath) {
				lt := ""
				if meta.LinkTarget != nil {
					lt = *meta.LinkTarget
				}
				pruneStale = append(pruneStale, UninstallSymlink{
					Path:       rawPath,
					LinkTarget: lt,
					Kind:       kind,
				})
			} else {
				skippedSymlinks = append(skippedSymlinks, SkippedSymlink{
					Path:   rawPath,
					Reason: "path is no longer a symlink",
				})
			}
			continue
		}
		actualTarget, err := os.Readlink(rawPath)
		if err != nil {
			return nil, err
		}
		if meta.LinkTarget != nil && !linkMatchesAt(rawPath, actualTarget, *meta.LinkTarget) {
			skippedSymlinks = append(skippedSymlinks, SkippedSymlink{
				Path:   rawPath,
				Reason: fmt.Sprintf("symlink target changed ('%s' != '%s')", actualTarget, *meta.LinkTarget),
			})
			continue
		}
		removeSymlinks = append(removeSymlinks, UninstallSymlink{
			Path:       rawPath,
			LinkTarget: actualTarget,
			Kind:       kind,
		})
	}

	removeReleases := []string{}
	pruneStaleReleases := []string{}
	skippedReleases := []SkippedSymlink{}
	if includeShared && len(ownership.ManagedReleases) > 0 {
		assetsRoot := filepath.Join(home, ".agents", "engentic")
		releasesDir := filepath.Join(assetsRoot, "releases")
		unsafeParent := isSymlink(assetsRoot) || isSymlink(releasesDir)
		relKeys := make([]string, 0, len(ownership.ManagedReleases))
		for k := range ownership.ManagedReleases {
			relKeys = append(relKeys, k)
		}
		slices.Sort(relKeys)
		for _, rawDir := range relKeys {
			relDir := filepath.Clean(rawDir)
			if unsafeParent || !samePath(filepath.Dir(relDir), releasesDir) {
				skippedReleases = append(skippedReleases, SkippedSymlink{
					Path:   relDir,
					Reason: "release path outside store or through symlinked parent",
				})
				continue
			}
			// Ownership keys can use different casing from the active store path.
			relDir = filepath.Join(releasesDir, filepath.Base(relDir))
			switch {
			case isSymlink(relDir):
				skippedReleases = append(skippedReleases, SkippedSymlink{
					Path:   relDir,
					Reason: "release path is a symlink",
				})
			case isRealDir(relDir):
				removeReleases = append(removeReleases, relDir)
			case !pathExistsNoFollow(relDir):
				pruneStaleReleases = append(pruneStaleReleases, rawDir)
			default:
				skippedReleases = append(skippedReleases, SkippedSymlink{
					Path:   relDir,
					Reason: "release path is not a directory",
				})
			}
		}
	}

	// Legacy safety-hook cleanup runs before shared-asset deletion: plan it
	// first so its actions lead FileActions and share the uninstall backup.
	// Refusal-collecting mode: a symlinked or outside-home config dir must
	// not fail the whole uninstall (base behavior); it becomes a reported
	// skip while shared-asset removal carries on.
	hookPlan, err := planSafetyHookRemovalMode(home, harnesses, nil, true)
	if err != nil {
		return nil, err
	}
	hookActions := []UninstallFileAction{}
	for _, e := range hookPlan.Entries {
		// No Diff: hook files are user configs and must never be echoed.
		hookActions = append(hookActions, UninstallFileAction{
			Harness:      e.Harness,
			Target:       e.Target,
			Action:       e.Action,
			BeforeSHA256: e.BeforeSHA256,
			AfterSHA256:  e.AfterSHA256,
			BeforeBytes:  len(e.BeforeBytes),
			AfterBytes:   len(e.AfterBytes),
		})
	}
	if len(hookActions) > 0 {
		fileActions = append(hookActions, fileActions...)
	}

	return &UninstallPlan{
		Harnesses:          harnesses,
		IncludeShared:      includeShared,
		OwnershipPath:      ownPath,
		FileActions:        fileActions,
		RemoveSymlinks:     removeSymlinks,
		PruneStaleSymlinks: pruneStale,
		SkippedSymlinks:    skippedSymlinks,
		RemoveReleases:     removeReleases,
		PruneStaleReleases: pruneStaleReleases,
		SkippedReleases:    skippedReleases,
		HookSkipped:        hookPlan.Skipped,
	}, nil
}

type UninstallResult struct {
	Timestamp        *string          `json:"timestamp"`
	ManifestPath     *string          `json:"manifest_path"`
	UpdatedFiles     int              `json:"updated_files"`
	RemovedFiles     int              `json:"removed_files"`
	RemovedSymlinks  int              `json:"removed_symlinks"`
	RemovedReleases  int              `json:"removed_releases,omitempty"`
	SkippedSymlinks  []SkippedSymlink `json:"skipped_symlinks"`
	SkippedReleases  []SkippedSymlink `json:"skipped_releases,omitempty"`
	HookRemovedFiles []string         `json:"hook_removed_files,omitempty"`
	HookSkipped      []SafetyHookSkip `json:"hook_skipped,omitempty"`
}

func ApplyUninstall(home, backupRoot string, only []string, ownershipPath string) (*UninstallResult, error) {
	home = filepath.Clean(home)
	ownPath := ownershipPath
	if ownPath == "" {
		ownPath = DefaultOwnershipPath(home)
	} else {
		ownPath = filepath.Clean(ownPath)
	}
	if backupRoot == "" {
		backupRoot = filepath.Join(home, ".agents", "backups")
	} else {
		backupRoot = filepath.Clean(backupRoot)
	}

	plan, err := planUninstallInternal(home, only, ownPath, false, false)
	if err != nil {
		return nil, err
	}

	for _, act := range plan.FileActions {
		if act.Error != "" {
			return nil, fmt.Errorf("Uninstall preflight failed for %s: %s", act.Target, act.Error)
		}
		if err := preflightWriteTarget(act.Target, false); err != nil {
			return nil, err
		}
	}
	for _, sym := range plan.RemoveSymlinks {
		parent := filepath.Dir(sym.Path)
		if !isWritable(parent) {
			return nil, fmt.Errorf("Symlink parent directory is not writable: %s", parent)
		}
	}
	for _, relDir := range plan.RemoveReleases {
		parent := filepath.Dir(relDir)
		if !isWritable(parent) {
			return nil, fmt.Errorf("Release parent directory is not writable: %s", parent)
		}
	}

	ownership, err := LoadOwnershipManifest(ownPath, "", false)
	if err != nil {
		return nil, err
	}
	forgotTokless := ownership.forgetToklessHarnesses(plan.Harnesses)
	if !forgotTokless && len(plan.FileActions) == 0 && len(plan.RemoveSymlinks) == 0 && len(plan.PruneStaleSymlinks) == 0 &&
		len(plan.RemoveReleases) == 0 && len(plan.PruneStaleReleases) == 0 {
		return &UninstallResult{
			Timestamp:       nil,
			ManifestPath:    nil,
			UpdatedFiles:    0,
			RemovedFiles:    0,
			RemovedSymlinks: 0,
			RemovedReleases: 0,
			SkippedSymlinks: plan.SkippedSymlinks,
			SkippedReleases: plan.SkippedReleases,
			HookSkipped:     plan.HookSkipped,
		}, nil
	}

	ts, bdir, filesDir, err := createBackupDir(backupRoot)
	if err != nil {
		return nil, err
	}

	hasHookActions := false
	for _, act := range plan.FileActions {
		if act.Action == hookRemoveAction || act.Action == hookDeletePluginAction {
			hasHookActions = true
			break
		}
	}
	manifest := &BackupManifest{
		Timestamp:   ts,
		Home:        home,
		Operation:   "uninstall",
		SafetyHooks: hasHookActions,
		Status:      "in_progress",
		Files:       []BackupFileRecord{},
		Symlinks:    []BackupSymlinkRecord{},
		Directories: []BackupDirRecord{},
	}

	if isRegularFileFollow(ownPath) {
		ownBak := filepath.Join(filesDir, "ownership.json")
		ownMode, err := fsx.BackupFile(ownPath, ownBak)
		if err != nil {
			return nil, err
		}
		ownSHA, err := sha256File(ownBak)
		if err != nil {
			return nil, err
		}
		uMode := unixModeFromFS(ownMode)
		manifest.OwnershipBackup = &OwnershipBackupRecord{
			Target:       ownPath,
			Existed:      true,
			BackupFile:   ownBak,
			SHA256Before: ownSHA,
			ModeBefore:   &uMode,
		}
	} else {
		manifest.OwnershipBackup = &OwnershipBackupRecord{
			Target:  ownPath,
			Existed: false,
		}
	}

	for idx, act := range plan.FileActions {
		backupFile := filepath.Join(filesDir, fmt.Sprintf("%03d_%s", idx, filepath.Base(act.Target)))
		origMode, err := fsx.BackupFile(act.Target, backupFile)
		if err != nil {
			return nil, err
		}
		beforeSHA, err := sha256File(backupFile)
		if err != nil {
			return nil, err
		}
		if act.BeforeSHA256 != "" && beforeSHA != act.BeforeSHA256 {
			return nil, fmt.Errorf("Target changed between planning and mutation: %s", act.Target)
		}
		uMode := unixModeFromFS(origMode)
		manifest.Files = append(manifest.Files, BackupFileRecord{
			Target:       act.Target,
			Harness:      act.Harness,
			Existed:      true,
			Action:       act.Action,
			Applied:      false,
			BackupFile:   backupFile,
			SHA256Before: &beforeSHA,
			SHA256After:  act.AfterSHA256,
			ModeBefore:   &uMode,
		})
	}
	for _, sym := range plan.RemoveSymlinks {
		lt := sym.LinkTarget
		manifest.Symlinks = append(manifest.Symlinks, BackupSymlinkRecord{
			Path:         sym.Path,
			BeforeTarget: &lt,
			AfterTarget:  nil,
			Applied:      false,
		})
	}
	for idx, relDir := range plan.RemoveReleases {
		rec, err := createPrivateBackupDirectory(relDir, filepath.Join(bdir, fmt.Sprintf("release-%03d", idx)))
		if err != nil {
			return nil, err
		}
		rec.AfterTarget = ""
		manifest.Directories = append(manifest.Directories, *rec)
	}

	manifestPath := filepath.Join(bdir, "manifest.json")
	if err := writeBackupManifest(manifestPath, manifest); err != nil {
		return nil, err
	}

	updatedFiles := 0
	removedFiles := 0
	var hookRemovedFiles []string
	// A failed hook write auto-restores every file applied so far, like
	// install recovery, and names the backup in the error.
	hookFail := func(err error) error {
		rolledBack, rbErr := Rollback(backupRoot, ts, false, true)
		if rbErr != nil {
			return fmt.Errorf("%v; automatic rollback failed: %v; backup: %s", err, rbErr, bdir)
		}
		msg := err.Error() + "; automatic rollback restored the earlier files; backup: " + bdir
		if rolledBack != nil && len(rolledBack.Skipped) > 0 {
			msg = err.Error() + "; left concurrently modified targets: " + strings.Join(rolledBack.Skipped, ", ") + "; backup: " + bdir
		}
		return fmt.Errorf("%s", msg)
	}
	for i := range manifest.Files {
		rec := &manifest.Files[i]
		isHook := rec.Action == hookRemoveAction || rec.Action == hookDeletePluginAction
		if err := verifyUnchangedBeforeWrite(rec.Target, true, rec.SHA256Before); err != nil {
			if isHook {
				return nil, hookFail(err)
			}
			return nil, err
		}
		data, err := os.ReadFile(rec.Target)
		if err != nil {
			if isHook {
				return nil, hookFail(err)
			}
			return nil, err
		}
		if isHook {
			if rec.Action == hookDeletePluginAction {
				if err := os.Remove(rec.Target); err != nil {
					return nil, hookFail(err)
				}
				removedFiles++
			} else {
				after, changed, _, _ := removeVerifiedSafetyHooks(data, rec.Harness)
				if !changed {
					return nil, hookFail(fmt.Errorf("Hook entry changed between planning and mutation: %s", rec.Target))
				}
				mode := fs.FileMode(0o600)
				if info, err := os.Lstat(rec.Target); err == nil && info.Mode().IsRegular() {
					mode = info.Mode() & (fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky)
				}
				if err := atomicWriteBytes(rec.Target, after, mode, false); err != nil {
					return nil, hookFail(err)
				}
				afterSHA, err := sha256File(rec.Target)
				if err != nil {
					return nil, hookFail(err)
				}
				rec.SHA256After = &afterSHA
				updatedFiles++
			}
			hookRemovedFiles = append(hookRemovedFiles, rec.Target)
			rec.Applied = true
			delete(ownership.ManagedFiles, canonicalOwnershipKey(rec.Target))
			if err := writeBackupManifest(manifestPath, manifest); err != nil {
				return nil, hookFail(err)
			}
			continue
		}
		remaining, _, err := StripManagedBlock(string(data))
		if err != nil {
			return nil, err
		}
		if rec.Action == "delete" {
			if err := os.Remove(rec.Target); err != nil {
				return nil, err
			}
			removedFiles++
		} else {
			mode := fs.FileMode(0o600)
			if info, err := os.Lstat(rec.Target); err == nil && info.Mode().IsRegular() {
				mode = info.Mode() & (fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky)
			}
			if err := atomicWriteBytes(rec.Target, []byte(remaining), mode, false); err != nil {
				return nil, err
			}
			afterSHA, err := sha256File(rec.Target)
			if err != nil {
				return nil, err
			}
			rec.SHA256After = &afterSHA
			updatedFiles++
		}
		rec.Applied = true
		delete(ownership.ManagedFiles, canonicalOwnershipKey(rec.Target))
		if err := writeBackupManifest(manifestPath, manifest); err != nil {
			return nil, err
		}
	}

	removedSymlinks := 0
	for i := range manifest.Symlinks {
		sym := &manifest.Symlinks[i]
		if isSymlink(sym.Path) && sym.BeforeTarget != nil {
			if lt, err := os.Readlink(sym.Path); err == nil && linkMatchesAt(sym.Path, lt, *sym.BeforeTarget) {
				if err := os.Remove(sym.Path); err != nil {
					return nil, err
				}
			}
		}
		sym.Applied = true
		delete(ownership.ManagedSymlinks, canonicalOwnershipKey(sym.Path))
		if err := writeBackupManifest(manifestPath, manifest); err != nil {
			return nil, err
		}
		if sym.AfterTarget == nil {
			removedSymlinks++
		}
	}

	for _, stale := range plan.PruneStaleSymlinks {
		delete(ownership.ManagedSymlinks, canonicalOwnershipKey(stale.Path))
	}

	removedReleases := 0
	assetsRoot := filepath.Join(home, ".agents", "engentic")
	releasesDir := filepath.Join(assetsRoot, "releases")
	unsafeReleaseParent := isSymlink(assetsRoot) || isSymlink(releasesDir)
	skippedReleases := plan.SkippedReleases
	for _, relDir := range plan.RemoveReleases {
		if unsafeReleaseParent || filepath.Dir(relDir) != releasesDir {
			skippedReleases = append(skippedReleases, SkippedSymlink{
				Path:   relDir,
				Reason: "release parent became a symlink or moved outside the release store",
			})
			continue
		}
		if isRealDir(relDir) && !isSymlink(relDir) {
			if err := os.RemoveAll(relDir); err != nil {
				return nil, err
			}
			removedReleases++
		}
		delete(ownership.ManagedReleases, canonicalOwnershipKey(relDir))
	}
	for _, staleRel := range plan.PruneStaleReleases {
		delete(ownership.ManagedReleases, canonicalOwnershipKey(staleRel))
	}
	if plan.IncludeShared {
		if len(ownership.ManagedReleases) == 0 {
			ownership.ReleaseID = ""
			ownership.ReleaseVersion = ""
			ownership.ReleaseDigest = ""
		}
		if isRealDir(releasesDir) && !isSymlink(releasesDir) {
			_ = os.Remove(releasesDir)
		}
		if isRealDir(assetsRoot) && !isSymlink(assetsRoot) {
			_ = os.Remove(assetsRoot)
		}
	}

	if isRegularFileFollow(ownPath) || len(ownership.ManagedFiles) > 0 || len(ownership.ManagedSymlinks) > 0 || len(ownership.ManagedReleases) > 0 {
		if err := SaveOwnershipManifest(ownPath, ownership); err != nil {
			return nil, err
		}
	}

	manifest.Status = "completed"
	if err := writeBackupManifest(manifestPath, manifest); err != nil {
		return nil, err
	}

	return &UninstallResult{
		Timestamp:        &ts,
		ManifestPath:     &manifestPath,
		UpdatedFiles:     updatedFiles,
		RemovedFiles:     removedFiles,
		RemovedSymlinks:  removedSymlinks,
		RemovedReleases:  removedReleases,
		SkippedSymlinks:  plan.SkippedSymlinks,
		SkippedReleases:  skippedReleases,
		HookRemovedFiles: hookRemovedFiles,
		HookSkipped:      plan.HookSkipped,
	}, nil
}

type RollbackResult struct {
	Timestamp              string   `json:"timestamp"`
	RestoredFiles          int      `json:"restored_files"`
	RestoredDirectories    int      `json:"restored_directories"`
	RestoredSymlinks       int      `json:"restored_symlinks"`
	RemovedCreatedSymlinks int      `json:"removed_created_symlinks"`
	Skipped                []string `json:"skipped,omitempty"`
}

func Rollback(backupRoot, timestamp string, force, recoverMode bool) (*RollbackResult, error) {
	var skipped []string
	manifestPath := filepath.Join(backupRoot, timestamp, "manifest.json")
	if !isRegularFileFollow(manifestPath) {
		return nil, fmt.Errorf("Backup manifest not found: %s", manifestPath)
	}
	rawBytes, err := os.ReadFile(manifestPath)
	if err != nil {
		return nil, err
	}
	var rawMap map[string]any
	dec := json.NewDecoder(bytes.NewReader(rawBytes))
	dec.UseNumber()
	if err := dec.Decode(&rawMap); err != nil {
		return nil, err
	}
	var manifest BackupManifest
	if err := json.Unmarshal(rawBytes, &manifest); err != nil {
		return nil, err
	}

	opLabel := manifest.Operation
	if opLabel == "" {
		opLabel = "sync"
	}
	completed := manifest.Status == "completed"
	if manifest.Status == "rolled_back" {
		return nil, fmt.Errorf("Backup '%s' was already rolled back", timestamp)
	}

	normalizedSymlinks, err := NormalizeManifestSymlinks(rawMap)
	if err != nil {
		return nil, err
	}

	targetTS := manifest.Timestamp
	if targetTS == "" {
		targetTS = timestamp
	}
	targetKey := ParseBackupTimestamp(targetTS)
	targetHome := manifest.Home

	if (opLabel == "migrate" || manifest.SafetyHooks) && targetHome != "" {
		homeClean := filepath.Clean(targetHome)
		var paths []string
		for _, rec := range manifest.Files {
			paths = append(paths, rec.Target)
		}
		for _, rec := range manifest.Directories {
			paths = append(paths, rec.Target)
		}
		for _, rec := range normalizedSymlinks {
			paths = append(paths, rec.Path)
		}
		if manifest.OwnershipBackup != nil && manifest.OwnershipBackup.Target != "" {
			paths = append(paths, manifest.OwnershipBackup.Target)
		}
		for _, raw := range paths {
			parent := filepath.Dir(filepath.Clean(raw))
			for {
				if isSymlink(parent) {
					return nil, fmt.Errorf("Refusing rollback through symlinked ancestor: %s", parent)
				}
				next := filepath.Dir(parent)
				if parent == homeClean || parent == next {
					break
				}
				parent = next
			}
		}
	}

	// Enforce reverse-chronological rollback.
	type pendingEntry struct {
		key  TimestampKey
		name string
	}
	var newerPending []pendingEntry
	if isDirFollow(backupRoot) {
		entries, err := os.ReadDir(backupRoot)
		if err != nil {
			return nil, err
		}
		for _, entry := range entries {
			if !entry.IsDir() || entry.Name() == timestamp {
				continue
			}
			otherPath := filepath.Join(backupRoot, entry.Name(), "manifest.json")
			if !isRegularFileFollow(otherPath) {
				continue
			}
			otherBytes, err := os.ReadFile(otherPath)
			if err != nil {
				return nil, err
			}
			var other struct {
				Timestamp string `json:"timestamp"`
				Home      string `json:"home"`
				Status    string `json:"status"`
			}
			if err := json.Unmarshal(otherBytes, &other); err != nil {
				return nil, err
			}
			if other.Status == "rolled_back" {
				continue
			}
			if targetHome != "" && other.Home != "" && filepath.Clean(other.Home) != filepath.Clean(targetHome) {
				continue
			}
			otherTS := other.Timestamp
			if otherTS == "" {
				otherTS = entry.Name()
			}
			otherKey := ParseBackupTimestamp(otherTS)
			if otherKey.GreaterThan(targetKey) {
				newerPending = append(newerPending, pendingEntry{key: otherKey, name: entry.Name()})
			}
		}
	}
	if len(newerPending) > 0 {
		sort.Slice(newerPending, func(i, j int) bool {
			return newerPending[i].key.GreaterThan(newerPending[j].key)
		})
		names := make([]string, len(newerPending))
		for i, p := range newerPending {
			names[i] = p.name
		}
		return nil, fmt.Errorf(
			"Refusing out-of-order rollback of '%s': newer backup(s) must be rolled back first in reverse-chronological order (%s)",
			timestamp, strings.Join(names, ", "),
		)
	}

	// Preflight ownership backup integrity & newer-manifest version check.
	if manifest.OwnershipBackup != nil && manifest.OwnershipBackup.Target != "" {
		ownershipPaths := []string{manifest.OwnershipBackup.Target}
		if manifest.OwnershipBackup.Existed {
			bf := manifest.OwnershipBackup.BackupFile
			if !isRegularFileFollow(bf) {
				return nil, fmt.Errorf("Backup checksum mismatch for ownership backup %s", bf)
			}
			sha, err := sha256File(bf)
			if err != nil || sha != manifest.OwnershipBackup.SHA256Before {
				return nil, fmt.Errorf("Backup checksum mismatch for ownership backup %s", bf)
			}
			ownershipPaths = append(ownershipPaths, bf)
		}
		for _, p := range ownershipPaths {
			_, err := LoadOwnershipManifest(p, "", false)
			if err != nil {
				var newerErr *NewerOwnershipManifestError
				if errors.As(err, &newerErr) {
					return nil, err
				}
				// Rollback also repairs malformed ownership manifests.
			}
		}
	}

	// Preflight directories.
	var dirsToRestore []*BackupDirRecord
	for i := range manifest.Directories {
		rec := &manifest.Directories[i]
		if !isRealDir(rec.BackupDir) {
			return nil, fmt.Errorf("Directory backup missing: %s", rec.BackupDir)
		}
		for _, item := range rec.Entries {
			parts, err := validateRelativeBackupPath(item.Path)
			if err != nil {
				return nil, err
			}
			parent := rec.BackupDir
			for _, part := range parts[:len(parts)-1] {
				parent = filepath.Join(parent, part)
				if !isRealDir(parent) {
					return nil, fmt.Errorf("Invalid backup directory: %s", parent)
				}
			}
			p := filepath.Join(rec.BackupDir, filepath.FromSlash(item.Path))
			switch item.Type {
			case "file":
				if isSymlink(p) || !isRegularFileFollow(p) {
					return nil, fmt.Errorf("Backup checksum mismatch for %s", p)
				}
				sha, err := sha256File(p)
				if err != nil || sha != item.SHA256 {
					return nil, fmt.Errorf("Backup checksum mismatch for %s", p)
				}
			case "directory":
				if !isRealDir(p) {
					return nil, fmt.Errorf("Invalid backup directory: %s", p)
				}
			case "symlink":
				lt, err := os.Readlink(p)
				if err != nil || !linkMatchesAt(item.Path, lt, item.LinkTarget) {
					return nil, fmt.Errorf("Invalid backup symlink: %s", p)
				}
			default:
				return nil, fmt.Errorf("Invalid backup entry type: %s", item.Type)
			}
		}
		if directoryMatchesBackup(rec.Target, rec) {
			continue
		}
		if isSymlink(rec.Target) && rec.AfterTarget != "" {
			if lt, err := os.Readlink(rec.Target); err == nil && linkMatchesAt(rec.Target, lt, rec.AfterTarget) {
				dirsToRestore = append(dirsToRestore, rec)
				continue
			}
		}
		if !pathExistsFollow(rec.Target) && !isSymlink(rec.Target) && (rec.AfterTarget == "" || !completed) {
			dirsToRestore = append(dirsToRestore, rec)
			continue
		}
		if force {
			dirsToRestore = append(dirsToRestore, rec)
			continue
		}
		if recoverMode {
			skipped = append(skipped, rec.Target)
			continue
		}
		return nil, fmt.Errorf("Refusing rollback: %s was modified after %s (pass --force to overwrite)", rec.Target, opLabel)
	}

	// Preflight files.
	var filesToRestore []*BackupFileRecord
	for i := range manifest.Files {
		rec := &manifest.Files[i]
		target := rec.Target
		if rec.Existed {
			bf := rec.BackupFile
			if !isRegularFileFollow(bf) {
				return nil, fmt.Errorf("Backup checksum mismatch for %s", bf)
			}
			sha, err := sha256File(bf)
			if err != nil || rec.SHA256Before == nil || sha != *rec.SHA256Before {
				return nil, fmt.Errorf("Backup checksum mismatch for %s", bf)
			}
			if isRegularFileFollow(target) && !isSymlink(target) {
				curSHA, err := sha256File(target)
				if err != nil {
					return nil, err
				}
				if curSHA == *rec.SHA256Before {
					continue
				}
				if (rec.SHA256After != nil && curSHA == *rec.SHA256After) || force {
					filesToRestore = append(filesToRestore, rec)
					continue
				}
				if recoverMode {
					skipped = append(skipped, target)
					continue
				}
				return nil, fmt.Errorf("Refusing rollback: %s was modified after %s (pass --force to overwrite)", target, opLabel)
			}
			if !pathExistsFollow(target) && !isSymlink(target) && rec.SHA256After == nil {
				filesToRestore = append(filesToRestore, rec)
				continue
			}
			if force && !isRealDir(target) {
				filesToRestore = append(filesToRestore, rec)
				continue
			}
			if recoverMode {
				skipped = append(skipped, target)
				continue
			}
			return nil, fmt.Errorf("Refusing rollback: %s was removed or replaced after %s (pass --force to overwrite)", target, opLabel)
		} else {
			if !pathExistsFollow(target) && !isSymlink(target) {
				continue
			}
			if isRegularFileFollow(target) && !isSymlink(target) {
				curSHA, err := sha256File(target)
				if err != nil {
					return nil, err
				}
				if (rec.SHA256After != nil && curSHA == *rec.SHA256After) || force {
					filesToRestore = append(filesToRestore, rec)
					continue
				}
			}
			if force && !isRealDir(target) {
				filesToRestore = append(filesToRestore, rec)
				continue
			}
			if recoverMode {
				skipped = append(skipped, target)
				continue
			}
			return nil, fmt.Errorf("Refusing rollback: %s was modified after %s (pass --force to overwrite)", target, opLabel)
		}
	}

	// Preflight symlinks.
	type symAction struct {
		rec    BackupSymlinkRecord
		action string
	}
	var symlinkActions []symAction
	for _, sym := range normalizedSymlinks {
		p := sym.Path
		isSym := isSymlink(p)
		absent := !isSym && !pathExistsFollow(p)
		var curTarget string
		if isSym {
			curTarget, _ = os.Readlink(p)
		}
		realDir := isRealDir(p)

		switch {
		case sym.BeforeTarget == nil && sym.AfterTarget != nil:
			if absent {
				continue
			}
			if isSym && linkMatchesAt(p, curTarget, *sym.AfterTarget) {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "remove"})
				continue
			}
			if force && !realDir {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "remove"})
				continue
			}
			if recoverMode {
				skipped = append(skipped, p)
				continue
			}
			return nil, fmt.Errorf("Refusing rollback: %s was modified after %s (pass --force to overwrite)", p, opLabel)
		case sym.BeforeTarget != nil && sym.AfterTarget == nil:
			if isSym && linkMatchesAt(p, curTarget, *sym.BeforeTarget) {
				continue
			}
			if absent {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "restore"})
				continue
			}
			if force && !realDir {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "restore"})
				continue
			}
			if recoverMode {
				skipped = append(skipped, p)
				continue
			}
			return nil, fmt.Errorf("Refusing rollback: %s was replaced after %s (pass --force to overwrite)", p, opLabel)
		default:
			if isSym && linkMatchesAt(p, curTarget, *sym.BeforeTarget) {
				continue
			}
			if isSym && linkMatchesAt(p, curTarget, *sym.AfterTarget) {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "restore"})
				continue
			}
			if absent && (!completed || !sym.Applied) {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "restore"})
				continue
			}
			if force && !realDir {
				symlinkActions = append(symlinkActions, symAction{rec: sym, action: "restore"})
				continue
			}
			if recoverMode {
				skipped = append(skipped, p)
				continue
			}
			return nil, fmt.Errorf("Refusing rollback: %s was modified after %s (pass --force to overwrite)", p, opLabel)
		}
	}

	// Preserve normalized symlinks in updated manifest.
	manifest.Symlinks = normalizedSymlinks
	manifest.Status = "rolling_back"
	if err := writeBackupManifest(manifestPath, &manifest); err != nil {
		return nil, err
	}

	for _, rec := range dirsToRestore {
		if err := restoreBackupDirectory(rec); err != nil {
			return nil, err
		}
	}

	restoredFiles := 0
	for _, rec := range filesToRestore {
		if rec.Existed {
			data, err := os.ReadFile(rec.BackupFile)
			if err != nil {
				return nil, err
			}
			mode := fs.FileMode(0o600)
			if rec.ModeBefore != nil {
				mode = fsModeFromUnix(*rec.ModeBefore)
			} else if info, err := os.Stat(rec.BackupFile); err == nil {
				mode = info.Mode() & (fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky)
			}
			if err := atomicWriteBytes(rec.Target, data, mode, force); err != nil {
				return nil, err
			}
			sha, err := sha256File(rec.Target)
			if err != nil || rec.SHA256Before == nil || sha != *rec.SHA256Before {
				return nil, fmt.Errorf("Post-restore checksum mismatch for %s", rec.Target)
			}
			restoredFiles++
		} else if pathExistsFollow(rec.Target) || isSymlink(rec.Target) {
			if err := os.Remove(rec.Target); err != nil {
				return nil, err
			}
			restoredFiles++
		}
	}

	restoredSymlinks := 0
	removedCreatedSymlinks := 0
	for _, act := range symlinkActions {
		p := act.rec.Path
		if act.action == "restore" {
			if err := atomicSymlinkReplace(p, *act.rec.BeforeTarget); err != nil {
				return nil, err
			}
			restoredSymlinks++
		} else if isSymlink(p) || isRegularFileFollow(p) {
			if err := os.Remove(p); err != nil {
				return nil, err
			}
			removedCreatedSymlinks++
		}
	}

	if manifest.OwnershipBackup != nil && manifest.OwnershipBackup.Target != "" {
		ownTarget := manifest.OwnershipBackup.Target
		if manifest.OwnershipBackup.Existed {
			data, err := os.ReadFile(manifest.OwnershipBackup.BackupFile)
			if err != nil {
				return nil, err
			}
			mode := fs.FileMode(0o600)
			if manifest.OwnershipBackup.ModeBefore != nil {
				mode = fsModeFromUnix(*manifest.OwnershipBackup.ModeBefore)
			} else if info, err := os.Stat(manifest.OwnershipBackup.BackupFile); err == nil {
				mode = info.Mode() & (fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky)
			}
			if err := atomicWriteBytes(ownTarget, data, mode, force); err != nil {
				return nil, err
			}
		} else if isRegularFileFollow(ownTarget) {
			if err := os.Remove(ownTarget); err != nil {
				return nil, err
			}
		}
	}

	if len(manifest.CreatedReleases) > 0 && targetHome != "" {
		assetsRoot := filepath.Join(filepath.Clean(targetHome), ".agents", "engentic")
		releasesDir := filepath.Join(assetsRoot, "releases")
		if !isSymlink(assetsRoot) && isRealDir(assetsRoot) && !isSymlink(releasesDir) && isRealDir(releasesDir) {
			for _, rawRel := range manifest.CreatedReleases {
				relDir := filepath.Clean(rawRel)
				if filepath.Dir(relDir) != releasesDir {
					continue
				}
				if !isSymlink(relDir) && isRealDir(relDir) {
					if err := os.RemoveAll(relDir); err != nil {
						return nil, err
					}
				}
			}
			_ = os.Remove(releasesDir)
			_ = os.Remove(assetsRoot)
		}
	}

	manifest.Status = "rolled_back"
	manifest.RolledBackAt = time.Now().UTC().Format("2006-01-02T15:04:05Z")
	if err := writeBackupManifest(manifestPath, &manifest); err != nil {
		return nil, err
	}

	return &RollbackResult{
		Timestamp:              timestamp,
		RestoredFiles:          restoredFiles,
		RestoredDirectories:    len(dirsToRestore),
		RestoredSymlinks:       restoredSymlinks,
		RemovedCreatedSymlinks: removedCreatedSymlinks,
		Skipped:                skipped,
	}, nil
}
