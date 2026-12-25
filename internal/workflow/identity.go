package workflow

import (
	"context"
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"os/user"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/pycompat"
)

const identitySpace = "[" + pythonWhitespace + "]"

var (
	identityHeading = regexp.MustCompile(`(?m)^## Identity` + identitySpace + `*$\n`)
	nextHeading     = regexp.MustCompile(`(?m)^## `)
	identityPin     = regexp.MustCompile(`(?m)^` + identitySpace + `*(?:-` + identitySpace +
		`*)?Repo-ID:` + identitySpace + `*(.*?)` + identitySpace + `*$`)
	repoIDPattern     = regexp.MustCompile(`^[0-9a-f]{40}$`)
	identitySuffix    = regexp.MustCompile(`^[0-9a-f]{12}$`)
	unsafeRepoName    = regexp.MustCompile(`[^a-z0-9._-]`)
	forgeSegment      = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,99}$`)
	forgeHost         = regexp.MustCompile(`^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$`)
	planSlug          = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,79}$`)
	linearKey         = regexp.MustCompile(`^[A-Z][A-Z0-9]*-[0-9]+$`)
	issueDigits       = regexp.MustCompile(`^[0-9]+$`)
	canonicalIssueDir = regexp.MustCompile(`^issue-([1-9][0-9]*)$`)
	scpRemote         = regexp.MustCompile(`^(?:[^@/:]+@)?([^:/]+):(.+)$`)
	urlScheme         = regexp.MustCompile(`^[a-zA-Z][a-zA-Z0-9+.-]*$`)
	ipvFutureHost     = regexp.MustCompile(`^v[0-9a-fA-F]+\..+$`)
)

func lowerIdentityText(s string) string {
	// Python lowercases dotted capital I to two code points.
	return strings.ToLower(strings.ReplaceAll(s, "\u0130", "i\u0307"))
}

func invalidReferenceSpace(s string) bool {
	return strings.ContainsFunc(s, func(r rune) bool {
		return r < 32 || unicode.IsSpace(r)
	})
}

// DefaultPlanRoot resolves the environment override or the current user's plan directory.
func DefaultPlanRoot() (string, error) {
	override := pythonTrim(os.Getenv("ENGENTIC_PLAN_DIR"))
	if override != "" && !strings.HasPrefix(override, "~") {
		return joinPlanPath(override), nil
	}
	accountName, tail, _ := strings.Cut(strings.TrimPrefix(override, "~"), "/")
	if override == "" || accountName == "" {
		home, err := os.UserHomeDir()
		if err != nil {
			account, lookupErr := user.Current()
			if lookupErr != nil {
				return "", err
			}
			home = account.HomeDir
		}
		if override == "" {
			return joinPlanPath(home, ".agents", "plans"), nil
		}
		return joinPlanPath(home, tail), nil
	}
	account, err := user.Lookup(accountName)
	if err != nil {
		return "", fmt.Errorf("Could not determine home directory")
	}
	return joinPlanPath(account.HomeDir, tail), nil
}

// Python paths remove redundant separators and dots while preserving parent segments.
func joinPlanPath(root string, parts ...string) string {
	root = filepath.FromSlash(root)
	volume := filepath.VolumeName(root)
	tail := root[len(volume):]
	separator := string(filepath.Separator)
	joined := strings.Join(append([]string{tail}, parts...), separator)
	names := strings.FieldsFunc(joined, func(r rune) bool {
		return r == '/' || r == rune(filepath.Separator)
	})
	names = slices.DeleteFunc(names, func(name string) bool { return name == "." })
	path := strings.Join(names, separator)
	switch {
	case filepath.Separator == '/' && strings.HasPrefix(root, "//") && !strings.HasPrefix(root, "///"):
		return "//" + path
	case strings.HasPrefix(tail, separator) || filepath.IsAbs(root):
		return volume + separator + path
	case volume != "":
		return volume + path
	case path == "":
		return "."
	default:
		return path
	}
}

type gitIdentity struct {
	id, name, source string
}

func (id gitIdentity) root12() string { return id.id[:12] }

func (id gitIdentity) result(forge *forgeIdentity) map[string]any {
	result := map[string]any{"repo_id": id.id, "root12": id.root12(), "name": id.name, "source": id.source}
	if forge != nil {
		result["host"] = forge.host
		result["host_dir"] = forge.hostDir
		result["owner_segments"] = forge.parts[:len(forge.parts)-1]
		result["owner"] = forge.owner()
		result["repo"] = forge.repo()
		result["canonical_id"] = forge.canonical()
	}
	return result
}

// GitIdentityCommand runs a local Git identity query without a shell.
func GitIdentityCommand(repoRoot string, args ...string) (string, bool, error) {
	out, ok, err := gitIdentityCommand(repoRoot, nil, args...)
	return pythonTrim(out), ok, err
}

func gitIdentityCommand(repoRoot string, env []string, args ...string) (string, bool, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	if repoRoot == "" {
		repoRoot = "."
	}
	cmd := exec.CommandContext(ctx, "git", append([]string{"--no-optional-locks", "-C", repoRoot}, args...)...)
	if env == nil {
		env = os.Environ()
	}
	cmd.Env = append(env, "GIT_NO_LAZY_FETCH=1", "GIT_ALLOW_PROTOCOL=")
	output, err := cmd.Output()
	if ctx.Err() != nil {
		return "", false, ctx.Err()
	}
	var exit *exec.ExitError
	if err != nil && !errors.As(err, &exit) {
		return "", false, err
	}
	return string(output), err == nil, nil
}

