package cmux

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// ExecuteResult is the executed dispatch: the plan plus the post-create
// verification and the trimmed cmux stdout.
type ExecuteResult struct {
	*DispatchPlan
	VerifiedCheckout *VerifiedSurface `json:"verified_checkout"`
	Stdout           string           `json:"stdout"`
}

// runReviewCommand runs argv and returns trimmed stdout, trimmed stderr is left
// to callers; it returns stdout, stderr, and the exit code.
func runReviewCommand(argv []string) (string, string, int) {
	if len(argv) == 0 {
		return "", "", 1
	}
	cmd := exec.Command(argv[0], argv[1:]...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	code := 0
	if err := cmd.Run(); err != nil {
		if exit, ok := err.(*exec.ExitError); ok {
			code = exit.ExitCode()
		} else {
			code = 1
		}
	}
	return stdout.String(), stderr.String(), code
}

// ExecuteDispatch creates the pinned worktree (detached kind), registers it,
// verifies it, and invokes cmux. A failed cmux invocation removes the
// just-created worktree while leaving the registry consistent.
func ExecuteDispatch(opts PlanOptions) (*ExecuteResult, error) {
	plan, err := BuildDispatchPlan(opts)
	if err != nil {
		return nil, err
	}
	if _, err := exec.LookPath("cmux"); err != nil {
		return nil, fmt.Errorf("cmux binary not found on PATH")
	}

	commonDir := plan.GitCommonDir
	fullSHA := plan.ResolvedSHA
	createdWT := ""
	var verified *VerifiedSurface

	if plan.DispatchKind == "detached-worktree" {
		wt := ""
		if plan.ReviewWorktree != nil {
			wt = *plan.ReviewWorktree
		}
		if wt == "" {
			return nil, fmt.Errorf("Failed to create detached review worktree: empty worktree path")
		}
		releaseLock, err := acquireRegistryLock(commonDir)
		if err != nil {
			return nil, err
		}
		entries, err := LoadManagedWorktrees(commonDir)
		if err != nil {
			releaseLock()
			return nil, err
		}
		if err := os.MkdirAll(filepath.Dir(wt), 0755); err != nil {
			releaseLock()
			return nil, err
		}
		if _, stderr, code := runReviewCommand(plan.WorktreeCommand); code != 0 {
			releaseLock()
			return nil, fmt.Errorf("Failed to create detached review worktree: %s", strings.TrimSpace(stderr))
		}
		createdWT = wt
		entries = append(entries, RegistryEntry{
			Path:      resolvePath(wt),
			HeadSHA:   fullSHA,
			Branch:    plan.Branch,
			Issue:     plan.Issue,
			PR:        plan.PR,
			CreatedAt: time.Now().UTC().Format("2006-01-02T15:04:05Z"),
		})
		if err := SaveManagedWorktrees(commonDir, entries); err != nil {
			_, _, _ = runReviewCommand([]string{"git", "-C", resolvePath(opts.Repo), "worktree", "remove", wt})
			releaseLock()
			return nil, err
		}
		releaseLock()
		v, err := VerifyCheckoutIdentity(wt, commonDir, fullSHA)
		if err != nil {
			// Parity with the Python reference: a post-create verification
			// failure leaves the worktree and registry entry behind.
			return nil, err
		}
		verified = &v
	} else {
		v, err := VerifyCheckoutIdentity(resolvePath(opts.SurfaceCwd), commonDir, fullSHA)
		if err != nil {
			return nil, err
		}
		verified = &v
	}

	stdout, stderr, code := runReviewCommand(plan.Command)
	if code != 0 {
		if createdWT != "" {
			_, _ = CleanupManagedWorktrees(opts.Repo, createdWT, false)
		}
		return nil, fmt.Errorf("cmux dispatch failed (exit %d): %s", code, strings.TrimSpace(stderr))
	}
	return &ExecuteResult{
		DispatchPlan:     plan,
		VerifiedCheckout: verified,
		Stdout:           strings.TrimSpace(stdout),
	}, nil
}
