package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/cmux"
)

const reviewDispatchUsage = "Usage: agent-kit review dispatch [--repo PATH] [--head-sha REF] [--issue REF] [--pr REF] [--branch NAME] [--handoff FILE] [--reviewer-cmd CMD] [--worktree-root DIR] [--target-surface NAME] [--surface-cwd DIR] [--execute] [--cleanup-worktree PATH] [--cleanup-all]"

type reviewDryRunDoc struct {
	Mode string `json:"mode"`
	*cmux.DispatchPlan
}

type reviewExecutedDoc struct {
	Mode string `json:"mode"`
	*cmux.ExecuteResult
}

// normalizeHandoffPath matches Python str(pathlib.Path(...)): drop redundant
// separators and "." components and any trailing slash, but keep ".." parts.
func normalizeHandoffPath(p string) string {
	absolute := strings.HasPrefix(p, "/")
	var parts []string
	for _, comp := range strings.Split(p, "/") {
		if comp == "" || comp == "." {
			continue
		}
		parts = append(parts, comp)
	}
	if len(parts) == 0 {
		if absolute {
			return "/"
		}
		return "."
	}
	joined := strings.Join(parts, "/")
	if absolute {
		return "/" + joined
	}
	return joined
}

func runReview(args []string, stdout, stderr io.Writer) int {
	if len(args) == 0 || args[0] != "dispatch" {
		fmt.Fprintln(stderr, reviewDispatchUsage)
		return 2
	}
	flags := flag.NewFlagSet("dispatch", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	repo := flags.String("repo", ".", "")
	headSHA := flags.String("head-sha", "", "")
	issue := flags.String("issue", "", "")
	pr := flags.String("pr", "", "")
	branch := flags.String("branch", "", "")
	handoff := flags.String("handoff", "", "")
	reviewerCmd := flags.String("reviewer-cmd", "claude", "")
	worktreeRoot := flags.String("worktree-root", "", "")
	targetSurface := flags.String("target-surface", "", "")
	surfaceCwd := flags.String("surface-cwd", "", "")
	execute := flags.Bool("execute", false, "")
	cleanupWorktree := flags.String("cleanup-worktree", "", "")
	cleanupAll := flags.Bool("cleanup-all", false, "")

	positionals, err := parseCommandFlags(flags, args[1:], 0, false)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(stdout, reviewDispatchUsage)
		return 0
	}
	if err == nil && len(positionals) > 0 {
		err = fmt.Errorf("unexpected argument %q", positionals[0])
	}
	if err != nil {
		fmt.Fprintln(stderr, reviewDispatchUsage)
		fmt.Fprintf(stderr, "agent-kit review dispatch: %v\n", err)
		return 2
	}

	encode := func(v any) int {
		encoder := json.NewEncoder(stdout)
		// Accepted divergence: Go emits non-ASCII as UTF-8 where Python
		// escapes \uXXXX; both decode identically.
		encoder.SetEscapeHTML(false)
		encoder.SetIndent("", "  ")
		if err := encoder.Encode(v); err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		return 0
	}

	present := make(map[string]bool)
	flags.Visit(func(f *flag.Flag) { present[f.Name] = true })

	cleanupTarget := *cleanupWorktree
	if present["cleanup-worktree"] && cleanupTarget == "" {
		// Mirror pathlib: an explicitly supplied empty path is the current
		// directory, which no registry contains, so cleanup refuses it.
		cleanupTarget = "."
	}
	if cleanupTarget != "" || *cleanupAll {
		res, err := cmux.CleanupManagedWorktrees(*repo, cleanupTarget, *cleanupAll)
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		if status := encode(res); status != 0 {
			return status
		}
		if len(res.SkippedDirty) > 0 {
			return 1
		}
		return 0
	}

	if *headSHA == "" {
		fmt.Fprintln(stderr, reviewDispatchUsage)
		fmt.Fprintln(stderr, "agent-kit review dispatch: --head-sha is required unless --cleanup-worktree or --cleanup-all is specified")
		return 2
	}
	// An explicitly supplied empty path or branch is a refusal, not an
	// absent value: pathlib would resolve "" to the current directory.
	for _, refused := range []struct{ name, value string }{
		{"branch", *branch},
		{"handoff", *handoff},
		{"surface-cwd", *surfaceCwd},
		{"worktree-root", *worktreeRoot},
	} {
		if present[refused.name] && strings.TrimSpace(refused.value) == "" {
			fmt.Fprintf(stderr, "ERROR: %s must be a non-empty string when specified\n", refused.name)
			return 1
		}
	}
	handoffText := *handoff
	if handoffText != "" {
		handoffText = normalizeHandoffPath(handoffText)
	}
	opts := cmux.PlanOptions{
		Repo: *repo, HeadSHA: *headSHA, Handoff: handoffText, ReviewerCmd: *reviewerCmd,
		TargetSurface: *targetSurface, SurfaceCwd: *surfaceCwd, WorktreeRoot: *worktreeRoot,
		Issue: *issue, PR: *pr, Branch: *branch,
	}
	if *execute {
		res, err := cmux.ExecuteDispatch(opts)
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		return encode(reviewExecutedDoc{Mode: "executed", ExecuteResult: res})
	}
	plan, err := cmux.BuildDispatchPlan(opts)
	if err != nil {
		fmt.Fprintln(stderr, "ERROR:", err)
		return 1
	}
	return encode(reviewDryRunDoc{Mode: "dry-run", DispatchPlan: plan})
}
