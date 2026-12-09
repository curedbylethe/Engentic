package workflow

import (
	"bytes"
	"fmt"
	"io"
	"math"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/pycompat"
)

// citationPattern matches `owner/repo@<sha>:<path>#L<a>[-L<b>]` citations. A bare
// `owner/repo@<sha>` without a path is not a citation.
var citationPattern = regexp.MustCompile(
	"(?P<repo>[A-Za-z0-9_.\\-]+/[A-Za-z0-9_.\\-]+)" +
		"@(?P<sha>[0-9a-fA-F]{7,40})" +
		":(?P<path>[^\\s`#<>()\\[\\]]+)" +
		"(?:#L(?P<start>[0-9]+)(?:-L(?P<end>[0-9]+))?)?",
)

// Citation is one pinned source reference in a Markdown report.
type Citation struct {
	Repo  string
	SHA   string
	Path  string
	Start *int
	End   *int
}

// Label renders the citation as it was written, for reports.
func (c Citation) Label() string {
	label := c.Repo + "@" + c.SHA + ":" + c.Path
	if c.Start != nil {
		label += fmt.Sprintf("#L%d", *c.Start)
		if c.End != nil {
			label += fmt.Sprintf("-L%d", *c.End)
		}
	}
	return label
}

// FindCitations returns unique citations in first-appearance order.
func FindCitations(text string) []Citation {
	// Go's \s is ASCII-only; Python ends the path at any Unicode space.
	// Normalize those spaces first, or a second citation after one is
	// swallowed into the first path.
	normalized := strings.Map(func(r rune) rune {
		if pycompat.PythonSpace(r) {
			return ' '
		}
		return r
	}, text)
	var ordered []Citation
	seen := map[string]bool{}
	for _, match := range citationPattern.FindAllStringSubmatch(normalized, -1) {
		path := match[citationPattern.SubexpIndex("path")]
		cite := Citation{
			Repo: match[citationPattern.SubexpIndex("repo")],
			SHA:  strings.ToLower(match[citationPattern.SubexpIndex("sha")]),
			// Trailing sentence punctuation is not part of a path.
			Path: strings.TrimRight(path, ".,;:-"),
		}
		if raw := match[citationPattern.SubexpIndex("start")]; raw != "" {
			cite.Start = citationLine(raw)
		}
		if raw := match[citationPattern.SubexpIndex("end")]; raw != "" {
			cite.End = citationLine(raw)
		}
		key := cite.Label()
		if seen[key] {
			continue
		}
		seen[key] = true
		ordered = append(ordered, cite)
	}
	return ordered
}

// citationLine parses a line number, clamping a number too large for an int so
// that it still fails as past the end of the file instead of vanishing.
func citationLine(raw string) *int {
	value, err := strconv.Atoi(raw)
	if err != nil {
		value = math.MaxInt
	}
	return &value
}

// ParseCheckouts reads repeated `OWNER/REPO=PATH` specifications.
func ParseCheckouts(specs []string) (map[string]string, error) {
	checkouts := map[string]string{}
	for _, spec := range specs {
		repo, path, found := strings.Cut(spec, "=")
		if !found || repo == "" || path == "" {
			return nil, fmt.Errorf("--checkout expects OWNER/REPO=PATH, got '%s'", spec)
		}
		checkouts[repo] = path
	}
	return checkouts, nil
}

// CheckCitation returns a state in ok, fail, or unchecked and a message.
func CheckCitation(c Citation, checkouts map[string]string) (string, string) {
	checkout, known := checkouts[c.Repo]
	if !known {
		return "unchecked", fmt.Sprintf("no --checkout given for %s", c.Repo)
	}
	if err := gitIn(checkout, "cat-file", "-e", c.SHA+"^{commit}"); err != nil {
		return "unchecked", fmt.Sprintf("revision %s is unavailable in %s", c.SHA, c.Repo)
	}
	count, problem := blobLineCount(checkout, c.SHA, c.Path)
	if problem != "" {
		return "fail", fmt.Sprintf("cannot read %s at %s: %s", c.Path, c.SHA, problem)
	}
	if c.Start == nil {
		return "ok", fmt.Sprintf("file exists (%d lines)", count)
	}
	if *c.Start < 1 {
		return "fail", "line numbers start at 1"
	}
	limit := *c.Start
	if c.End != nil {
		if *c.End < *c.Start {
			return "fail", fmt.Sprintf("range L%d-L%d ends before it starts", *c.Start, *c.End)
		}
		limit = *c.End
	}
	if limit > count {
		return "fail", fmt.Sprintf("line %d is past the end of the file (%d lines)", limit, count)
	}
	return "ok", fmt.Sprintf("line %d of %d", limit, count)
}

// VerifyCitations checks a report and prints one line per non-ok citation.
// Exit codes match the Python reference: 0 clean, 1 failed citation, 2 bad input.
func VerifyCitations(reportPath string, checkouts map[string]string, stdout, stderr io.Writer) int {
	if reportPath == "" {
		reportPath = "."
	}
	info, err := os.Stat(reportPath)
	if err != nil || info.IsDir() {
		fmt.Fprintf(stderr, "not a file: %s\n", reportPath)
		return 2
	}
	data, err := os.ReadFile(reportPath)
	if err != nil {
		fmt.Fprintf(stderr, "not a file: %s\n", reportPath)
		return 2
	}
	citations := FindCitations(string(data))
	if len(citations) == 0 {
		fmt.Fprintf(stdout, "no pinned citations found in %s\n", reportPath)
		return 0
	}
	states := map[string]int{}
	for _, cite := range citations {
		state, message := CheckCitation(cite, checkouts)
		states[state]++
		if state != "ok" {
			fmt.Fprintf(stdout, "%s: %s: %s\n", state, cite.Label(), message)
		}
	}
	checked := states["ok"] + states["fail"]
	fmt.Fprintf(stdout, "%d checked (%d failed), %d unchecked, %d total\n",
		checked, states["fail"], states["unchecked"], len(citations))
	if states["fail"] != 0 {
		return 1
	}
	return 0
}

func blobLineCount(checkout, sha, path string) (int, string) {
	command := exec.Command("git", "-C", checkout, "show", sha+":"+path)
	var stderr bytes.Buffer
	command.Stderr = &stderr
	output, err := command.Output()
	if err != nil {
		if detail := strings.TrimSpace(stderr.String()); detail != "" {
			// Split on CRLF too, so a carriage return never leaks into the message.
			return 0, strings.Split(strings.ReplaceAll(detail, "\r\n", "\n"), "\n")[0]
		}
		if exit, ok := err.(*exec.ExitError); ok {
			return 0, fmt.Sprintf("git exited %d", exit.ExitCode())
		}
		return 0, err.Error()
	}
	return lineCount(output), ""
}

func lineCount(data []byte) int {
	if len(data) == 0 {
		return 0
	}
	lines, _ := pycompat.SplitLines(strings.ToValidUTF8(string(data), "\uFFFD"))
	return len(lines)
}

func gitIn(repoRoot string, args ...string) error {
	return exec.Command("git", append([]string{"-C", repoRoot}, args...)...).Run()
}
