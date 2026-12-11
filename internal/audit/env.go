package audit

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/pycompat"
	"github.com/curedbylethe/Engentic/internal/tabtext"
)

// EnvReport contains read-only observations about wok and the requested repositories.
type EnvReport struct {
	ReadOnly            bool      `json:"read_only"`
	Wok                 WokStatus `json:"wok"`
	Repos               []EnvRepo `json:"repos"`
	UpstreamProcessNote string    `json:"upstream_process_note"`
}

type WokStatus struct {
	Available   bool   `json:"available"`
	Online      bool   `json:"online"`
	Status      string `json:"status"`
	Suggestions string `json:"suggestions"`
}

type EnvRepo struct {
	Repo              string              `json:"repo"`
	Worktrees         []map[string]string `json:"worktrees"`
	ExtraWorktreeDirs []WorktreeDir       `json:"extra_worktree_dirs"`
	CodegraphIndex    bool                `json:"codegraph_index"`
	CodegraphLocks    []string            `json:"codegraph_locks"`
}

type WorktreeDir struct {
	Dir     string   `json:"dir"`
	Entries []string `json:"entries"`
}

// Environment audits repos, defaulting to the current directory when repos is empty.
func Environment(repos []string) (EnvReport, error) {
	if len(repos) == 0 {
		repos = []string{"."}
	}
	paths := make([]string, len(repos))
	for i, repo := range repos {
		path, err := resolveEnvRepo(repo)
		if err != nil {
			return EnvReport{}, err
		}
		paths[i] = path
	}

	wok, err := queryWok()
	if err != nil {
		return EnvReport{}, err
	}
	report := EnvReport{
		ReadOnly:            true,
		Wok:                 wok,
		Repos:               make([]EnvRepo, 0, len(paths)),
		UpstreamProcessNote: "Add new agent/MCP process-role heuristics upstream in watch-out-kitty/crates/syswatch-core/src/service_role.rs.",
	}
	for _, repo := range paths {
		entry, err := scanEnvRepo(repo)
		if err != nil {
			return EnvReport{}, err
		}
		report.Repos = append(report.Repos, entry)
	}
	return report, nil
}

func queryWok() (WokStatus, error) {
	path, err := auditLookPath("wok")
	if errors.Is(err, exec.ErrNotFound) {
		return WokStatus{Status: "wok binary not found on PATH"}, nil
	}
	if err != nil {
		return WokStatus{}, err
	}

	stdout, stderr, ok, err := envCommand(path, "status")
	if err != nil {
		return WokStatus{}, err
	}
	if !ok {
		if stderr == "" {
			stderr = stdout
		}
		status := pycompat.PythonTrim(stderr)
		if status == "" {
			status = "wok offline"
		}
		return WokStatus{Available: true, Status: status}, nil
	}
	status := WokStatus{Available: true, Online: true, Status: pycompat.PythonTrim(stdout)}
	stdout, stderr, ok, err = envCommand(path, "suggestions")
	if err != nil {
		return WokStatus{}, err
	}
	if ok {
		status.Suggestions = pycompat.PythonTrim(stdout)
	} else {
		status.Suggestions = pycompat.PythonTrim(stderr)
	}
	return status, nil
}

func scanEnvRepo(repo string) (EnvRepo, error) {
	entry := EnvRepo{
		Worktrees:         []map[string]string{},
		ExtraWorktreeDirs: []WorktreeDir{},
		CodegraphLocks:    []string{},
	}
	if repo != string(filepath.Separator) {
		entry.Repo = filepath.Base(repo)
	}
	cgDir := filepath.Join(repo, ".codegraph")
	if info, err := os.Stat(filepath.Join(cgDir, "codegraph.db")); err == nil {
		entry.CodegraphIndex = info.Mode().IsRegular()
	}
	if _, err := os.Stat(filepath.Join(repo, ".git")); errors.Is(err, os.ErrNotExist) || errors.Is(err, syscall.ENOTDIR) || errors.Is(err, syscall.ELOOP) {
		return entry, nil
	} else if err != nil {
		return entry, err
	}

	git, err := auditLookPath("git")
	if err != nil {
		return entry, err
	}
	stdout, _, ok, err := envCommand(git, "-C", repo, "worktree", "list", "--porcelain")
	if err != nil {
		return entry, err
	}
	if ok {
		lines, err := pycompat.SplitLines(stdout)
		if err != nil {
			return entry, err
		}
		fields := make(map[string]string)
		for _, line := range append(lines, "") {
			line = strings.TrimRight(line, "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")
			if pycompat.PythonTrim(line) == "" {
				if len(fields) != 0 {
					entry.Worktrees = append(entry.Worktrees, fields)
					fields = make(map[string]string)
				}
				continue
			}
			key, value, present := strings.Cut(line, " ")
			if !present {
				value = "true"
			}
			fields[key] = value
		}
	}

	for _, dir := range []string{".worktrees", "worktrees", ".claude/worktrees"} {
		path := filepath.Join(repo, dir)
		if info, err := os.Stat(path); err != nil || !info.IsDir() {
			continue
		}
		children, err := os.ReadDir(path)
		if err != nil {
			return entry, err
		}
		extra := WorktreeDir{Dir: dir}
		for _, child := range children {
			if name := child.Name(); !strings.HasPrefix(name, ".") {
				extra.Entries = append(extra.Entries, name)
			}
		}
		if len(extra.Entries) != 0 {
			entry.ExtraWorktreeDirs = append(entry.ExtraWorktreeDirs, extra)
		}
	}

	if children, err := os.ReadDir(cgDir); err == nil {
		for _, child := range children {
			name := child.Name()
			if strings.Contains(name, "lock") || strings.HasSuffix(name, ".pid") || strings.HasSuffix(name, ".sock") {
				entry.CodegraphLocks = append(entry.CodegraphLocks, name)
			}
		}
	}
	return entry, nil
}

