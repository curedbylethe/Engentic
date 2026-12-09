package cmux

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/fsx"
	"golang.org/x/sys/unix"
)

// RegistryFilename is the managed worktree registry kept in the git common dir.
const RegistryFilename = "agent-kit-review-worktrees.json"

// RegistryEntry is one managed review worktree record. Branch, Issue, and PR
// serialize as JSON null when absent, never omitted.
type RegistryEntry struct {
	Path      string  `json:"path"`
	HeadSHA   string  `json:"head_sha"`
	Branch    *string `json:"branch"`
	Issue     *string `json:"issue"`
	PR        *string `json:"pr"`
	CreatedAt string  `json:"created_at"`
}

func registryPath(commonDir string) string {
	return filepath.Join(commonDir, RegistryFilename)
}

const registryLockFilename = "agent-kit-review-worktrees.lock"

// acquireRegistryLock takes the exclusive registry lock in the git common
// dir; the returned func must be called exactly once to release it.
func acquireRegistryLock(commonDir string) (func(), error) {
	if err := os.MkdirAll(commonDir, 0755); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(filepath.Join(commonDir, registryLockFilename), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	if err := unix.Flock(int(f.Fd()), unix.LOCK_EX); err != nil {
		_ = f.Close()
		return nil, err
	}
	return func() {
		_ = unix.Flock(int(f.Fd()), unix.LOCK_UN)
		_ = f.Close()
	}, nil
}

// LoadManagedWorktrees returns the registry entries, or an empty list when the
// file is missing or does not hold a JSON list. Accepted divergence: the
// round-trip is a fixed six-key schema, so unknown keys are dropped and a
// non-object entry fails the load, where Python tolerates them.
func LoadManagedWorktrees(commonDir string) ([]RegistryEntry, error) {
	data, err := os.ReadFile(registryPath(commonDir))
	if err != nil {
		if os.IsNotExist(err) {
			return []RegistryEntry{}, nil
		}
		return nil, err
	}
	var raw any
	if err := json.Unmarshal(data, &raw); err != nil {
		return nil, err
	}
	list, ok := raw.([]any)
	if !ok {
		return []RegistryEntry{}, nil
	}
	if list == nil {
		return []RegistryEntry{}, nil
	}
	var entries []RegistryEntry
	if err := json.Unmarshal(data, &entries); err != nil {
		return nil, err
	}
	if entries == nil {
		return []RegistryEntry{}, nil
	}
	return entries, nil
}

// SaveManagedWorktrees writes entries with two-space indent plus trailing
// newline, matching the Python json.dumps(entries, indent=2) byte shape.
func SaveManagedWorktrees(commonDir string, entries []RegistryEntry) error {
	if entries == nil {
		entries = []RegistryEntry{}
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(entries); err != nil {
		return err
	}
	data := escapeNonASCII(buf.Bytes())
	if err := os.MkdirAll(commonDir, 0755); err != nil {
		return err
	}
	return fsx.AtomicWrite(registryPath(commonDir), data, 0600)
}

// escapeNonASCII rewrites runes >= 0x80 as \uXXXX (surrogate pairs above
// U+FFFF), matching Python json.dumps ensure_ascii=True. JSON text outside
// string literals is ASCII, so a whole-text pass is safe.
func escapeNonASCII(data []byte) []byte {
	var buf bytes.Buffer
	for _, r := range string(data) {
		switch {
		case r < 0x80:
			buf.WriteRune(r)
		case r > 0xFFFF:
			r -= 0x10000
			fmt.Fprintf(&buf, `\u%04x\u%04x`, 0xD800+(r>>10), 0xDC00+(r&0x3FF))
		default:
			fmt.Fprintf(&buf, `\u%04x`, r)
		}
	}
	return buf.Bytes()
}

func isInside(path, parent string) bool {
	rp, pp := resolvePath(path), resolvePath(parent)
	rel, err := filepath.Rel(pp, rp)
	if err != nil {
		return false
	}
	return rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator))
}

// ResolveSourceBranch validates an explicit branch or infers the source branch
// containing fullSHA. It returns "" when no branch qualifies.
func ResolveSourceBranch(repo, headRef, fullSHA, explicitBranch string) (string, error) {
	if explicitBranch != "" {
		br := strings.TrimSpace(explicitBranch)
		if br == "" {
			return "", fmt.Errorf("branch must be a non-empty string when specified")
		}
		var resolvedRef string
		for _, candidate := range []string{"refs/heads/" + br, "refs/remotes/origin/" + br} {
			out, code := runGit("-C", repo, "rev-parse", "--verify", "--quiet", candidate+"^{commit}")
			if code == 0 && strings.TrimSpace(out) != "" {
				resolvedRef = candidate
				break
			}
		}
		if resolvedRef == "" {
			return "", fmt.Errorf("Branch '%s' does not exist in repository %s", br, repo)
		}
		if _, code := runGit("-C", repo, "merge-base", "--is-ancestor", fullSHA, resolvedRef); code != 0 {
			return "", fmt.Errorf("Commit %s is not reachable from branch '%s'; refusing mismatched review dispatch", fullSHA, br)
		}
		return br, nil
	}

	if refClean := strings.TrimSpace(headRef); refClean != "" {
		if out, code := runGit("-C", repo, "rev-parse", "--verify", "--quiet", "refs/heads/"+refClean+"^{commit}"); code == 0 && strings.TrimSpace(out) == fullSHA {
			return refClean, nil
		}
	}
	cur, code := runGit("-C", repo, "branch", "--show-current")
	current := ""
	if code == 0 {
		current = strings.TrimSpace(cur)
	}
	if current != "" {
		if _, code := runGit("-C", repo, "merge-base", "--is-ancestor", fullSHA, "HEAD"); code == 0 {
			return current, nil
		}
	}
	return "", nil
}

// SelectReviewWorktreePath picks the managed review worktree directory,
// enforcing the same git-ignore rules as the Python reference.
func SelectReviewWorktreePath(repo, fullSHA, worktreeRoot string) (string, error) {
	repoResolved := resolvePath(repo)
	var base string
	if worktreeRoot != "" {
		base = resolvePath(worktreeRoot)
		if isInside(base, repoResolved) {
			rel, err := filepath.Rel(repoResolved, base)
			if err != nil {
				return "", err
			}
			relSlash := filepath.ToSlash(rel) + "/"
			if _, code := runGit("-C", repoResolved, "check-ignore", "-q", relSlash); code != 0 {
				return "", fmt.Errorf("Managed review worktree root %s is inside %s and not git-ignored. Add it to .gitignore or choose a directory outside the repository.", base, repoResolved)
			}
		}
	} else {
		st, err := DetectWorktreeState(repoResolved)
		if err != nil {
			return "", err
		}
		if !st.DotWorktreesIgnore {
			return "", fmt.Errorf("Default review worktree directory %s is not git-ignored. Add '.worktrees/' to .gitignore or pass --worktree-root outside the repository.", filepath.Join(repoResolved, ".worktrees"))
		}
		base = filepath.Join(repoResolved, ".worktrees")
	}
	var nonce [3]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		return "", err
	}
	short := fullSHA
	if len(short) > 12 {
		short = short[:12]
	}
	return filepath.Join(base, "review-"+short+"-"+hex.EncodeToString(nonce[:])), nil
}
