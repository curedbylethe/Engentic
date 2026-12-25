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
	"unicode"
)

type StatusReport struct {
	SchemaVersion int            `json:"schema_version"`
	Checkout      StatusCheckout `json:"checkout"`
	Task          *StatusTask    `json:"task"`
	Review        *StatusReview  `json:"review"`
	Candidates    []string       `json:"candidates"`
	Unreadable    []string       `json:"unreadable"`
}

type StatusCheckout struct {
	Branch *string `json:"branch"`
	Head   string  `json:"head"`
	Dirty  bool    `json:"dirty"`
}

type StatusTask struct {
	Lane          string   `json:"lane"`
	Issue         *string  `json:"issue"`
	Path          string   `json:"path"`
	Branch        *string  `json:"branch"`
	BranchMatches *bool    `json:"branch_matches"`
	PR            *string  `json:"pr"`
	PlanErrors    []string `json:"plan_errors"`
}

type StatusReview struct {
	Reports             int      `json:"reports"`
	Latest              *string  `json:"latest"`
	Head                *string  `json:"head"`
	CommitsSince        *int     `json:"commits_since"`
	RemediationRecorded *bool    `json:"remediation_recorded"`
	Blocking            *int     `json:"blocking"`
	CriteriaNotMet      *int     `json:"criteria_not_met"`
	RecordedFixes       *int     `json:"recorded_fixes"`
	RecordedNotFixed    *int     `json:"recorded_not_fixed"`
	ChangedFiles        []string `json:"changed_files"`
}

var statusCommit = regexp.MustCompile(`^[0-9a-f]{40}([0-9a-f]{24})?$`)
var statusPRPath = regexp.MustCompile(`/(pulls?|-/merge_requests)/[0-9]+/?$`)
var reportSuffix = regexp.MustCompile(`^[0-9a-f]{4,64}\.md$`)
var statusCountDigits = regexp.MustCompile(`^[0-9]+$`)
var statusListMarker = regexp.MustCompile(`^(?:[-+*]|[0-9]+[.)])[ \t]+`)
var statusFence = regexp.MustCompile("^(?:```+|~~~+)")
var statusOutcomeLabel = regexp.MustCompile(`(?i)^(?:\*\*|__)?status(?:\*\*|__)?: *(?:\*\*|__)?`)

// ValidateStatusSelector checks selector syntax before inspecting a worktree.
func ValidateStatusSelector(issue, slug string) error {
	if issue != "" && !linearKey.MatchString(pythonTrim(issue)) {
		_, err := parseForgeIssue(issue)
		return err
	}
	if slug != "" && !validPlanSlug(slug) {
		return fmt.Errorf("unsafe or invalid slug %q", slug)
	}
	return nil
}

var errNoStatusTask = errors.New("no recorded task matches the selector")

// InspectStatus uses one worktree snapshot for task identity and review ancestry.
func InspectStatus(repoRoot, issue, slug, branch string) (StatusReport, error) {
	return inspectStatus(repoRoot, issue, slug, branch, nil, nil)
}

