package workflow

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"slices"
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
	Tasks      []string
	Text       string // the entry as written, heading included
	line       int    // zero-based heading location
}

// ParseDecisions reads entries and returns diagnostics for malformed lines.
func ParseDecisions(text string) ([]Decision, []string) {
	var entries []Decision
	var diagnostics []string
	inFields := false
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
			entry := Decision{ID: id, line: number, Date: match[2], Title: strings.TrimSpace(match[3])}
			if _, err := time.Parse(time.DateOnly, entry.Date); err != nil {
				diagnostics = append(diagnostics, fmt.Sprintf("D-%d: invalid date %s", id, entry.Date))
			}
			if entry.Title == "" {
				diagnostics = append(diagnostics, fmt.Sprintf("D-%d: empty title", id))
			}
			entries = append(entries, entry)
			inFields = true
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
			if strings.HasPrefix(line, "Decision:") {
				inFields = false
			}
			if value, found := strings.CutPrefix(line, "Task:"); inFields && found {
				for ref := range strings.SplitSeq(value, ",") {
					if task := strings.TrimSpace(ref); task != "" {
						current.Tasks = append(current.Tasks, task)
					}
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

// DecisionMatchesTask accepts both the normalized reference and a literal
// selector because numeric selectors can also be saved task slugs.
func DecisionMatchesTask(entry Decision, normalized, literal string) bool {
	return slices.Contains(entry.Tasks, normalized) || slices.Contains(entry.Tasks, literal)
}

// NewDecision is the content of an entry to append.
type NewDecision struct {
	Date, Title, Decision, Rejected, Evidence string
	Supersedes                                []int
	Tasks                                     []string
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
	if len(entry.Tasks) > 0 {
		fmt.Fprintf(&out, "Task: %s\n", oneParagraph(strings.Join(entry.Tasks, ", ")))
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

const noDecisionTask = "none"

// NormalizeDecisionTasks accepts status selectors and stores issues in the plan
// header form. A bare issue stays bare when the checkout has no forge origin.
func NormalizeDecisionTasks(repoRoot string, values []string) ([]string, error) {
	if len(values) == 0 {
		return nil, nil
	}
	origin := decisionOrigin(repoRoot)
	var tasks []string
	for _, value := range values {
		task, err := normalizeDecisionIssue(value, origin)
		if err != nil {
			if !validPlanSlug(value) {
				return nil, fmt.Errorf("invalid task %q, want an issue reference or slug", value)
			}
			task = value
		}
		if !slices.Contains(tasks, task) {
			tasks = append(tasks, task)
		}
	}
	if len(tasks) > 1 && slices.Contains(tasks, noDecisionTask) {
		return nil, errors.New("--task none cannot be combined with another task")
	}
	return tasks, nil
}

func decisionOrigin(repoRoot string) *forgeIdentity {
	if origin := remoteForCheckout(repoRoot, nil); origin != nil {
		return parseOptionalRemote(*origin)
	}
	return nil
}

func normalizeDecisionIssue(value string, origin *forgeIdentity) (string, error) {
	if linear := pythonTrim(value); linearKey.MatchString(linear) {
		return linear, nil
	}
	issue, err := parseForgeIssue(value)
	if err != nil {
		return "", err
	}
	parts := issue.parts
	if issue.forge != nil {
		if origin != nil && issue.forge.host != origin.host {
			return issue.forge.canonical() + "#" + issue.number, nil
		}
		parts = issue.forge.parts
	} else if parts == nil && origin != nil {
		parts = origin.parts
	}
	return strings.Join(parts, "/") + "#" + issue.number, nil
}

// InferDecisionTask looks in both task lanes for the branch of this checkout.
// Skipped entries add detail when no task matches. A failed directory scan leaves the lookup inconclusive.
func InferDecisionTask(planRoot, repoRoot string) (string, error) {
	ref, ok, err := GitIdentityCommand(repoRoot, "symbolic-ref", "--quiet", "HEAD")
	if err != nil {
		return "", err
	}
	branch, local := strings.CutPrefix(ref, "refs/heads/")
	if !ok || !local || branch == "" {
		return "", errors.New("checkout has a detached HEAD")
	}

	origin := decisionOrigin(repoRoot)
	var task string
	var firstWarning, scanFailure error
	warn := func(err error) {
		if firstWarning == nil {
			firstWarning = err
		}
		if _, failed := err.(planDirectoryScanError); failed && scanFailure == nil {
			scanFailure = err
		}
	}
	for _, lane := range []string{"plan", "fastlane"} {
		resolved, err := ResolvePlanWithWarnings(planRoot, repoRoot, nil, "", branch, lane, "", false, false, warn)
		if scanFailure != nil {
			return "", scanFailure
		}
		if err != nil {
			var lookup *branchLookupError
			if errors.As(err, &lookup) && len(lookup.candidates) == 0 {
				continue
			}
			return "", err
		}

		path := resolved["path"].(string)
		metadata := metadataPath(path, lane)
		headers, err := readPlanHeaders(metadata)
		if err != nil {
			return "", err
		}
		if len(headers) == 0 && !identityFile(metadata) {
			return "", fmt.Errorf("missing task file %s", metadata)
		}
		if recorded := parseOptionalRemote(headers["repo"]); origin != nil && recorded != nil && recorded.canonical() != origin.canonical() {
			return "", errors.New("recorded task belongs to another repository")
		}
		stem := filepath.Base(path)
		if lane == "fastlane" {
			stem = strings.TrimSuffix(stem, ".md")
		}
		issue := issueInHeaders(headers)
		candidate, err := normalizeDecisionIssue(issue, origin)
		if issue == stem && validPlanSlug(stem) {
			candidate, err = stem, nil
		}
		if err != nil {
			// A fast-lane Source can be a free-text request.
			if headers["issue"] != "" {
				return "", fmt.Errorf("invalid issue in %s: %w", metadata, err)
			}
			if !validPlanSlug(stem) {
				return "", fmt.Errorf("task path %s has no issue reference or valid slug", path)
			}
			candidate = stem
		}
		if candidate == noDecisionTask {
			return "", errors.New("task name is reserved")
		}
		if task != "" && task != candidate {
			return "", errors.New("plan and fast-lane note name different tasks")
		}
		task = candidate
	}
	if task == "" {
		noMatch := fmt.Errorf("no plan or fast-lane note matches branch %q", branch)
		if firstWarning != nil {
			return "", fmt.Errorf("%s (%w)", noMatch, firstWarning)
		}
		return "", noMatch
	}
	return task, nil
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
