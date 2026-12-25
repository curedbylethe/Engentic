package workflow

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"

	"github.com/curedbylethe/Engentic/internal/fsx"
	"github.com/curedbylethe/Engentic/internal/repomap"
)

type RecordOptions struct {
	Summary                     string
	Check, Share                bool
	Research                    []string
	Keep, Replace, Omit, Reason string
}

type recordDocument struct {
	name, path, text, group string
}

type recordExclusion struct {
	name, reason string
}

type recordSelections struct {
	Values map[string]recordDecision `json:"values,omitempty"`
	Files  map[string]string         `json:"files,omitempty"`
}

type engineeringRecord struct {
	output, decisionsPath                  string
	docs                                   []recordDocument
	excluded                               []recordExclusion
	privacy                                recordPrivacy
	selections                             recordSelections
	status                                 StatusReport
	reviewOrder                            []orderedStatusReview
	stageStates                            map[string]string
	title, summary                         string
	changedFiles                           string
	summaryFile                            string
	repository, pr, prURL, issue, issueURL string
}

const recordPrivateNotice = "Private local record. Not checked for sharing."
const recordReadNotice = "Read the entire file before sharing. The privacy check cannot find every private fact."

func WriteRecord(repoRoot, selector string, options RecordOptions, out io.Writer) error {
	action, count := "", 0
	for _, item := range []struct{ action, value string }{
		{"keep", options.Keep}, {"replace", options.Replace}, {"omit", options.Omit},
	} {
		if item.value != "" {
			action = item.action
			count++
		}
	}
	reason := strings.TrimSpace(options.Reason)
	if count > 1 || (action != "") != (reason != "") || options.Check && options.Share ||
		action != "" && (options.Check || options.Share) {
		return errors.New("use one mode, and provide --reason with --keep, --replace, or --omit")
	}
	top, ok, err := gitWorktreeRoot(repoRoot)
	if err != nil {
		return err
	}
	if !ok {
		return errors.New("could not locate Git worktree")
	}
	root, err := DefaultPlanRoot()
	if err != nil {
		return err
	}
	record := engineeringRecord{privacy: recordPrivacy{
		origin: decisionOrigin(top), explained: map[string]bool{},
		findings: map[string]recordFinding{},
	}}
	checkPath := func(path, lane string) error {
		dir, stem := recordDestination(path, lane)
		metadata := metadataPath(path, lane)
		if err := recordRegular(root, metadata); err != nil {
			return err
		}
		if _, inside, err := gitWorktreeRoot(dir); err != nil || inside {
			return errors.New("record output must be outside a Git worktree")
		}
		record.output = filepath.Join(dir, stem+".eng.html")
		record.decisionsPath = filepath.Join(dir, stem+".record-decisions.json")
		if options.Share {
			// Remove any prior checked presentation before a new check can fail.
			if _, err := os.Lstat(record.output); err == nil {
				_, err = repomap.Write("<!doctype html><meta charset=utf-8><p>"+recordPrivateNotice+"</p>", "", record.output, true)
				return err
			} else if !errors.Is(err, os.ErrNotExist) {
				return err
			}
		}
		return nil
	}
	var issue, slug, branch string
	switch {
	case ValidateStatusSelector(selector, "") == nil:
		issue = selector
	case validPlanSlug(selector):
		slug = selector
	case validPlanBranchName(selector):
		branch = selector
	default:
		return errors.New("invalid issue reference, task slug, or branch")
	}
	record.status, err = inspectStatus(top, issue, slug, branch, checkPath, &record.reviewOrder)
	if errors.Is(err, errNoStatusTask) && slug != "" && validPlanBranchName(selector) {
		record.status, err = inspectStatus(top, "", "", selector, checkPath, &record.reviewOrder)
	}
	if err != nil {
		return err
	}
	record.selections = recordSelections{map[string]recordDecision{}, map[string]string{}}
	data, err := readRecordFile(root, record.decisionsPath)
	if err == nil {
		if err := json.Unmarshal([]byte(data), &record.selections); err != nil {
			return errors.New("invalid record decision file")
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if record.selections.Values == nil || record.selections.Files == nil {
		return errors.New("invalid record decision file")
	}
	for id, decision := range record.selections.Values {
		if !recordFindingID.MatchString(id) || decision.Category != strings.SplitN(id, ":", 2)[0] ||
			decision.Action != "keep" && decision.Action != "replace" || strings.TrimSpace(decision.Reason) == "" {
			return errors.New("invalid record decision")
		}
	}
	record.privacy.decisions = record.selections.Values
	if err := record.load(root, top, options); err != nil {
		return err
	}
	if action == "omit" && !slices.ContainsFunc(record.docs, func(doc recordDocument) bool { return doc.name == options.Omit }) {
		return errors.New("--omit requires a selected file from the preview")
	}

	colors, theme, err := repomap.Theme(top, "auto")
	if err != nil {
		return err
	}
	record.privacy.preview = !options.Share && !options.Check && action == ""
	record.prepare(!record.privacy.preview)
	page := record.render(colors, theme)
	if options.Share {
		// Catch credentials exposed only by formatting before publishing any page.
		record.privacy.finalCheck(page)
		if record.privacy.renderedKey {
			record.report(out)
			return errors.New("rendered record contains a credential; edit or omit the source")
		}
		// Publish only an unchecked candidate, then check the bytes on disk.
		if _, err := repomap.Write(page, "", record.output, true); err != nil {
			return err
		}
		written, err := readRecordFile(root, record.output)
		if err != nil {
			return err
		}
		if written != page {
			return errors.New("record changed before the final privacy check")
		}
		page = written
	}
	passed := record.privacy.finalCheck(page) && !record.privacy.unresolved()
	if record.privacy.preview && record.privacy.renderedKey {
		record.report(out)
		return errors.New("private preview contains a rendered credential; edit or omit the source")
	}
	if action != "" {
		if err := record.saveDecision(action, options, reason); err != nil {
			return err
		}
		fmt.Fprintln(out, "Saved record decision.")
		return nil
	}
	record.report(out)
	if options.Check || options.Share {
		if !passed {
			fmt.Fprintln(out, recordReadNotice)
			return errors.New("privacy check failed")
		}
	}
	if !options.Check {
		if options.Share {
			page = strings.Replace(page, recordNotice, "", 1)
			// Only replace the compiled footer text, never an occurrence in source prose.
			if footer := strings.LastIndex(page, "<footer>"); footer >= 0 {
				page = page[:footer] + strings.Replace(page[footer:], recordUncheckedCoverage, recordCheckedCoverage, 1)
			}
		}
		if _, err := repomap.Write(page, "", record.output, true); err != nil {
			return err
		}
		fmt.Fprintln(out, "Record:", record.output)
	}
	if options.Check || options.Share {
		fmt.Fprintln(out, "Privacy check passed.")
	}
	fmt.Fprintln(out, recordReadNotice)
	return nil
}

func recordDestination(path, lane string) (dir, stem string) {
	if lane == "fastlane" {
		return filepath.Dir(path), strings.TrimSuffix(filepath.Base(path), ".md")
	}
	return path, filepath.Base(path)
}

func recordRegular(root, path string) error {
	rel, err := filepath.Rel(root, path)
	if err != nil || !filepath.IsLocal(rel) {
		return errors.New("record file is outside the allowed folder")
	}
	parts := strings.Split(rel, string(filepath.Separator))
	for i := 0; i <= len(parts); i++ {
		current := filepath.Join(root, filepath.Join(parts[:i]...))
		info, err := os.Lstat(current)
		if err != nil {
			return err
		}
		if i == len(parts) && info.Mode().IsRegular() || i < len(parts) && info.IsDir() {
			continue
		}
		return fmt.Errorf("refusing symlink or special record path %q", current)
	}
	return nil
}

func readRecordFile(root, path string) (string, error) {
	if err := recordRegular(root, path); err != nil {
		return "", err
	}
	data, err := fsx.ReadRegular(path)
	if err != nil {
		return "", err
	}
	text := strings.ReplaceAll(string(data), "\r\n", "\n")
	if strings.ContainsRune(text, 0) || strings.ToValidUTF8(text, "") != text {
		return "", fmt.Errorf("invalid record text in %q", filepath.Base(path))
	}
	return text, nil
}

var recordPlanNames = []string{"README.md", "GAPS.md", "OPEN-QUESTIONS.md", "DEPENDENCIES.md", "HANDOFF.md"}
var recordFindingID = regexp.MustCompile(`^[a-z-]+:[0-9a-f]{64}$`)

func (r *engineeringRecord) load(root, repo string, options RecordOptions) error {
	task := r.status.Task
	dir, stem := recordDestination(task.Path, task.Lane)
	main := metadataPath(task.Path, task.Lane)
	index, err := readRecordFile(root, main)
	if err != nil {
		return err
	}
	add := func(name, path, group string) error {
		if reason, omit := r.selections.Files[name]; omit {
			r.excluded = append(r.excluded, recordExclusion{name, reason})
			return nil
		}
		text, err := readRecordFile(root, path)
		if err == nil {
			r.docs = append(r.docs, recordDocument{name, path, text, group})
		}
		return err
	}

	entries, err := os.ReadDir(dir)
	if err != nil {
		return err
	}
	prefix := "REVIEW-"
	if task.Lane == "fastlane" {
		prefix = stem + ".REVIEW-"
	}
	for _, entry := range entries {
		name := entry.Name()
		switch {
		case name == filepath.Base(main),
			task.Lane == "plan" && (slices.Contains(recordPlanNames, name) || planStageFilename.MatchString(name)):
			if err := add(name, filepath.Join(dir, name), "Plan"); err != nil {
				return err
			}
		case strings.HasPrefix(name, prefix) && reportSuffix.MatchString(strings.TrimPrefix(name, prefix)):
			if !slices.ContainsFunc(r.reviewOrder, func(review orderedStatusReview) bool { return review.name == name }) {
				if err := recordRegular(root, filepath.Join(dir, name)); err != nil {
					return err
				}
				r.excluded = append(r.excluded, recordExclusion{name, "review does not apply to this checkout"})
			}
		case name == filepath.Base(r.output), name == filepath.Base(r.decisionsPath):
		case task.Lane == "plan":
			r.excluded = append(r.excluded, recordExclusion{name, "outside the task file allowlist"})
		}
	}
	for _, review := range r.reviewOrder {
		name := review.name
		if err := add(name, filepath.Join(dir, name), "Reviews"); err != nil {
			return err
		}
	}

	namespace, err := ResolveNamespace(root, repo)
	if err != nil {
		return err
	}
	var linked []string
	for i, line := range strings.SplitN(index, "\n", 26) {
		if i >= 25 || recordFence(strings.TrimSpace(line)) != "" {
			break
		}
		value, ok := strings.CutPrefix(line, "Research:")
		slug := strings.TrimSpace(value)
		if ok && validPlanSlug(slug) && !slices.Contains(linked, slug) {
			linked = append(linked, slug)
		}
	}
	for _, slug := range options.Research {
		if !slices.Contains(linked, slug) {
			return errors.New("--research must name a report linked by the task")
		}
	}
	for _, slug := range linked {
		name := "RESEARCH/" + slug + ".md"
		switch {
		case slices.Contains(options.Research, slug):
			if err := add(name, filepath.Join(namespace, filepath.FromSlash(name)), "Research"); err != nil {
				return err
			}
		case r.selections.Files[name] != "":
			r.excluded = append(r.excluded, recordExclusion{name, r.selections.Files[name]})
		default:
			r.excluded = append(r.excluded, recordExclusion{name, "linked research was not selected"})
		}
	}
	const decisionsName = "DECISIONS.md"
	decisionPath := filepath.Join(namespace, decisionsName)
	data, err := readRecordFile(root, decisionPath)
	if err == nil {
		entries, _ := ParseDecisions(data)
		taskRef := stem
		if task.Issue != nil {
			taskRef = *task.Issue
		}
		keys, err := NormalizeDecisionTasks(repo, []string{taskRef})
		if err != nil {
			return err
		}
		var decisions strings.Builder
		sourceLines := strings.Split(data, "\n")
		line := 0
		for _, entry := range CurrentDecisions(entries) {
			if DecisionMatchesTask(entry, keys[0], taskRef) {
				decisions.WriteString(strings.Repeat("\n", entry.line-line))
				line = entry.line
				for selected := range strings.SplitSeq(strings.TrimSuffix(entry.Text, "\n"), "\n") {
					// The parser skips malformed headings. Preserve their line slots.
					for sourceLines[line] != selected {
						decisions.WriteByte('\n')
						line++
					}
					decisions.WriteString(selected)
					decisions.WriteByte('\n')
					line++
				}
			}
		}
		if decisions.Len() != 0 {
			if reason, omit := r.selections.Files[decisionsName]; omit {
				r.excluded = append(r.excluded, recordExclusion{decisionsName, reason})
			} else {
				r.docs = append(r.docs, recordDocument{decisionsName, decisionPath, decisions.String(), "Current decisions"})
			}
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	label := stem
	if task.Issue != nil {
		label = *task.Issue
	}
	r.title = "Task " + label
	for _, doc := range r.docs {
		if doc.path == main {
			title, summary := recordIntro(doc.text)
			if title != "" {
				r.title = strings.TrimSpace(strings.TrimPrefix(title, "Plan:"))
			}
			r.summary = summary
		}
	}
	if options.Summary != "" {
		absolute, err := filepath.Abs(options.Summary)
		if err != nil {
			return err
		}
		parent := filepath.Dir(absolute)
		// The explicitly supplied summary can be outside the plan. Refuse a
		// symlink at the file itself and use the explicitly chosen parent.
		r.summaryFile = filepath.Base(absolute)
		r.summary, err = readRecordFile(parent, absolute)
		if err != nil {
			return err
		}
		first, rest, _ := strings.Cut(strings.TrimSpace(r.summary), "\n")
		if title, ok := strings.CutPrefix(first, "# "); ok && strings.TrimSpace(title) != "" {
			r.title, r.summary = strings.TrimSpace(title), strings.TrimSpace(rest)
		}
		if len(strings.Fields(r.summary)) > 200 {
			return errors.New("author summary exceeds 200 words")
		}
	}
	if slices.ContainsFunc(r.docs, func(doc recordDocument) bool { return doc.path == main }) {
		r.setHeaderReferences(task)
	} else if origin := r.privacy.origin; origin != nil {
		r.repository = strings.Join(origin.parts, "/")
	}
	return nil
}

func (r *engineeringRecord) setHeaderReferences(task *StatusTask) {
	origin := r.privacy.origin
	if origin != nil {
		r.repository = strings.Join(origin.parts, "/")
	}
	set := func(ref string, pr bool) (label, link string) {
		parsed, err := parseForgeIssue(ref)
		if err != nil {
			if !pr && linearKey.MatchString(ref) {
				return ref, ""
			}
			return "", ""
		}
		forge := origin
		parts := parsed.parts
		if parsed.forge != nil {
			forge, parts = parsed.forge, parsed.forge.parts
		} else if len(parts) == 0 && origin != nil {
			parts = origin.parts
		}
		repository := strings.Join(parts, "/")
		label = "#" + parsed.number
		kind := "issues"
		if pr {
			label = "PR " + label
			kind = "pull"
		} else if repository != "" && repository != r.repository {
			label = repository + label
		}
		if forge != nil && forge.host == "github.com" && len(parts) == 2 {
			link = "https://github.com/" + repository + "/" + kind + "/" + parsed.number
		}
		return label, link
	}
	if task.PR != nil {
		r.pr, r.prURL = set(*task.PR, true)
	}
	if task.Issue != nil {
		r.issue, r.issueURL = set(*task.Issue, false)
	}
}

func (r *engineeringRecord) saveDecision(action string, options RecordOptions, reason string) error {
	for _, finding := range r.privacy.findings {
		if strings.Contains(decodeRecordValue(reason), finding.match.value) {
			return errors.New("a reason must not contain a finding value")
		}
	}
	if len(r.privacy.matches(decodeRecordValue(reason))) != 0 {
		return errors.New("a reason must not contain detected private data")
	}
	switch action {
	case "omit":
		r.selections.Files[options.Omit] = reason
	default:
		ids := strings.Split(options.Keep+options.Replace, ",")
		for _, id := range ids {
			finding, found := r.privacy.findings[id]
			if !found || finding.match.always {
				return errors.New("decision requires a current review finding ID")
			}
			r.selections.Values[id] = recordDecision{finding.match.kind, action, reason}
		}
	}
	data, err := json.MarshalIndent(r.selections, "", "  ")
	if err != nil {
		return err
	}
	return fsx.AtomicWrite(r.decisionsPath, append(data, '\n'), 0600)
}

func (r *engineeringRecord) report(out io.Writer) {
	if r.summaryFile != "" {
		fmt.Fprintf(out, "Included author summary %q\n", r.display(r.summaryFile))
	}
	for _, doc := range r.docs {
		fmt.Fprintf(out, "Included %q\n", r.display(doc.name))
	}
	for _, file := range r.excluded {
		fmt.Fprintf(out, "Excluded %q: %q\n", r.display(file.name), r.display(file.reason))
	}
	for _, id := range r.privacy.order {
		finding := r.privacy.findings[id]
		status := "needs review"
		if finding.match.always {
			status = "replaced"
			if finding.match.key {
				status += "; rotate or revoke the key or token stored in the source file"
			}
		} else if decision, ok := r.selections.Values[id]; ok {
			status = decision.Action + " — " + fmt.Sprintf("%q", r.display(decision.Reason))
		}
		fmt.Fprintf(out, "%q:%d %s %s [%s]\n", r.display(finding.file), finding.line, finding.match.kind, status, id)
	}
}

func (r *engineeringRecord) display(value string) string {
	// Even a name or decision reason in the local diagnostic is untrusted.
	p := recordPrivacy{origin: r.privacy.origin, skipIdentifiers: true, findings: map[string]recordFinding{}}
	return p.clean("", decodeRecordValue(value))
}