func inspectStatus(repoRoot, issue, slug, branch string, checkPath func(string, string) error, order *[]orderedStatusReview) (StatusReport, error) {
	out := StatusReport{SchemaVersion: 1, Candidates: []string{}, Unreadable: []string{}}
	top, ok, err := gitWorktreeRoot(repoRoot)
	if err != nil {
		return out, err
	}
	if !ok {
		return out, errors.New("could not locate Git worktree")
	}
	repoRoot = top
	snapshot, err := statusSnapshot(repoRoot)
	if err != nil {
		return out, err
	}
	for line := range strings.SplitSeq(snapshot, "\x00") {
		switch {
		case strings.HasPrefix(line, "# branch.oid "):
			out.Checkout.Head = strings.TrimPrefix(line, "# branch.oid ")
		case strings.HasPrefix(line, "# branch.head "):
			if name := strings.TrimPrefix(line, "# branch.head "); name != "(detached)" {
				out.Checkout.Branch = &name
			}
		case line != "" && !strings.HasPrefix(line, "# "):
			out.Checkout.Dirty = true
		}
		if out.Checkout.Dirty {
			break
		}
	}
	if !statusCommit.MatchString(out.Checkout.Head) {
		return out, errors.New("worktree has no usable HEAD commit")
	}

	explicit := issue != "" || slug != "" || branch != ""
	if !explicit && out.Checkout.Branch != nil {
		branch = *out.Checkout.Branch
	}
	if issue == "" && slug == "" && branch == "" {
		return out, nil
	}
	planRoot, err := DefaultPlanRoot()
	if err != nil {
		return out, err
	}
	scanFailed := false
	warn := func(err error) {
		if _, failedScan := err.(planDirectoryScanError); failedScan {
			scanFailed = true
		}
		out.Unreadable = append(out.Unreadable, err.Error())
	}
	for _, lane := range []string{"plan", "fastlane"} {
		resolved, err := resolvePlanAt(planRoot, repoRoot, nil, issue, branch, lane, slug, false, false, warn, out.Checkout.Head, checkPath != nil)
		if err != nil {
			var lookup *branchLookupError
			var identityErr identityLookupError
			switch {
			case errors.As(err, &identityErr):
				return out, errors.New(identityErr.message)
			case errors.As(err, &lookup):
				if len(lookup.candidates) == 0 {
					continue
				}
				out.Candidates = lookup.candidates
			case errors.Is(err, errWrongPlanIssue):
				return out, errors.New("recorded task belongs to another repository")
			}
			return out, err
		}
		if resolved["matches_remote"] == false {
			return out, errors.New("requested task belongs to another repository")
		}
		path := resolved["path"].(string)
		info, err := os.Stat(path)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return out, err
		}
		if lane == "plan" && !info.IsDir() || lane == "fastlane" && !info.Mode().IsRegular() {
			return out, fmt.Errorf("invalid %s path %s", lane, path)
		}
		if checkPath != nil {
			if err := checkPath(path, lane); err != nil {
				return out, err
			}
		}
		headers, err := lookupPlanMetadata(planRoot, metadataPath(path, lane), lane == "fastlane", checkPath != nil)
		if err != nil {
			return out, err
		}
		identity, _ := resolved["identity"].(map[string]any)
		if identity == nil {
			// The legacy Linear selector pre-dates Git-scoped resolution.
			id, err := readGitIdentityAt(repoRoot, out.Checkout.Head)
			if err != nil {
				var identityErr identityLookupError
				if errors.As(err, &identityErr) {
					return out, errors.New(identityErr.message)
				}
				return out, err
			}
			var forge *forgeIdentity
			if origin := remoteForCheckout(repoRoot, nil); origin != nil {
				forge = parseOptionalRemote(*origin)
			}
			identity = id.result(forge)
		}
		origin, _ := identity["canonical_id"].(string)
		recordedRepo := parseOptionalRemote(headers["repo"])
		if origin != "" && recordedRepo != nil && recordedRepo.canonical() != origin {
			return out, errors.New("recorded task belongs to another repository")
		}
		recordedID := headers["repo-id"]
		if recordedID != "" && recordedID != identity["repo_id"] {
			return out, errors.New(wrongPlanID)
		}
		if resolved["kind"] == "linear" && recordedID == "" && (origin == "" || recordedRepo == nil) {
			return out, errors.New("legacy task has no matching Repo-ID or Repo")
		}
		task := &StatusTask{Lane: lane, Path: path, PR: statusPR(headers["pr"])}
		recordedIssue := issueInHeaders(headers)
		if _, err := parseForgeIssue(recordedIssue); err == nil || linearKey.MatchString(recordedIssue) {
			task.Issue = &recordedIssue
		}
		recordedBranch := headers["branch"]
		if lane == "plan" {
			branchPath := joinPlanPath(path, "BRANCH")
			if checkPath != nil {
				if err := recordRegular(planRoot, branchPath); err != nil && !errors.Is(err, os.ErrNotExist) {
					return out, err
				}
			}
			recordedBranch, err = readPlanBranch(branchPath)
			if err != nil {
				warn(err)
			}
			if checkPath == nil {
				task.PlanErrors = CheckPlan(path, repoRoot)
				if task.PlanErrors == nil {
					task.PlanErrors = []string{}
				}
			}
		}
		task.Branch = statusString(recordedBranch)
		if task.Branch != nil {
			matches := out.Checkout.Branch != nil && *task.Branch == *out.Checkout.Branch
			task.BranchMatches = &matches
		}
		out.Task = task
		out.Review, err = statusReview(repoRoot, out.Checkout.Head, task, headers, warn, order, planRoot)
		return out, err
	}
	if scanFailed {
		return out, errors.New("task lookup could not inspect all plan directories")
	}
	if branch != "" {
		// With no forge origin, branch lookup may never enumerate the root.
		if _, err := os.ReadDir(planRoot); err != nil && !planPathAbsent(planRoot, err) {
			return out, planDirectoryScanError{"plan root", err}
		}
	}
	if explicit {
		return out, errNoStatusTask
	}
	return out, nil
}

