package cmux

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"sort"
	"strings"
)

// CleanupResult reports removed and skipped worktree paths plus the remaining
// registered entry paths.
type CleanupResult struct {
	Removed      []string `json:"removed"`
	SkippedDirty []string `json:"skipped_dirty"`
	Remaining    []string `json:"remaining"`
}

// CleanupManagedWorktrees removes only registered, clean review worktrees.
// A missing directory counts as removed; dirty worktrees or failed removals
// keep the entry and land in skipped_dirty. Never passes --force.
func CleanupManagedWorktrees(repo, targetPath string, cleanupAll bool) (*CleanupResult, error) {
	if !cleanupAll && targetPath == "" {
		return nil, fmt.Errorf("Specify target_path or cleanup_all=True")
	}
	repoResolved := resolvePath(repo)
	commonDir, err := resolveGitDir(repoResolved, "--git-common-dir")
	if err != nil {
		return nil, err
	}
	releaseLock, err := acquireRegistryLock(commonDir)
	if err != nil {
		return nil, err
	}
	defer releaseLock()
	entries, err := LoadManagedWorktrees(commonDir)
	if err != nil {
		return nil, err
	}
	var order []string
	managed := map[string]RegistryEntry{}
	for _, e := range entries {
		if e.Path == "" {
			continue
		}
		key := e.Path
		if _, ok := managed[key]; !ok {
			order = append(order, key)
		}
		managed[key] = e
	}

	var candidates []string
	if targetPath != "" {
		cand := targetPath
		if _, ok := managed[cand]; !ok {
			cand = resolvePath(targetPath)
		}
		if _, ok := managed[cand]; !ok {
			return nil, fmt.Errorf("Refusing cleanup: %s is not a registered managed review worktree", targetPath)
		}
		candidates = []string{cand}
	} else {
		candidates = append([]string{}, order...)
		sort.Strings(candidates)
	}
	inCandidates := map[string]bool{}
	for _, c := range candidates {
		inCandidates[c] = true
	}

	res := &CleanupResult{Removed: []string{}, SkippedDirty: []string{}, Remaining: []string{}}
	var remainingEntries []RegistryEntry
	for _, key := range order {
		entry := managed[key]
		if !inCandidates[key] {
			remainingEntries = append(remainingEntries, entry)
			continue
		}
		if resolvePath(key) != key {
			res.SkippedDirty = append(res.SkippedDirty, key)
			remainingEntries = append(remainingEntries, entry)
			continue
		}
		if _, err := os.Stat(key); err != nil {
			if errors.Is(err, fs.ErrNotExist) {
				res.Removed = append(res.Removed, key)
			} else {
				res.SkippedDirty = append(res.SkippedDirty, key)
				remainingEntries = append(remainingEntries, entry)
			}
			continue
		}
		if stdout, _, code := runReviewCommand([]string{"git", "-C", key, "status", "--porcelain", "--ignored", "--untracked-files=all"}); code != 0 || strings.TrimSpace(stdout) != "" {
			res.SkippedDirty = append(res.SkippedDirty, key)
			remainingEntries = append(remainingEntries, entry)
			continue
		}
		if _, _, code := runReviewCommand([]string{"git", "-C", repoResolved, "worktree", "remove", key}); code != 0 {
			res.SkippedDirty = append(res.SkippedDirty, key)
			remainingEntries = append(remainingEntries, entry)
			continue
		}
		res.Removed = append(res.Removed, key)
	}
	if remainingEntries == nil {
		remainingEntries = []RegistryEntry{}
	}
	if err := SaveManagedWorktrees(commonDir, remainingEntries); err != nil {
		return nil, err
	}
	for _, e := range remainingEntries {
		res.Remaining = append(res.Remaining, e.Path)
	}
	return res, nil
}