func gitWorktreeRoot(repoRoot string) (string, bool, error) {
	out, ok, err := gitIdentityCommand(repoRoot, nil, "rev-parse", "--show-toplevel")
	out = strings.TrimSuffix(out, "\n")
	if runtime.GOOS == "windows" {
		out = strings.TrimSuffix(out, "\r")
	}
	return out, ok, err
}

type identityLookupError struct {
	message  string
	guidance string
}

func (e identityLookupError) Error() string { return e.message + e.guidance }

func readGitIdentity(repoRoot string) (gitIdentity, error) {
	return readGitIdentityAt(repoRoot, "HEAD")
}

func readGitIdentityAt(repoRoot, revision string) (gitIdentity, error) {
	const hint = "Pin Repo-ID under ## Identity in .agents/workflow.md"
	unavailable := identityLookupError{"Git is missing or unavailable", ". " + hint + "."}
	top, ok, err := gitWorktreeRoot(repoRoot)
	if err != nil {
		return gitIdentity{}, unavailable
	}
	if !ok {
		return gitIdentity{}, identityLookupError{"Not a git repository", ". " + hint + "."}
	}
	pin, err := readIdentityPin(filepath.Join(top, ".agents", "workflow.md"))
	if err != nil {
		return gitIdentity{}, err
	}
	common, ok, err := GitIdentityCommand(repoRoot, "rev-parse", "--path-format=absolute", "--git-common-dir")
	if err == nil && !ok {
		common, _, err = GitIdentityCommand(repoRoot, "rev-parse", "--git-common-dir")
	}
	if err != nil {
		return gitIdentity{}, unavailable
	}
	if !filepath.IsAbs(common) {
		common = filepath.Join(repoRoot, common)
	}
	common = ResolvedIdentityPath(common)
	name := filepath.Base(common)
	if name == ".git" {
		name = filepath.Base(filepath.Dir(common))
	} else {
		name = strings.TrimSuffix(name, ".git")
	}
	name = strings.Trim(unsafeRepoName.ReplaceAllString(lowerIdentityText(name), "-"), "._-")
	if len(name) > 100 {
		name = name[:100]
	}
	if name == "" {
		name = "repo"
	}
	if pin != "" {
		return gitIdentity{pin, name, "pinned"}, nil
	}
	shallow, _, err := GitIdentityCommand(repoRoot, "rev-parse", "--is-shallow-repository")
	if err != nil {
		return gitIdentity{}, unavailable
	}
	if shallow == "true" {
		return gitIdentity{}, identityLookupError{"Shallow repository", "; run git fetch --unshallow. " + hint + "."}
	}
	roots, ok, err := GitIdentityCommand(repoRoot, "rev-list", "--first-parent", "--max-parents=0", revision)
	if err != nil {
		return gitIdentity{}, unavailable
	}
	root := roots[strings.LastIndexByte(roots, '\n')+1:]
	if !ok || !repoIDPattern.MatchString(root) {
		return gitIdentity{}, identityLookupError{"Repository has no usable root commit", ". " + hint + "."}
	}
	return gitIdentity{root, name, "git"}, nil
}

func readIdentityPin(path string) (string, error) {
	if !identityFile(path) {
		return "", nil
	}
	content, err := readWorkflowText(path)
	if err != nil {
		return "", err
	}
	heading := identityHeading.FindStringIndex(content)
	if heading == nil {
		return "", nil
	}
	section := content[heading[1]:]
	if next := nextHeading.FindStringIndex(section); next != nil {
		section = section[:next[0]]
	}
	match := identityPin.FindStringSubmatch(section)
	if match == nil {
		return "", nil
	}
	if !repoIDPattern.MatchString(match[1]) {
		return "", fmt.Errorf("Invalid Repo-ID pin; expected 40 lowercase hex characters.")
	}
	return match[1], nil
}

type forgeIdentity struct {
	host, hostDir string
	parts         []string
	display       string
}

func (f forgeIdentity) owner() string     { return strings.Join(f.parts[:len(f.parts)-1], "/") }
func (f forgeIdentity) repo() string      { return f.parts[len(f.parts)-1] }
func (f forgeIdentity) canonical() string { return f.hostDir + "/" + strings.Join(f.parts, "/") }
func (f forgeIdentity) legacyRoot(root string) string {
	return joinPlanPath(joinPlanPath(root, f.hostDir), f.parts...)
}

func parseForgeSegments(parts []string, label string) ([]string, error) {
	safe := make([]string, len(parts))
	for i, part := range parts {
		s := lowerIdentityText(pythonTrim(part))
		if s == "" || s == "." || strings.Contains(s, "..") || strings.ContainsAny(s, "/\\") {
			return nil, fmt.Errorf("Unsafe %s path segment: %s", label, pythonRepr(part))
		}
		if !forgeSegment.MatchString(s) {
			return nil, fmt.Errorf("Invalid %s path segment: %s", label, pythonRepr(part))
		}
		safe[i] = s
	}
	return safe, nil
}