func statusSnapshot(repoRoot string) (string, error) {
	// Git status can execute configured clean filters while checking a file.
	// GIT_CONFIG redirects the config query but Git status ignores it.
	env := slices.DeleteFunc(os.Environ(), func(entry string) bool {
		name, _, _ := strings.Cut(entry, "=")
		return strings.EqualFold(name, "GIT_CONFIG")
	})
	keys, _, err := gitIdentityCommand(repoRoot, env, "config", "--null", "--name-only", "--get-regexp",
		`^filter\..*\.(clean|process|required)$`)
	if err != nil {
		return "", err
	}
	args := []string{"-c", "core.fsmonitor=false"}
	env = append(env, "ENGENTIC_STATUS_FILTER_EMPTY=", "ENGENTIC_STATUS_FILTER_FALSE=false")
	for key := range strings.SplitSeq(keys, "\x00") {
		if key == "" {
			continue
		}
		value, envKey := "", "ENGENTIC_STATUS_FILTER_EMPTY"
		if strings.HasSuffix(key, ".required") {
			value, envKey = "false", "ENGENTIC_STATUS_FILTER_FALSE"
		}
		if strings.Contains(key, "=") {
			args = append(args, "--config-env="+key+"="+envKey)
		} else {
			args = append(args, "-c", key+"="+value)
		}
	}
	snapshot, ok, err := gitIdentityCommand(repoRoot, env, append(args, "status", "--porcelain=v2", "-z", "--branch",
		"--no-ahead-behind", "--untracked-files=normal", "--ignore-submodules=dirty")...)
	if err == nil && !ok {
		err = errors.New("could not inspect Git worktree")
	}
	return snapshot, err
}

func statusPR(value string) *string {
	if end := strings.IndexFunc(value, func(r rune) bool {
		return unicode.IsSpace(r) || r == ',' || r == ';'
	}); end >= 0 {
		value = value[:end]
	}
	if !strings.Contains(value, "://") {
		value = strings.TrimSuffix(value, ".")
	}
	ref, err := parseForgeIssue(value)
	if err != nil {
		return nil
	}
	if strings.HasPrefix(value, "#") || ref.parts != nil {
		return &value
	}
	if ref.forge != nil {
		_, _, _, path, _ := splitForgeURL(value)
		if statusPRPath.MatchString(path) {
			return &value
		}
	}
	return nil
}

func statusString(value string) *string {
	if value == "" {
		return nil
	}
	return &value
}

type orderedStatusReview struct {
	name     string
	distance int
	date     time.Time
}