// Resolve symlink targets before processing parent segments, even for missing paths.
func resolveEnvRepo(path string) (string, error) {
	separator := string(filepath.Separator)
	path = filepath.FromSlash(path)
	volume := filepath.VolumeName(path)
	if !filepath.IsAbs(path) {
		base, rest := ".", path
		if volume != "" {
			base, rest = volume+".", path[len(volume):]
		} else if after, ok := strings.CutPrefix(path, separator); ok {
			base, rest = separator, after
		}
		// Make only the anchor absolute so ".." cannot bypass a symlink.
		absolute, err := filepath.Abs(base)
		if err != nil {
			return "", err
		}
		path = absolute + separator + rest
		volume = filepath.VolumeName(path)
	}
	repo := volume + separator
	parts := strings.Split(path[len(volume):], separator)
	for hops := 0; len(parts) != 0; {
		part := parts[0]
		parts = parts[1:]
		if part == "" || part == "." {
			continue
		}
		if part == ".." {
			repo = filepath.Dir(repo)
			continue
		}
		next := filepath.Join(repo, part)
		target, err := os.Readlink(next)
		if err != nil {
			repo = next
			continue
		}
		hops++
		if hops > 255 {
			return "", fmt.Errorf("too many symlinks resolving %q", path)
		}
		target = filepath.FromSlash(target)
		if filepath.IsAbs(target) {
			volume := filepath.VolumeName(target)
			repo = volume + separator
			target = target[len(volume):]
		}
		parts = append(strings.Split(target, separator), parts...)
	}
	return repo, nil
}

func auditLookPath(name string) (string, error) {
	if _, set := os.LookupEnv("PATH"); set {
		return exec.LookPath(name)
	}
	// Match the Python reference's POSIX default search when PATH is absent.
	dirs := []string{"/bin", "/usr/bin"}
	if runtime.GOOS == "darwin" {
		dirs = []string{"/usr/bin", "/bin", "/usr/sbin", "/sbin"}
	}
	for _, dir := range dirs {
		if path, err := exec.LookPath(filepath.Join(dir, name)); err == nil {
			return path, nil
		}
	}
	return "", &exec.Error{Name: name, Err: exec.ErrNotFound}
}

func envCommand(path string, args ...string) (stdout, stderr string, ok bool, err error) {
	var out, diagnostics bytes.Buffer
	cmd := exec.Command(path, args...)
	cmd.Stdout = &out
	cmd.Stderr = &diagnostics
	runErr := cmd.Run()
	var exitErr *exec.ExitError
	if runErr != nil && !errors.As(runErr, &exitErr) {
		return "", "", false, runErr
	}
	if !utf8.Valid(out.Bytes()) || !utf8.Valid(diagnostics.Bytes()) {
		return "", "", false, fmt.Errorf("%s: invalid UTF-8 in output", filepath.Base(path))
	}
	return pycompat.NormalizeNewlines(out.String()), pycompat.NormalizeNewlines(diagnostics.String()), runErr == nil, nil
}

// WriteText writes the environment audit's human-readable report.
func (report EnvReport) WriteText(w io.Writer) error {
	var text strings.Builder
	fmt.Fprintf(&text, "== watch-out-kitty (wok) :: online=%s ==\n", envBool(report.Wok.Online))
	tw := tabtext.NewWriter(&text)
	fmt.Fprintf(tw, "  status\t%s\n", tabtext.Cell(report.Wok.Status))
	if report.Wok.Suggestions != "" {
		fmt.Fprintf(tw, "  suggestions\t%s\n", tabtext.Cell(report.Wok.Suggestions))
	}
	_ = tw.Flush() // strings.Builder writes cannot fail
	for _, repo := range report.Repos {
		fmt.Fprintf(&text, "\n== repo: %s ==\n", repo.Repo)
		tw := tabtext.NewWriter(&text)
		fmt.Fprintf(tw, "  linked worktrees\t%d\n", len(repo.Worktrees))
		for _, extra := range repo.ExtraWorktreeDirs {
			fmt.Fprintf(tw, "  worktree dir %s\t%s\n", tabtext.Cell(extra.Dir), tabtext.Cell(strings.Join(extra.Entries, ", ")))
		}
		locks := "none"
		if len(repo.CodegraphLocks) != 0 {
			quoted := make([]string, len(repo.CodegraphLocks))
			for i, name := range repo.CodegraphLocks {
				quoted[i] = pycompat.Repr(name)
			}
			locks = "[" + strings.Join(quoted, ", ") + "]"
		}
		fmt.Fprintf(tw, "  codegraph.db present\t%s\n", envBool(repo.CodegraphIndex))
		fmt.Fprintf(tw, "  locks\t%s\n", tabtext.Cell(locks))
		_ = tw.Flush() // strings.Builder writes cannot fail
	}
	_, err := io.WriteString(w, text.String())
	return err
}

func envBool(value bool) string {
	if value {
		return "True"
	}
	return "False"
}
