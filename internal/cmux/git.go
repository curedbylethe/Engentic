package cmux

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
)

var fullSHARe = regexp.MustCompile(`^[0-9a-f]{40}$`)

// runGit runs git and returns trimmed stdout plus the exit code.
func runGit(args ...string) (string, int) {
	cmd := exec.Command("git", args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	err := cmd.Run()
	code := 0
	if err != nil {
		if exit, ok := err.(*exec.ExitError); ok {
			code = exit.ExitCode()
		} else {
			code = 1
		}
	}
	return strings.TrimSpace(stdout.String()), code
}

// absoluteUncleaned makes p absolute without folding "." or ".." components.
func absoluteUncleaned(p string) string {
	if filepath.IsAbs(p) {
		return p
	}
	cwd, err := os.Getwd()
	if err != nil {
		return p
	}
	return cwd + string(filepath.Separator) + p
}

// resolveAgainst resolves raw against base the way pathlib's resolve() does:
// absolute paths stand alone, relative paths join onto base, symlinks resolved.
func resolveAgainst(base, raw string) string {
	p := raw
	if !filepath.IsAbs(p) {
		p = absoluteUncleaned(base) + string(filepath.Separator) + raw
	}
	return resolvePath(p)
}

// resolvePath mirrors pathlib resolve(strict=False): walk components left to
// right, resolving symlinks before folding ".." against the resolved prefix.
// Volume-aware: the drive or UNC root is preserved, and forward-slash input
// (git output on Windows) is normalized to the OS separator.
func resolvePath(p string) string {
	abs := absoluteUncleaned(p)
	if filepath.Separator != '/' {
		abs = strings.ReplaceAll(abs, "/", string(filepath.Separator))
	}
	vol := filepath.VolumeName(abs)
	root := vol + string(filepath.Separator)
	if vol == "" {
		root = string(filepath.Separator)
	}
	resolved := root
	rest := strings.TrimPrefix(abs[len(vol):], string(filepath.Separator))
	for _, comp := range strings.Split(rest, string(filepath.Separator)) {
		switch comp {
		case "", ".":
		case "..":
			if resolved != root {
				resolved = filepath.Dir(resolved)
			}
		default:
			candidate := filepath.Join(resolved, comp)
			if r, err := filepath.EvalSymlinks(candidate); err == nil {
				resolved = r
			} else {
				resolved = candidate
			}
		}
	}
	return filepath.Clean(resolved)
}

func resolveGitDir(repo, flag string) (string, error) {
	out, code := runGit("-C", repo, "rev-parse", flag)
	if code != 0 || out == "" {
		return "", fmt.Errorf("Not a valid git repository: %s", repo)
	}
	return resolveAgainst(repo, out), nil
}

// ResolveCommitSHA resolves ref to a verified full 40-char commit SHA.
func ResolveCommitSHA(repo, ref string) (string, string, error) {
	if strings.TrimSpace(ref) == "" {
		return "", "", fmt.Errorf("head_sha / commit reference must be a non-empty string")
	}
	commonDir, err := resolveGitDir(repo, "--git-common-dir")
	if err != nil {
		return "", "", err
	}
	out, code := runGit("-C", repo, "rev-parse", "--verify", "--quiet", strings.TrimSpace(ref)+"^{commit}")
	if code != 0 || !fullSHARe.MatchString(out) {
		return "", "", fmt.Errorf("Commit '%s' could not be resolved in repository %s", ref, repo)
	}
	return out, commonDir, nil
}

// VerifiedSurface describes a checkout verified to match the expected repo and SHA.
type VerifiedSurface struct {
	Checkout     string `json:"checkout"`
	HeadSHA      string `json:"head_sha"`
	Clean        bool   `json:"clean"`
	GitCommonDir string `json:"git_common_dir"`
}

// VerifyCheckoutIdentity verifies checkout belongs to the same repo, is at expectedSHA, and is clean.
func VerifyCheckoutIdentity(checkoutDir, expectedCommonDir, expectedSHA string) (VerifiedSurface, error) {
	var zero VerifiedSurface
	info, err := os.Stat(checkoutDir)
	if err != nil || !info.IsDir() {
		return zero, fmt.Errorf("Checkout directory does not exist: %s", checkoutDir)
	}
	actualCommon, err := resolveGitDir(checkoutDir, "--git-common-dir")
	if err != nil {
		return zero, err
	}
	wantCommon := resolvePath(expectedCommonDir)
	if actualCommon != wantCommon {
		return zero, fmt.Errorf("Checkout %s belongs to a different repository (%s != %s)", checkoutDir, actualCommon, wantCommon)
	}
	head, code := runGit("-C", checkoutDir, "rev-parse", "HEAD")
	if code != 0 || head != expectedSHA {
		got := head
		if got == "" {
			got = "unknown"
		}
		return zero, fmt.Errorf("Checkout %s HEAD mismatch: expected %s, got %s", checkoutDir, expectedSHA, got)
	}
	status, code := runGit("-C", checkoutDir, "status", "--porcelain")
	if code != 0 {
		return zero, fmt.Errorf("Failed to check worktree cleanliness in %s", checkoutDir)
	}
	if strings.TrimSpace(status) != "" {
		return zero, fmt.Errorf("Refusing review dispatch: checkout %s has uncommitted or untracked changes", checkoutDir)
	}
	return VerifiedSurface{
		Checkout:     resolvePath(checkoutDir),
		HeadSHA:      head,
		Clean:        true,
		GitCommonDir: actualCommon,
	}, nil
}

// WorktreeState reports where repo sits relative to linked worktrees and submodules.
type WorktreeState struct {
	InLinkedWorktree   bool `json:"in_linked_worktree"`
	IsSubmodule        bool `json:"is_submodule"`
	DotWorktreesIgnore bool `json:"dot_worktrees_ignored"`
}

// DetectWorktreeState mirrors the Python detect_worktree_state probes one-to-one.
func DetectWorktreeState(repo string) (WorktreeState, error) {
	var st WorktreeState
	gdOut, gdCode := runGit("-C", repo, "rev-parse", "--git-dir")
	gcOut, gcCode := runGit("-C", repo, "rev-parse", "--git-common-dir")
	supOut, supCode := runGit("-C", repo, "rev-parse", "--show-superproject-working-tree")
	_, ignCode := runGit("-C", repo, "check-ignore", "-q", ".worktrees/")

	st.IsSubmodule = supCode == 0 && strings.TrimSpace(supOut) != ""
	var gd, gc string
	if gdCode == 0 {
		gd = resolveAgainst(repo, strings.TrimSpace(gdOut))
	}
	if gcCode == 0 {
		gc = resolveAgainst(repo, strings.TrimSpace(gcOut))
	}
	st.InLinkedWorktree = gd != "" && gc != "" && gd != gc && !st.IsSubmodule
	st.DotWorktreesIgnore = ignCode == 0
	return st, nil
}