// splitForgeURL keeps URL path escapes literal for segment validation.
func splitForgeURL(raw string) (scheme, host, port, path string, err error) {
	scheme, rest, _ := strings.Cut(raw, "://")
	if !urlScheme.MatchString(scheme) {
		return "", "", "", "", nil
	}
	scheme = lowerIdentityText(scheme)
	end := strings.IndexAny(rest, "/?#")
	authority := rest
	if end >= 0 {
		authority = rest[:end]
		path = rest[end:]
		if suffix := strings.IndexAny(path, "?#"); suffix >= 0 {
			path = path[:suffix]
		}
	}
	hasBracket := strings.ContainsRune(authority, '[')
	if hasBracket != strings.ContainsRune(authority, ']') {
		return "", "", "", "", fmt.Errorf("Invalid IPv6 URL")
	}
	hostPort := authority[strings.LastIndexByte(authority, '@')+1:]
	host, port, _ = strings.Cut(hostPort, ":")
	if hasBracket {
		if before, bracketed, found := strings.Cut(hostPort, "["); found {
			address, suffix, closed := strings.Cut(bracketed, "]")
			if before != "" || !closed || suffix != "" && !strings.HasPrefix(suffix, ":") {
				return "", "", "", "", fmt.Errorf("Invalid IPv6 URL")
			}
			host, port = address, strings.TrimPrefix(suffix, ":")
		}
		if !ipvFutureHost.MatchString(host) {
			ip, _, _ := strings.Cut(host, "%")
			if net.ParseIP(ip) == nil {
				return "", "", "", "", fmt.Errorf("%s does not appear to be an IPv4 or IPv6 address", pythonRepr(host))
			}
			if !strings.Contains(ip, ":") {
				return "", "", "", "", fmt.Errorf("An IPv4 address cannot be in brackets")
			}
		}
	}
	// These characters normalize to strings containing one of /?#@:. Like
	// urlsplit, check the entire authority, including discarded user info.
	const normalizedDelimiters = "\u2047\u2048\u2049\u2100\u2101\u2105\u2106\u2a74\ufe13\ufe16\ufe55\ufe56\ufe5f\ufe6b\uff03\uff0f\uff1a\uff1f\uff20"
	if strings.ContainsAny(authority, normalizedDelimiters) {
		return "", "", "", "", fmt.Errorf("netloc '%s' contains invalid characters under NFKC normalization", authority)
	}
	return scheme, lowerIdentityText(host), port, path, nil
}

var forgeDefaultPorts = map[string]int{"http": 80, "https": 443, "ssh": 22, "git": 9418}

func forgeHostDir(host, port, scheme, label, original string) (string, error) {
	if !forgeHost.MatchString(host) || strings.Contains(host, "..") {
		return "", fmt.Errorf("Unsafe or malformed %s host: %s", label, pythonRepr(host))
	}
	if port == "" {
		return host, nil
	}
	n, err := strconv.Atoi(strings.TrimLeft(port, "0"))
	if strings.TrimLeft(port, "0") == "" {
		n, err = 0, nil
	}
	if !issueDigits.MatchString(port) || err != nil || n > 65535 {
		return "", fmt.Errorf("Invalid port in %s URL %s", strings.TrimSuffix(label, " URL"), pythonRepr(original))
	}
	if n == forgeDefaultPorts[scheme] {
		return host, nil
	}
	return fmt.Sprintf("%s_%d", host, n), nil
}

func parseForgeRemote(original string) (*forgeIdentity, error) {
	raw := pythonTrim(original)
	if raw == "" {
		return nil, fmt.Errorf("Remote URL must be a non-empty string")
	}
	if invalidReferenceSpace(raw) {
		return nil, fmt.Errorf("Malformed remote URL (whitespace or control characters): %s", pythonRepr(original))
	}
	var scheme, host, port, path string
	if strings.Contains(raw, "://") {
		var err error
		scheme, host, port, path, err = splitForgeURL(raw)
		if err != nil {
			return nil, err
		}
		if _, ok := forgeDefaultPorts[scheme]; !ok {
			return nil, fmt.Errorf("Unsupported remote URL scheme %s: %s", pythonRepr(scheme), pythonRepr(original))
		}
		if host == "" {
			return nil, fmt.Errorf("Remote URL missing host: %s", pythonRepr(original))
		}
	} else {
		match := scpRemote.FindStringSubmatch(raw)
		if match == nil {
			return nil, fmt.Errorf("Malformed git remote URL: %s", pythonRepr(original))
		}
		scheme, host, path = "ssh", lowerIdentityText(match[1]), match[2]
	}
	// The Python remote parser checks the port before applying host safety rules.
	if port != "" {
		if _, err := forgeHostDir("port", port, scheme, "remote", original); err != nil {
			return nil, err
		}
	}
	hostDir, err := forgeHostDir(host, port, scheme, "remote", original)
	if err != nil {
		return nil, err
	}
	path = strings.Trim(path, "/")
	if strings.HasSuffix(lowerIdentityText(path), ".git") {
		path = path[:len(path)-4]
	}
	parts := strings.Split(strings.Trim(path, "/"), "/")
	if len(parts) < 2 {
		return nil, fmt.Errorf("Remote URL must include owner and repository segments: %s", pythonRepr(original))
	}
	parts, err = parseForgeSegments(parts, "remote")
	if err != nil {
		return nil, err
	}
	return &forgeIdentity{host: host, hostDir: hostDir, parts: parts, display: path}, nil
}

// ParseRemoteIdentity returns the canonical identity without the original URL.
func ParseRemoteIdentity(raw string) (map[string]string, error) {
	forge, err := parseForgeRemote(raw)
	if err != nil {
		return nil, err
	}
	return map[string]string{
		"host": forge.host, "owner": forge.owner(), "repo": forge.repo(),
		"canonical_id": forge.canonical(),
	}, nil
}

type forgeIssue struct {
	number string
	forge  *forgeIdentity
	parts  []string
}

