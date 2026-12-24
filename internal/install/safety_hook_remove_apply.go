package install

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/curedbylethe/Engentic/internal/fsx"
)

// HookRemoveOptions controls ApplySafetyHookRemoval.
type HookRemoveOptions struct {
	Home          string
	Only          []string
	BackupRoot    string
	OwnershipFile string // accepted for CLI parity; never mutated here
	Assets        *AssetBundle
}

// HookRemoveResult summarizes a hook-removal plan or apply.
type HookRemoveResult struct {
	DryRun       bool             `json:"dry_run"`
	ChangedFiles []string         `json:"changed_files"`
	DeletedFiles []string         `json:"deleted_files"`
	Skipped      []SafetyHookSkip `json:"skipped"`
	ManifestPath *string          `json:"manifest_path,omitempty"`
	Timestamp    *string          `json:"timestamp,omitempty"`
}

// PlanSafetyHookRemovalExport plans removal without writing anything.
func PlanSafetyHookRemovalExport(home string, only []string, assets *AssetBundle) (*SafetyHookRemovalPlan, error) {
	harnesses, err := NormalizeHarnesses(only)
	if err != nil {
		return nil, err
	}
	var assetFS = DefaultAssetBundle().FS
	if assets != nil && assets.FS != nil {
		assetFS = assets.FS
	}
	return planSafetyHookRemoval(filepath.Clean(home), harnesses, assetFS)
}

// HookRemovePlanToResult converts a plan to the public result shape.
func HookRemovePlanToResult(plan *SafetyHookRemovalPlan, dryRun bool) *HookRemoveResult {
	return hookRemovePlanToResult(plan, dryRun)
}

func hookRemovePlanToResult(plan *SafetyHookRemovalPlan, dryRun bool) *HookRemoveResult {
	res := &HookRemoveResult{DryRun: dryRun, Skipped: plan.Skipped}
	if res.Skipped == nil {
		res.Skipped = []SafetyHookSkip{}
	}
	res.ChangedFiles = []string{}
	res.DeletedFiles = []string{}
	for _, e := range plan.Entries {
		if e.Action == hookDeletePluginAction {
			res.DeletedFiles = append(res.DeletedFiles, e.Target)
		} else {
			res.ChangedFiles = append(res.ChangedFiles, e.Target)
		}
	}
	return res
}

// ApplySafetyHookRemoval applies a planned removal with the same backup,
// manifest, and atomic-write machinery uninstall uses. On a mid-apply
// failure it rolls the earlier files back automatically (like install
// recovery) and returns the result plus an error naming the backup.
func ApplySafetyHookRemoval(opts HookRemoveOptions) (*HookRemoveResult, error) {
	home := filepath.Clean(opts.Home)
	plan, err := PlanSafetyHookRemovalExport(home, opts.Only, opts.Assets)
	if err != nil {
		return nil, err
	}
	result := hookRemovePlanToResult(plan, false)
	result.ChangedFiles = []string{}
	result.DeletedFiles = []string{}
	if len(plan.Entries) == 0 {
		return result, nil
	}
	backupRoot := opts.BackupRoot
	if backupRoot == "" {
		backupRoot = filepath.Join(home, ".agents", "backups")
	} else {
		backupRoot = filepath.Clean(backupRoot)
	}
	ts, bdir, filesDir, err := createBackupDir(backupRoot)
	if err != nil {
		return nil, err
	}
	manifestPath := filepath.Join(bdir, "manifest.json")
	manifest := &BackupManifest{
		Timestamp: ts, Home: home, Operation: "hook-remove",
		SafetyHooks: true, Status: "in_progress",
		Files: []BackupFileRecord{}, Symlinks: []BackupSymlinkRecord{},
	}
	for i, entry := range plan.Entries {
		backupName := fmt.Sprintf("%03d_%s", i, filepath.Base(entry.Target))
		backupPath := filepath.Join(filesDir, backupName)
		mode, err := fsx.BackupFile(entry.Target, backupPath)
		if err != nil {
			return result, fmt.Errorf("backup %s: %w", entry.Target, err)
		}
		if got, err := sha256File(entry.Target); err != nil || got != entry.BeforeSHA256 {
			return result, fmt.Errorf("target %s changed while backing up", entry.Target)
		}
		mode32 := uint32(mode)
		before := entry.BeforeSHA256
		manifest.Files = append(manifest.Files, BackupFileRecord{
			Target: entry.Target, Harness: entry.Harness, Action: entry.Action,
			Existed: true, Applied: false, BackupFile: backupPath,
			SHA256Before: &before, SHA256After: entry.AfterSHA256, ModeBefore: &mode32,
		})
	}
	if err := writeBackupManifest(manifestPath, manifest); err != nil {
		return result, err
	}
	// The manifest exists only from here on; point the result at it.
	result.ManifestPath = &manifestPath
	result.Timestamp = &ts
	fail := func(err error) (*HookRemoveResult, error) {
		rolledBack, rbErr := Rollback(backupRoot, ts, false, true)
		if rbErr != nil {
			return result, fmt.Errorf("%v; automatic rollback failed: %v; backup: %s", err, rbErr, bdir)
		}
		if rolledBack != nil && len(rolledBack.Skipped) > 0 {
			return result, fmt.Errorf("%v; left concurrently modified targets: %s; backup: %s", err, strings.Join(rolledBack.Skipped, ", "), bdir)
		}
		return result, fmt.Errorf("%v; automatic rollback restored the earlier files; backup: %s", err, bdir)
	}
	for i := range manifest.Files {
		rec := &manifest.Files[i]
		entry := plan.Entries[i]
		if err := verifyUnchangedBeforeWrite(rec.Target, true, rec.SHA256Before); err != nil {
			return fail(err)
		}
		if entry.Action == hookDeletePluginAction {
			if err := os.Remove(rec.Target); err != nil {
				return fail(fmt.Errorf("delete plugin %s: %w", rec.Target, err))
			}
			result.DeletedFiles = append(result.DeletedFiles, rec.Target)
		} else {
			if err := atomicWriteBytes(rec.Target, entry.AfterBytes, entry.Mode, false); err != nil {
				return fail(fmt.Errorf("rewrite %s: %w", rec.Target, err))
			}
			result.ChangedFiles = append(result.ChangedFiles, rec.Target)
		}
		rec.Applied = true
		if err := writeBackupManifest(manifestPath, manifest); err != nil {
			return fail(err)
		}
	}
	manifest.Status = "completed"
	if err := writeBackupManifest(manifestPath, manifest); err != nil {
		return fail(err)
	}
	return result, nil
}
