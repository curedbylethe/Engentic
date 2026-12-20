package cmux

import (
	"fmt"
	"os/exec"
	"path/filepath"
	"strings"
	"unicode"
)

// PlanOptions carries the dispatch inputs. Empty strings mean absent, except
// HeadSHA and ReviewerCmd which are required by the plan build.
type PlanOptions struct {
	Repo          string
	HeadSHA       string
	Handoff       string
	ReviewerCmd   string
	TargetSurface string
	SurfaceCwd    string
	WorktreeRoot  string
	Issue         string
	PR            string
	Branch        string
}

// DispatchPlan is the dry-run review dispatch plan. Absent values serialize
// as JSON null, never omitted.
type DispatchPlan struct {
	CmuxAvailable   bool             `json:"cmux_available"`
	ResolvedSHA     string           `json:"resolved_sha"`
	Issue           *string          `json:"issue"`
	PR              *string          `json:"pr"`
	Branch          *string          `json:"branch"`
	GitCommonDir    string           `json:"git_common_dir"`
	DispatchKind    string           `json:"dispatch_kind"`
	ReviewWorktree  *string          `json:"review_worktree"`
	WorktreeCommand []string         `json:"worktree_command"`
	VerifiedSurface *VerifiedSurface `json:"verified_surface"`
	Command         []string         `json:"command"`
	HandoffMessage  string           `json:"handoff_message"`
	AuthorizesMerge bool             `json:"authorizes_merge"`
}

func cleanedOrNil(s string) *string {
	if t := strings.TrimSpace(s); t != "" {
		return &t
	}
	return nil
}

// splitCommand splits reviewer_cmd with POSIX shell words. Accepted
// divergence: this approximates shlex.split and may differ on contrived
// quoting, which reviewer launch commands do not use.
func splitCommand(s string) ([]string, error) {
	var tokens []string
	var cur strings.Builder
	inSingle, inDouble := false, false
	escaped := false
	hasToken := false
	flush := func() {
		if hasToken {
			tokens = append(tokens, cur.String())
			cur.Reset()
			hasToken = false
		}
	}
	for _, r := range s {
		switch {
		case escaped:
			cur.WriteRune(r)
			escaped = false
			hasToken = true
		case r == '\\' && !inSingle:
			escaped = true
		case r == '\'' && !inDouble:
			inSingle = !inSingle
			hasToken = true
		case r == '"' && !inSingle:
			inDouble = !inDouble
			hasToken = true
		case unicode.IsSpace(r) && !inSingle && !inDouble:
			flush()
		default:
			cur.WriteRune(r)
			hasToken = true
		}
	}
	if escaped || inSingle || inDouble {
		return nil, fmt.Errorf("reviewer_cmd could not be parsed: %s", s)
	}
	flush()
	return tokens, nil
}

// shellQuote quotes a message the way POSIX shlex.quote does.
func shellQuote(s string) string {
	if s == "" {
		return "''"
	}
	safe := true
	for _, r := range s {
		if !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' ||
			strings.ContainsRune("@%_+=:,./-", r)) {
			safe = false
			break
		}
	}
	if safe {
		return s
	}
	return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'"
}

// BuildReviewerLaunchCommand builds a shell-quoted agent launch command.
func BuildReviewerLaunchCommand(reviewerCmd, message string) (string, error) {
	tokens, err := splitCommand(reviewerCmd)
	if err != nil {
		return "", err
	}
	if len(tokens) == 0 {
		return "", fmt.Errorf("reviewer_cmd must not be empty")
	}
	binary := filepath.Base(tokens[0])
	quoted := shellQuote(message)
	rest := tokens[1:]
	hasRun, hasPrompt := false, false
	for _, t := range rest {
		if t == "run" {
			hasRun = true
		}
		if t == "--prompt" {
			hasPrompt = true
		}
	}
	if binary == "opencode" && !hasRun && !hasPrompt {
		return strings.TrimSpace(reviewerCmd) + " --prompt " + quoted, nil
	}
	return strings.TrimSpace(reviewerCmd) + " " + quoted, nil
}