func parseForgeIssue(original string) (forgeIssue, error) {
	ref := pythonTrim(original)
	quoted := pythonRepr(original)
	if ref == "" {
		return forgeIssue{}, fmt.Errorf("Issue reference must be a non-empty string")
	}
	if invalidReferenceSpace(ref) {
		return forgeIssue{}, fmt.Errorf("Malformed issue reference (whitespace or control characters): %s", quoted)
	}
	digits := strings.TrimPrefix(ref, "#")
	if issueDigits.MatchString(digits) {
		return newForgeIssue(digits, nil, nil, quoted)
	}
	if strings.Contains(ref, "://") {
		scheme, host, port, path, err := splitForgeURL(ref)
		if err != nil {
			return forgeIssue{}, err
		}
		if scheme != "http" && scheme != "https" {
			return forgeIssue{}, fmt.Errorf("Unsupported issue URL scheme %s: %s", pythonRepr(scheme), quoted)
		}
		if host == "" {
			return forgeIssue{}, fmt.Errorf("Issue URL missing host: %s", quoted)
		}
		hostDir, err := forgeHostDir(host, port, scheme, "issue URL", original)
		if err != nil {
			return forgeIssue{}, err
		}
		parts := strings.Split(strings.Trim(path, "/"), "/")
		for _, part := range parts {
			if part == "" || part == "." || part == ".." {
				return forgeIssue{}, fmt.Errorf("Unsafe or malformed issue URL path: %s", quoted)
			}
		}
		n := len(parts)
		if n < 4 || !issueDigits.MatchString(parts[n-1]) {
			return forgeIssue{}, fmt.Errorf("Unrecognized issue URL path structure: %s", quoted)
		}
		digits, noun := parts[n-1], lowerIdentityText(parts[n-2])
		var pathParts []string
		switch {
		case n >= 5 && parts[n-3] == "-" && (noun == "issues" || noun == "merge_requests"):
			pathParts = parts[:n-3]
		case noun == "issues" || noun == "pulls" || noun == "pull":
			pathParts = parts[:n-2]
		default:
			return forgeIssue{}, fmt.Errorf("Unrecognized issue URL path structure: %s", quoted)
		}
		if strings.TrimLeft(digits, "0") == "" {
			return forgeIssue{}, fmt.Errorf("Issue number must be positive: %s", quoted)
		}
		safe, err := parseForgeSegments(pathParts, "issue URL")
		if err != nil {
			return forgeIssue{}, err
		}
		return newForgeIssue(digits, &forgeIdentity{host: host, hostDir: hostDir, parts: safe}, nil, quoted)
	}
	if qualifier, digits, found := strings.Cut(ref, "#"); found {
		if strings.Contains(digits, "#") {
			return forgeIssue{}, fmt.Errorf("Malformed qualified issue reference: %s", quoted)
		}
		if !issueDigits.MatchString(digits) {
			return forgeIssue{}, fmt.Errorf("Invalid issue number in qualified reference: %s", quoted)
		}
		if strings.TrimLeft(digits, "0") == "" {
			return forgeIssue{}, fmt.Errorf("Issue number must be positive: %s", quoted)
		}
		if qualifier == "" || strings.HasPrefix(qualifier, "/") || strings.HasSuffix(qualifier, "/") ||
			strings.Contains(qualifier, "//") || strings.Contains(qualifier, "\\") {
			return forgeIssue{}, fmt.Errorf("Malformed repository qualifier in issue reference: %s", quoted)
		}
		parts := strings.Split(qualifier, "/")
		if len(parts) < 2 {
			return forgeIssue{}, fmt.Errorf("Qualified issue reference must include owner and repository: %s", quoted)
		}
		safe, err := parseForgeSegments(parts, "issue reference")
		if err != nil {
			return forgeIssue{}, err
		}
		return newForgeIssue(digits, nil, safe, quoted)
	}
	return forgeIssue{}, fmt.Errorf("Unrecognized issue reference: %s", quoted)
}

func newForgeIssue(digits string, forge *forgeIdentity, parts []string, quoted string) (forgeIssue, error) {
	number := strings.TrimLeft(digits, "0")
	if number == "" {
		return forgeIssue{}, fmt.Errorf("Issue number must be positive: %s", quoted)
	}
	return forgeIssue{number, forge, parts}, nil
}

func remoteForCheckout(repoRoot string, remote *string) *string {
	if remote != nil {
		return remote
	}
	origin, ok, _ := GitIdentityCommand(repoRoot, "remote", "get-url", "origin")
	if ok && parseOptionalRemote(origin) != nil {
		return &origin
	}
	return nil
}

func parseOptionalRemote(raw string) *forgeIdentity {
	forge, _ := parseForgeRemote(raw)
	return forge
}

func legacyIssueMatches(recorded, number string, expected *forgeIdentity, recordedRepo string) bool {
	issue, err := parseForgeIssue(recorded)
	if err != nil || issue.number != number {
		return false
	}
	switch {
	case expected == nil:
		return true
	case issue.forge != nil:
		return issue.forge.canonical() == expected.canonical()
	case issue.parts != nil:
		return slices.Equal(issue.parts, expected.parts)
	case recordedRepo != "" && !strings.EqualFold(recordedRepo, "none"):
		repo := parseOptionalRemote(recordedRepo)
		return repo != nil && repo.canonical() == expected.canonical()
	default:
		return true
	}
}

func identityFile(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.Mode().IsRegular()
}

func identityDir(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.IsDir()
}

func identityExists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func identityEntries(path string, sorted bool) []os.DirEntry {
	if sorted {
		entries, _ := os.ReadDir(path)
		return entries
	}
	dir, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer dir.Close()
	entries, _ := dir.ReadDir(-1)
	return entries
}

func planNamespace(root string, id gitIdentity, newIdentity bool) (string, error) {
	entries := identityEntries(root, false)
	suffix, prefix := "-"+id.root12(), id.name+"-"
	var matches []string
	for _, entry := range entries {
		name := entry.Name()
		path := joinPlanPath(root, name)
		if strings.HasSuffix(name, suffix) && identityDir(path) {
			matches = append(matches, path)
		}
	}
	if len(matches) > 1 {
		slices.Sort(matches)
		return "", fmt.Errorf("Multiple namespaces match repository identity: %s", strings.Join(matches, ", "))
	}
	if len(matches) == 1 {
		return matches[0], nil
	}
	if id.source != "pinned" && !newIdentity {
		for _, entry := range entries {
			if oldRoot, found := strings.CutPrefix(entry.Name(), prefix); found &&
				identitySuffix.MatchString(oldRoot) && identityDir(joinPlanPath(root, entry.Name())) {
				return "", identityLookupError{fmt.Sprintf("History root changed from %s to %s", oldRoot, id.root12()),
					"; pin Repo-ID under ## Identity in .agents/workflow.md or pass --new-identity."}
			}
		}
	}
	return joinPlanPath(root, prefix+id.root12()), nil
}

