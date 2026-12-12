package workflow

import (
	"errors"
	"fmt"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// DecisionsHeader opens every repository decision log.
const DecisionsHeader = "# Decisions"

var (
	decisionHeading    = regexp.MustCompile(`^## D-(\d+) \((\d{4}-\d{2}-\d{2})\): (.*)$`)
	decisionSupersedes = regexp.MustCompile(`^Supersedes:\s*(.*)$`)
	decisionRef        = regexp.MustCompile(`^D-(\d+)$`)
)

// Decision is one entry of the append-only repository decision log.
type Decision struct {
	ID         int
	Date       string
	Title      string
	Supersedes []int
	Text       string // the entry as written, heading included
}

// ParseDecisions reads entries and returns diagnostics for malformed lines.
func ParseDecisions(text string) ([]Decision, []string) {
	var entries []Decision
	var diagnostics []string
	lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
	if len(lines) == 0 || strings.TrimSpace(lines[0]) != DecisionsHeader {
		diagnostics = append(diagnostics, "first line must be '"+DecisionsHeader+"'")
	}
	for number, line := range lines {
		if strings.HasPrefix(line, "## ") {
			match := decisionHeading.FindStringSubmatch(line)
			if match == nil {
				diagnostics = append(diagnostics, fmt.Sprintf("line %d: heading must be '## D-<n> (<YYYY-MM-DD>): <title>'", number+1))
				continue
			}
			id, _ := strconv.Atoi(match[1])
			entry := Decision{ID: id, Date: match[2], Title: strings.TrimSpace(match[3])}
			if _, err := time.Parse(time.DateOnly, entry.Date); err != nil {
				diagnostics = append(diagnostics, fmt.Sprintf("D-%d: invalid date %s", id, entry.Date))
			}
			if entry.Title == "" {
				diagnostics = append(diagnostics, fmt.Sprintf("D-%d: empty title", id))
			}
			entries = append(entries, entry)
		} else if len(entries) > 0 {
			current := &entries[len(entries)-1]
			if match := decisionSupersedes.FindStringSubmatch(line); match != nil {
				for _, ref := range strings.Split(match[1], ",") {
					found := decisionRef.FindStringSubmatch(strings.TrimSpace(ref))
					if found == nil {
						diagnostics = append(diagnostics, fmt.Sprintf("D-%d: invalid Supersedes reference %q", current.ID, strings.TrimSpace(ref)))
						continue
					}
					target, _ := strconv.Atoi(found[1])
					current.Supersedes = append(current.Supersedes, target)
				}
			}
		}
		if len(entries) > 0 {
			entries[len(entries)-1].Text += line + "\n"
		}
	}
	return entries, diagnostics
}

// CheckDecisions validates the log: ids run 1..n in order, and each supersede
// link names an earlier entry that nothing else supersedes.
func CheckDecisions(text string) []string {
	entries, diagnostics := ParseDecisions(text)
	supersededBy := make(map[int]int)
	for index, entry := range entries {
		if entry.ID != index+1 {
			diagnostics = append(diagnostics, fmt.Sprintf("D-%d: expected D-%d; ids run 1..n in order with no gap or repeat", entry.ID, index+1))
		}
		for _, target := range entry.Supersedes {
			switch {
			case target < 1 || target >= entry.ID:
				diagnostics = append(diagnostics, fmt.Sprintf("D-%d: Supersedes D-%d, which is not an earlier entry", entry.ID, target))
			case supersededBy[target] != 0:
				diagnostics = append(diagnostics, fmt.Sprintf("D-%d: D-%d is already superseded by D-%d", entry.ID, target, supersededBy[target]))
			default:
				supersededBy[target] = entry.ID
			}
		}
	}
	return diagnostics
}

// CurrentDecisions returns the entries no later entry supersedes.
func CurrentDecisions(entries []Decision) []Decision {
	superseded := make(map[int]bool)
	for _, entry := range entries {
		for _, target := range entry.Supersedes {
			superseded[target] = true
		}
	}
	var current []Decision
	for _, entry := range entries {
		if !superseded[entry.ID] {
			current = append(current, entry)
		}
	}
	return current
}

// NewDecision is the content of an entry to append.
type NewDecision struct {
	Date, Title, Decision, Rejected, Evidence string
	Supersedes                                []int
}

// AppendDecision adds one entry at the end of the log at path, creating the
// file with its header when absent, and returns the new id. Existing bytes are
// never rewritten: the file is opened for append only.
func AppendDecision(path string, entry NewDecision) (int, error) {
	text, err := os.ReadFile(path)
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return 0, err
	}
	existing := string(text)
	if existing == "" {
		existing = DecisionsHeader + "\n"
	}
	if problems := CheckDecisions(existing); len(problems) > 0 {
		return 0, fmt.Errorf("decision log is invalid; fix it before appending: %s", strings.Join(problems, "; "))
	}
	entries, _ := ParseDecisions(existing)
	id := len(entries) + 1
	if strings.TrimSpace(entry.Title) == "" || strings.TrimSpace(entry.Decision) == "" {
		return 0, errors.New("title and decision are required")
	}
	if strings.ContainsAny(entry.Title, "\n\r") {
		return 0, errors.New("title must be one line")
	}
	if _, err := time.Parse(time.DateOnly, entry.Date); err != nil {
		return 0, fmt.Errorf("invalid date %q, want YYYY-MM-DD", entry.Date)
	}
	current := make(map[int]bool)
	for _, decision := range CurrentDecisions(entries) {
		current[decision.ID] = true
	}
	var refs []string
	for _, target := range entry.Supersedes {
		if !current[target] {
			return 0, fmt.Errorf("D-%d is not a current decision", target)
		}
		refs = append(refs, fmt.Sprintf("D-%d", target))
	}

	var out strings.Builder
	if len(text) == 0 {
		out.WriteString(DecisionsHeader + "\n")
	} else if !strings.HasSuffix(existing, "\n") {
		out.WriteString("\n")
	}
	fmt.Fprintf(&out, "\n## D-%d (%s): %s\n\n", id, entry.Date, strings.TrimSpace(entry.Title))
	if len(refs) > 0 {
		fmt.Fprintf(&out, "Supersedes: %s\n", strings.Join(refs, ", "))
	}
	fmt.Fprintf(&out, "Decision: %s\n", oneParagraph(entry.Decision))
	if strings.TrimSpace(entry.Rejected) != "" {
		fmt.Fprintf(&out, "Rejected: %s\n", oneParagraph(entry.Rejected))
	}
	if strings.TrimSpace(entry.Evidence) != "" {
		fmt.Fprintf(&out, "Evidence: %s\n", oneParagraph(entry.Evidence))
	}

	// shortcut: no lock; two sessions appending at once can repeat an id, which
	// CheckDecisions reports. Add a lock file if concurrent writers appear.
	file, err := os.OpenFile(path, os.O_WRONLY|os.O_APPEND|os.O_CREATE, 0o644)
	if err != nil {
		return 0, err
	}
	if _, err := file.WriteString(out.String()); err != nil {
		file.Close()
		return 0, err
	}
	return id, file.Close()
}

// oneParagraph keeps a field on its line so a value cannot inject a heading.
func oneParagraph(value string) string {
	return strings.Join(strings.Fields(value), " ")
}

// ResolveNamespace returns the repository's plan namespace directory under
// planRoot, which may not exist yet.
func ResolveNamespace(planRoot, repoRoot string) (string, error) {
	id, err := readGitIdentity(repoRoot)
	if err != nil {
		return "", err
	}
	return planNamespace(joinPlanPath(planRoot), id, false)
}