// BuildDispatchPlan builds the dry-run review dispatch plan without side effects.
func BuildDispatchPlan(opts PlanOptions) (*DispatchPlan, error) {
	repoResolved := resolvePath(opts.Repo)
	fullSHA, commonDir, err := ResolveCommitSHA(repoResolved, opts.HeadSHA)
	if err != nil {
		return nil, err
	}
	resolvedBranch, err := ResolveSourceBranch(repoResolved, opts.HeadSHA, fullSHA, opts.Branch)
	if err != nil {
		return nil, err
	}
	issue := cleanedOrNil(opts.Issue)
	pr := cleanedOrNil(opts.PR)
	var branch *string
	if resolvedBranch != "" {
		b := resolvedBranch
		branch = &b
	}

	cmdArgs := []string{"/engentic-review"}
	if issue != nil {
		cmdArgs = append(cmdArgs, "issue "+*issue)
	}
	if pr != nil {
		cmdArgs = append(cmdArgs, "PR "+*pr)
	}
	if branch != nil {
		cmdArgs = append(cmdArgs, "branch "+*branch)
	}
	modeTag := " (detached worktree)"
	if opts.TargetSurface != "" {
		modeTag = ""
	}
	promptParts := []string{
		strings.Join(cmdArgs, " ") + " at commit " + fullSHA + modeTag + ".",
		"Read-only audit only; do not edit code or merge.",
		"Any review comment must cite exact reviewed commit " + fullSHA + ".",
	}
	if opts.Handoff != "" {
		promptParts = append(promptParts, "Current handoff context: "+opts.Handoff)
	}
	message := strings.Join(promptParts, " ")

	_, lookErr := exec.LookPath("cmux")
	cmuxAvailable := lookErr == nil

	if opts.TargetSurface != "" {
		if opts.SurfaceCwd == "" {
			return nil, fmt.Errorf("Dispatching to an existing --target-surface requires --surface-cwd so the surface repository, HEAD commit, and cleanliness can be verified before messaging.")
		}
		verified, err := VerifyCheckoutIdentity(resolvePath(opts.SurfaceCwd), commonDir, fullSHA)
		if err != nil {
			return nil, err
		}
		return &DispatchPlan{
			CmuxAvailable:   cmuxAvailable,
			ResolvedSHA:     fullSHA,
			Issue:           issue,
			PR:              pr,
			Branch:          branch,
			GitCommonDir:    commonDir,
			DispatchKind:    "existing-surface",
			ReviewWorktree:  nil,
			WorktreeCommand: nil,
			VerifiedSurface: &verified,
			Command:         []string{"cmux", "agent", "message", opts.TargetSurface, "--from", "implementer", message},
			HandoffMessage:  message,
			AuthorizesMerge: false,
		}, nil
	}

	wtPath, err := SelectReviewWorktreePath(repoResolved, fullSHA, opts.WorktreeRoot)
	if err != nil {
		return nil, err
	}
	worktreeCmd := []string{"git", "-C", repoResolved, "worktree", "add", "--detach", wtPath, fullSHA}
	launchCmd, err := BuildReviewerLaunchCommand(opts.ReviewerCmd, message)
	if err != nil {
		return nil, err
	}
	return &DispatchPlan{
		CmuxAvailable:   cmuxAvailable,
		ResolvedSHA:     fullSHA,
		Issue:           issue,
		PR:              pr,
		Branch:          branch,
		GitCommonDir:    commonDir,
		DispatchKind:    "detached-worktree",
		ReviewWorktree:  &wtPath,
		WorktreeCommand: worktreeCmd,
		VerifiedSurface: nil,
		Command: []string{
			"cmux",
			"new-workspace",
			"--name",
			"review-" + fullSHA[:7],
			"--cwd",
			wtPath,
			"--command",
			launchCmd,
		},
		HandoffMessage:  message,
		AuthorizesMerge: false,
	}, nil
}