func statusReview(repoRoot, head string, task *StatusTask, metadata map[string]string, warn func(error), order *[]orderedStatusReview, planRoot string) (*StatusReview, error) {
	dir, prefix := task.Path, "REVIEW-"
	if task.Lane == "fastlane" {
		dir, prefix = filepath.Dir(task.Path), strings.TrimSuffix(filepath.Base(task.Path), ".md")+".REVIEW-"
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	review := &StatusReview{}
	var ordered []orderedStatusReview
	var latestDate time.Time
	var latestFields map[string]string
	var latestBody string
	for _, entry := range entries {
		suffix, found := strings.CutPrefix(entry.Name(), prefix)
		if !found || !reportSuffix.MatchString(suffix) || entry.IsDir() {
			continue
		}
		review.Reports++
		path := filepath.Join(dir, entry.Name())
		if !identityFile(path) {
			warn(fmt.Errorf("skipped unreadable review %s", path))
			continue
		}
		var data string
		var err error
		if order != nil {
			data, err = readRecordFile(planRoot, path)
		} else {
			data, err = readWorkflowText(path)
		}
		if err != nil {
			warn(err)
			continue
		}
		fields, body := statusReviewFields(data)
		reviewed := fields["head"]
		if !statusCommit.MatchString(reviewed) || !strings.HasPrefix(reviewed, strings.TrimSuffix(suffix, ".md")) {
			continue
		}
		if task.Lane == "fastlane" && !statusNoteReviewMatches(fields, metadata) {
			continue
		}

		distance := 0
		if reviewed != head {
			_, ancestor, err := GitIdentityCommand(repoRoot, "merge-base", "--is-ancestor", reviewed, head)
			if err != nil {
				return nil, err
			}
			if !ancestor {
				continue
			}
			count, ok, err := GitIdentityCommand(repoRoot, "rev-list", "--count", reviewed+".."+head)
			distance, _ = strconv.Atoi(count)
			if err != nil || !ok || distance < 1 {
				return nil, fmt.Errorf("could not count commits since review %s", entry.Name())
			}
		}
		date, _ := time.Parse(time.DateOnly, fields["date"])
		if order != nil {
			ordered = append(ordered, orderedStatusReview{entry.Name(), distance, date})
		}
		if review.CommitsSince != nil && (distance > *review.CommitsSince ||
			distance == *review.CommitsSince && !date.After(latestDate)) {
			continue
		}
		latestDate = date
		latestFields, latestBody = fields, body
		name := entry.Name()
		review.Latest, review.Head, review.CommitsSince = &name, &reviewed, &distance
	}
	if order != nil {
		slices.SortStableFunc(ordered, func(a, b orderedStatusReview) int {
			if a.distance != b.distance {
				return a.distance - b.distance
			}
			return b.date.Compare(a.date)
		})
		*order = append(*order, ordered...)
	}
	if review.Latest == nil {
		return review, nil
	}
	addressed, fixes, notFixed := statusReviewOutcomes(latestBody)
	review.RemediationRecorded, review.RecordedFixes, review.RecordedNotFixed = &addressed, &fixes, &notFixed
	review.Blocking = statusReviewCount(latestFields["blocking"])
	review.CriteriaNotMet = statusReviewCount(latestFields["criteria_not_met"])
	review.ChangedFiles = []string{}
	if *review.CommitsSince != 0 {
		paths, ok, err := gitIdentityCommand(repoRoot, nil, "diff-tree", "-r", "--name-only", "-z",
			"--ignore-submodules=none", *review.Head, head, "--")
		if err != nil || !ok {
			review.ChangedFiles = nil
			warn(fmt.Errorf("could not list changed files since review %s", *review.Latest))
			return review, nil
		}
		for path := range strings.SplitSeq(paths, "\x00") {
			if path != "" {
				review.ChangedFiles = append(review.ChangedFiles, path)
			}
		}
	}
	return review, nil
}

func statusReviewFields(data string) (map[string]string, string) {
	data, ok := strings.CutPrefix(data, "---\n")
	if !ok {
		return nil, ""
	}
	fields := make(map[string]string)
	for line := range strings.SplitSeq(data, "\n") {
		data = strings.TrimPrefix(data, line+"\n")
		if line == "---" {
			return fields, data
		}
		if key, value, ok := strings.Cut(line, ":"); ok {
			value = strings.TrimSpace(value)
			if key != "blocking" && key != "criteria_not_met" {
				value = strings.Trim(value, "\"'")
			}
			fields[key] = value
		}
	}
	return nil, ""
}

func statusReviewCount(value string) *int {
	if !statusCountDigits.MatchString(value) {
		return nil
	}
	count, err := strconv.Atoi(value)
	if err != nil {
		return nil
	}
	return &count
}

func statusReviewOutcomes(body string) (addressed bool, fixes, notFixed int) {
	var fence string
	for line := range strings.SplitSeq(body, "\n") {
		line = strings.TrimSpace(line)
		// Preserve the legacy heading check for remediation_recorded.
		if line == "## Addressed" {
			addressed = true
		}
		line = statusListMarker.ReplaceAllString(line, "")
		if fence != "" {
			if strings.HasPrefix(line, fence) && strings.TrimSpace(strings.TrimLeft(line, fence[:1])) == "" {
				fence = ""
			}
			continue
		}
		if marker := statusFence.FindString(line); marker != "" &&
			(marker[0] == '~' || !strings.ContainsRune(line[len(marker):], '`')) {
			fence = marker
			continue
		}
		label := statusOutcomeLabel.FindString(line)
		if label == "" {
			continue
		}
		value := strings.ToLower(strings.TrimSpace(line[len(label):]))
		switch {
		case strings.HasPrefix(value, "fixed"), strings.HasPrefix(value, "already fixed"),
			strings.HasPrefix(value, "verified in working tree"):
			fixes++
		case strings.HasPrefix(value, "deferred"), strings.HasPrefix(value, "disagreed"),
			strings.HasPrefix(value, "not reproducible"):
			notFixed++
		}
	}
	return addressed, fixes, notFixed
}

func statusNoteReviewMatches(fields, note map[string]string) bool {
	if fields["branch"] != note["branch"] {
		return false
	}
	if strings.EqualFold(fields["repo"], note["repo"]) {
		return true
	}
	forge := parseOptionalRemote(note["repo"])
	if forge == nil {
		return false
	}
	if recorded := parseOptionalRemote(fields["repo"]); recorded != nil {
		return recorded.canonical() == forge.canonical()
	}
	return strings.EqualFold(fields["repo"], strings.Join(forge.parts, "/"))
}