// A failed lookup can also mean the path exists as a dangling link or a file.
func planPathAbsent(path string, err error) bool {
	if !errors.Is(err, os.ErrNotExist) {
		return false
	}
	_, linkErr := os.Lstat(path)
	return errors.Is(linkErr, os.ErrNotExist)
}

func readPlanHeaders(path string) (map[string]string, error) {
	return readPlanMetadata(path, false)
}

func readPlanMetadata(path string, scanBranch bool) (map[string]string, error) {
	headers := make(map[string]string)
	info, err := os.Stat(path)
	if planPathAbsent(path, err) {
		return headers, nil
	}
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() {
		return nil, fmt.Errorf("%s: not a regular file", path)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return parsePlanMetadata(data, scanBranch)
}

func parsePlanMetadata(data []byte, scanBranch bool) (map[string]string, error) {
	headers := make(map[string]string)
	lines, err := pycompat.SplitLines(strings.ToValidUTF8(string(data), "\uFFFD"))
	if err != nil {
		return nil, err
	}
	for index, line := range lines {
		if index >= 25 && (!scanBranch || headers["branch"] != "") {
			break
		}
		field, value, found := strings.Cut(pythonTrim(line), ":")
		field = lowerIdentityText(field)
		if _, existing := headers[field]; found && !existing && (index < 25 || field == "branch") {
			headers[field] = pythonTrim(value)
		}
	}
	return headers, nil
}

func metadataPath(path, lane string) string {
	if lane == "plan" {
		return joinPlanPath(path, "README.md")
	}
	return path
}

func issueInHeaders(headers map[string]string) string {
	if headers["issue"] != "" {
		return headers["issue"]
	}
	return headers["source"]
}

const (
	wrongPlanID    = "Plan Repo-ID does not match the current repository identity"
	wrongPlanIssue = "Plan issue belongs to another repository; use --slug for a separate plan"
)

var errWrongPlanIssue = errors.New(wrongPlanIssue)

func planIssueMismatch(headers map[string]string, recordedIssue, number, repoID string, forge, requiredRepo *forgeIdentity) error {
	refusal := errWrongPlanIssue
	if forge == nil || headers["repo-id"] != repoID {
		return refusal
	}
	issue, err := parseForgeIssue(recordedIssue)
	if err != nil || issue.number != number {
		return refusal
	}
	previous := parseOptionalRemote(headers["repo"])
	switch {
	case issue.forge != nil:
		previous = issue.forge
	case issue.parts != nil && (previous == nil || !slices.Equal(issue.parts, previous.parts)):
		previous = &forgeIdentity{host: forge.host, hostDir: forge.hostDir, parts: issue.parts}
	}
	if previous == nil || previous.canonical() == forge.canonical() ||
		(requiredRepo != nil && requiredRepo.canonical() != previous.canonical()) {
		return refusal
	}
	return fmt.Errorf("%w. The recorded repository differs despite a matching Repo-ID. If the repository was renamed, retry with its previous forge URL as --remote. Use a bare issue number for lookup by issue", refusal)
}

// ResolvePlan selects a canonical or existing legacy plan across the supported lanes.
// Use ResolvePlanWithWarnings to receive diagnostics for skipped plan entries.
func ResolvePlan(planRoot, repoRoot string, remote *string, issue, branch, lane, slug string,
	newIdentity, noLegacy bool) (map[string]any, error) {
	return ResolvePlanWithWarnings(planRoot, repoRoot, remote, issue, branch, lane, slug, newIdentity, noLegacy, nil)
}

// ResolvePlanWithWarnings reports skipped directories and BRANCH files during plan lookup by branch.
func ResolvePlanWithWarnings(planRoot, repoRoot string, remote *string, issue, branch, lane, slug string,
	newIdentity, noLegacy bool, warn func(error)) (map[string]any, error) {
	return resolvePlanAt(planRoot, repoRoot, remote, issue, branch, lane, slug, newIdentity, noLegacy, warn, "HEAD", false)
}

func resolvePlanAt(planRoot, repoRoot string, remote *string, issue, branch, lane, slug string,
	newIdentity, noLegacy bool, warn func(error), revision string, record bool) (map[string]any, error) {
	root := joinPlanPath(planRoot)
	if lane != "plan" && lane != "fastlane" && lane != "research" {
		return nil, fmt.Errorf("Unsupported lane %s", pythonRepr(lane))
	}
	if lane == "research" {
		if branch != "" {
			return nil, fmt.Errorf("--branch is unavailable with --lane research")
		}
		if issue != "" {
			return nil, fmt.Errorf("Standalone research uses --lane research --slug <slug> without --issue; planning-local research belongs in issue-<N>/RESEARCH.md")
		}
	}
	if linear := pythonTrim(issue); linearKey.MatchString(linear) {
		path := joinPlanPath(root, "PR-"+linear)
		if lane == "fastlane" {
			path = joinPlanPath(root, "FASTLANE", linear+".md")
		}
		return map[string]any{"kind": "linear", "lane": lane, "path": path, "canonical_path": path,
			"source": "canonical", "issue": linear}, nil
	}
	id, err := readGitIdentityAt(repoRoot, revision)
	if err != nil {
		return nil, err
	}
	byBranch := branch != "" && issue == "" && slug == ""
	var namespace string
	if !byBranch {
		namespace, err = planNamespace(root, id, newIdentity)
		if err != nil {
			return nil, err
		}
	}
	var origin *forgeIdentity
	if remote := remoteForCheckout(repoRoot, remote); remote != nil {
		origin, err = parseForgeRemote(*remote)
		if err != nil {
			return nil, err
		}
	}
	if byBranch {
		namespace, err = planNamespace(root, id, newIdentity)
		if err != nil {
			return nil, err
		}
		if lane == "fastlane" {
			return resolveFastlaneBranch(root, namespace, pythonTrim(branch), id, origin, noLegacy, warn, record)
		}
		return resolveIdentityBranch(root, namespace, branch, id, origin, warn, record)
	}

	var parsed forgeIssue
	if issue != "" {
		parsed, err = parseForgeIssue(issue)
		if err != nil {
			return nil, err
		}
	}
	forge := origin
	switch {
	case parsed.forge != nil:
		forge = parsed.forge
	case parsed.parts != nil && origin == nil:
		return nil, fmt.Errorf("Qualified issue reference requires a remote to identify the forge")
	case parsed.parts != nil:
		forge = &forgeIdentity{host: origin.host, hostDir: origin.hostDir, parts: parsed.parts}
	}
	var matchesRemote any
	if forge != nil && origin != nil {
		matchesRemote = forge.canonical() == origin.canonical()
	}
	kind, base := "forge", "issue-"+parsed.number
	if parsed.number == "" {
		if !validPlanSlug(slug) {
			quoted := pythonRepr(slug)
			if slug == "" {
				quoted = "None"
			}
			return nil, fmt.Errorf("Unsafe or invalid slug: %s", quoted)
		}
		kind, base = "forge-free-text", slug
		if lane == "research" {
			kind = "forge-research"
		}
	}
	canonical := joinPlanPath(namespace, base)
	switch lane {
	case "fastlane":
		canonical = joinPlanPath(namespace, "FASTLANE", base+".md")
	case "research":
		canonical = joinPlanPath(namespace, "RESEARCH", base+".md")
	}
	selected, source := canonical, "canonical"
	if planCandidateExists(canonical, record) {
		headers, err := lookupPlanMetadata(root, metadataPath(canonical, lane), false, record)
		if err != nil {
			return nil, err
		}
		if found := headers["repo-id"]; found != "" && found != id.id {
			return nil, errors.New(wrongPlanID)
		}
		if parsed.number != "" && !legacyIssueMatches(issueInHeaders(headers), parsed.number, forge, headers["repo"]) {
			return nil, planIssueMismatch(headers, issueInHeaders(headers), parsed.number, id.id, forge, nil)
		}
	} else if forge != nil && !noLegacy {
		path, legacySource, err := resolveLegacyPath(root, lane, slug, parsed.number, *forge, record)
		if err != nil {
			return nil, err
		}
		if path != "" {
			selected, source = path, legacySource
		}
	}
	result := map[string]any{"kind": kind, "lane": lane, "path": selected, "canonical_path": canonical,
		"source": source, "identity": id.result(forge), "matches_remote": matchesRemote}
	if parsed.number != "" {
		issue := "#" + parsed.number
		header := issue
		if forge != nil {
			header = strings.Join(forge.parts, "/") + issue
		}
		result["issue"], result["issue_header"] = issue, header
	}
	return result, nil
}

func validPlanSlug(slug string) bool {
	suffix, issuePrefix := strings.CutPrefix(slug, "issue-")
	return planSlug.MatchString(slug) && !(issuePrefix && issueDigits.MatchString(suffix))
}

func planCandidateExists(path string, record bool) bool {
	if record {
		_, err := os.Lstat(path)
		return !errors.Is(err, os.ErrNotExist)
	}
	return identityExists(path)
}

func lookupPlanMetadata(root, path string, scanBranch, record bool) (map[string]string, error) {
	if !record {
		return readPlanMetadata(path, scanBranch)
	}
	text, err := readRecordFile(root, path)
	if err != nil {
		return nil, err
	}
	return parsePlanMetadata([]byte(text), scanBranch)
}

func resolveLegacyPath(root, lane, slug, number string, forge forgeIdentity, record bool) (string, string, error) {
	oldRoot := forge.legacyRoot(root)
	var old, flat string
	switch {
	case number != "" && lane == "plan":
		old = joinPlanPath(oldRoot, "PR-"+number)
		flat = joinPlanPath(root, "PR-"+forge.repo()+"-"+number)
	case number != "" && lane == "fastlane":
		old = joinPlanPath(oldRoot, "FASTLANE", "PR-"+number+".md")
		flat = joinPlanPath(root, "FASTLANE", forge.repo()+"-"+number+".md")
	case lane == "fastlane":
		old = joinPlanPath(oldRoot, "FASTLANE", slug+".md")
		flat = joinPlanPath(root, "FASTLANE", forge.repo()+"-"+slug+".md")
	default:
		return "", "", nil
	}
	for index, candidate := range []string{old, flat} {
		if !planCandidateExists(candidate, record) {
			continue
		}
		headers, err := lookupPlanMetadata(root, metadataPath(candidate, lane), false, record)
		if err != nil {
			return "", "", err
		}
		var recorded *forgeIdentity
		if repo := headers["repo"]; repo != "" {
			recorded, err = parseForgeRemote(repo)
			if err != nil {
				return "", "", err
			}
		}
		if recorded == nil || recorded.canonical() != forge.canonical() ||
			(number != "" && !legacyIssueMatches(issueInHeaders(headers), number, &forge, "")) {
			return "", "", fmt.Errorf("Legacy plan %s has a missing or mismatched repository or issue", candidate)
		}
		return candidate, []string{"legacy-namespaced", "legacy"}[index], nil
	}
	return "", "", nil
}

func readPlanBranch(path string) (string, error) {
	info, err := os.Stat(path)
	if planPathAbsent(path, err) {
		return "", nil
	}
	if err != nil {
		return "", err
	}
	if !info.Mode().IsRegular() {
		return "", fmt.Errorf("%s: not a regular file", path)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	text := string(data)
	branch := pythonTrim(text)
	var problem string
	switch {
	case !utf8.ValidString(text):
		problem = "invalid UTF-8"
	case strings.HasPrefix(text, "\ufeff"):
		problem = "leading UTF-8 byte order mark"
	case branch == "":
		problem = "empty"
	case strings.Contains(branch, "\n"):
		problem = "multiple non-empty lines"
	case !validPlanBranchName(branch):
		problem = "invalid Git branch name"
	default:
		return branch, nil
	}
	return "", fmt.Errorf("%s: %s. Write only the branch name on one line.", path, problem)
}

// Check the literal branch name under refs/heads using Git's refname rules.
func validPlanBranchName(branch string) bool {
	if branch == "HEAD" || strings.HasPrefix(branch, "-") || strings.HasSuffix(branch, ".") ||
		strings.Contains(branch, "..") || strings.Contains(branch, "@{") ||
		strings.ContainsFunc(branch, func(r rune) bool {
			return r <= ' ' || r == '\x7f' || strings.ContainsRune("~^:?*[\\", r)
		}) {
		return false
	}
	for part := range strings.SplitSeq(branch, "/") {
		if part == "" || strings.HasPrefix(part, ".") || strings.HasSuffix(part, ".lock") {
			return false
		}
	}
	return true
}

type planDirectoryScanError struct {
	kind  string
	cause error
}

func (e planDirectoryScanError) Error() string {
	return fmt.Sprintf("could not scan %s directory: %v", e.kind, e.cause)
}

func (e planDirectoryScanError) Unwrap() error { return e.cause }

func resolveIdentityBranch(root, namespace, branch string, id gitIdentity, forge *forgeIdentity, warn func(error), record bool) (map[string]any, error) {
	if warn == nil {
		warn = func(error) {}
	}
	readEntries := func(directory string) []os.DirEntry {
		entries, err := os.ReadDir(directory)
		if err != nil && !planPathAbsent(directory, err) {
			warn(planDirectoryScanError{"plan", err})
		}
		return entries
	}
	var candidates []string
	var directories []string
	for _, entry := range readEntries(namespace) {
		directories = append(directories, joinPlanPath(namespace, entry.Name()))
	}
	if forge != nil {
		oldRoot := forge.legacyRoot(root)
		for _, entry := range readEntries(oldRoot) {
			if strings.HasPrefix(entry.Name(), "PR-") {
				directories = append(directories, joinPlanPath(oldRoot, entry.Name()))
			}
		}
		entries := readEntries(root)
		for _, entry := range entries {
			if strings.HasPrefix(entry.Name(), "PR-"+forge.repo()+"-") {
				directories = append(directories, joinPlanPath(root, entry.Name()))
			}
		}
		for _, entry := range entries {
			if key, found := strings.CutPrefix(entry.Name(), "PR-"); found && linearKey.MatchString(key) {
				directories = append(directories, joinPlanPath(root, entry.Name()))
			}
		}
	}
	requested := pythonTrim(branch)
	for _, directory := range directories {
		info, err := os.Stat(directory)
		if err != nil {
			warn(fmt.Errorf("skipped inaccessible plan directory: %w", err))
			continue
		}
		if !info.IsDir() {
			continue
		}
		branchPath := joinPlanPath(directory, "BRANCH")
		if record {
			if err := recordRegular(root, branchPath); err != nil {
				if !errors.Is(err, os.ErrNotExist) {
					warn(err)
				}
				continue
			}
		}
		recorded, err := readPlanBranch(branchPath)
		if err != nil {
			warn(fmt.Errorf("skipped BRANCH file: %w", err))
			continue
		}
		if recorded == "" || recorded != requested {
			continue
		}
		headers, err := lookupPlanMetadata(root, joinPlanPath(directory, "README.md"), false, record)
		if err != nil {
			return nil, err
		}
		wrongID := headers["repo-id"] != "" && headers["repo-id"] != id.id
		if planParent(directory) != namespace {
			recorded := parseOptionalRemote(headers["repo"])
			if wrongID || recorded == nil || recorded.canonical() != forge.canonical() {
				continue
			}
		} else {
			if wrongID {
				return nil, errors.New(wrongPlanID)
			}
			issue := canonicalIssueDir.FindStringSubmatch(filepath.Base(directory))
			if forge != nil && issue != nil && !legacyIssueMatches(headers["issue"], issue[1], forge, headers["repo"]) {
				return nil, planIssueMismatch(headers, headers["issue"], issue[1], id.id, forge, nil)
			}
		}
		if !slices.Contains(candidates, directory) {
			candidates = append(candidates, directory)
		}
	}
	if len(candidates) != 1 {
		return nil, &branchLookupError{branch: branch, candidates: candidates}
	}
	found := candidates[0]
	source := "legacy"
	relative, err := filepath.Rel(ResolvedIdentityPath(namespace), ResolvedIdentityPath(found))
	if err == nil && relative != ".." && !strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
		source = "canonical"
	} else if forge != nil && ResolvedIdentityPath(planParent(found)) == ResolvedIdentityPath(forge.legacyRoot(root)) {
		source = "legacy-namespaced"
	}
	return map[string]any{"kind": "branch", "lane": "plan", "branch": requested,
		"path": found, "source": source, "identity": id.result(forge)}, nil
}

func resolveFastlaneBranch(root, namespace, branch string, id gitIdentity, forge *forgeIdentity, noLegacy bool, warn func(error), record bool) (map[string]any, error) {
	type location struct{ dir, source string }
	locations := []location{{joinPlanPath(namespace, "FASTLANE"), "canonical"}}
	if !noLegacy {
		if forge != nil {
			locations = append(locations, location{joinPlanPath(forge.legacyRoot(root), "FASTLANE"), "legacy-namespaced"})
		}
		locations = append(locations, location{joinPlanPath(root, "FASTLANE"), "legacy"})
	}
	var candidates []string
	var source string
	for _, location := range locations {
		entries, err := os.ReadDir(location.dir)
		if warn != nil && err != nil && !planPathAbsent(location.dir, err) {
			warn(planDirectoryScanError{"fast-lane", err})
		}
		for _, entry := range entries {
			stem, ok := strings.CutSuffix(entry.Name(), ".md")
			if !ok {
				continue
			}
			var issue []string
			linearNote := location.source == "legacy" && linearKey.MatchString(stem)
			switch location.source {
			case "canonical":
				if !planSlug.MatchString(stem) {
					continue
				}
				issue = canonicalIssueDir.FindStringSubmatch(stem)
			case "legacy-namespaced":
				issue = legacyFastlaneNumber.FindStringSubmatch(entry.Name())
				if issue == nil && !planSlug.MatchString(stem) {
					continue
				}
			case "legacy":
				if !linearNote {
					if forge == nil {
						continue
					}
					suffix, prefixed := strings.CutPrefix(stem, forge.repo()+"-")
					if !prefixed || !planSlug.MatchString(suffix) {
						continue
					}
					issue = canonicalIssueDir.FindStringSubmatch("issue-" + suffix)
				}
			}
			path := joinPlanPath(location.dir, entry.Name())
			headers, err := lookupPlanMetadata(root, path, true, record)
			if err != nil {
				if warn == nil {
					return nil, err
				}
				warn(fmt.Errorf("skipped unreadable fast-lane note: %w", err))
				continue
			}
			if headers["branch"] == "" || headers["branch"] != branch {
				continue
			}
			recorded := parseOptionalRemote(headers["repo"])
			repoID := headers["repo-id"]
			matchingForge := forge != nil && recorded != nil && recorded.canonical() == forge.canonical()
			linearByID := linearNote && repoID == id.id && (forge == nil || recorded == nil)
			if location.source != "canonical" && !matchingForge && !linearByID {
				continue
			}
			if forge != nil && recorded != nil && !matchingForge {
				if issue != nil {
					return nil, planIssueMismatch(headers, issueInHeaders(headers), issue[1], id.id, forge, recorded)
				}
				return nil, errWrongPlanIssue
			}
			if repoID != id.id && (repoID != "" || location.source == "canonical") {
				return nil, errors.New(wrongPlanID)
			}
			if issue != nil && !legacyIssueMatches(issueInHeaders(headers), issue[1], forge, headers["repo"]) {
				return nil, planIssueMismatch(headers, issueInHeaders(headers), issue[1], id.id, forge, recorded)
			}
			candidates = append(candidates, path)
			source = location.source
		}
	}
	if len(candidates) != 1 {
		return nil, &branchLookupError{branch: branch, candidates: candidates, fastlane: true}
	}
	return map[string]any{"kind": "branch", "lane": "fastlane", "branch": branch,
		"path": candidates[0], "source": source, "identity": id.result(forge)}, nil
}

type branchLookupError struct {
	branch     string
	candidates []string
	fastlane   bool
}

func (e *branchLookupError) Error() string {
	singular, plural := "plan directory", "plan directories"
	if e.fastlane {
		singular, plural = "fast-lane note", "fast-lane notes"
	}
	if len(e.candidates) == 0 {
		return fmt.Sprintf("No %s matches branch %s", singular, pythonRepr(e.branch))
	}
	return fmt.Sprintf("Ambiguous %s match branch %s: %s", plural, pythonRepr(e.branch), strings.Join(e.candidates, ", "))
}

func planParent(path string) string {
	volume := filepath.VolumeName(path)
	tail := path[len(volume):]
	if separator := strings.LastIndexByte(tail, byte(filepath.Separator)); separator >= 0 {
		if separator == 0 || (filepath.Separator == '/' && strings.HasPrefix(tail, "//") && separator == 1) {
			return volume + tail[:separator+1]
		}
		return volume + tail[:separator]
	}
	if volume != "" {
		return volume
	}
	return "."
}

// ResolvedIdentityPath resolves symlinks before cleaning parent path segments.
func ResolvedIdentityPath(path string) string {
	path = filepath.FromSlash(path)
	volume := filepath.VolumeName(path)
	if !filepath.IsAbs(path) {
		base, rest := ".", path
		if volume != "" {
			base, rest = volume+".", path[len(volume):]
		} else if after, ok := strings.CutPrefix(path, string(filepath.Separator)); ok {
			base, rest = string(filepath.Separator), after
		}
		// Resolve the anchor separately so Abs cannot fold ".." across a link.
		if absBase, err := filepath.Abs(base); err == nil {
			path = absBase + string(filepath.Separator) + rest
			volume = filepath.VolumeName(path)
		}
	}
	resolved := volume + string(filepath.Separator)
	for name := range strings.SplitSeq(path[len(volume):], string(filepath.Separator)) {
		candidate := filepath.Join(resolved, name)
		if actual, err := filepath.EvalSymlinks(candidate); err == nil {
			resolved = actual
		} else {
			resolved = candidate
		}
	}
	return resolved
}
