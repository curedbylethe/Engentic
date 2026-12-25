package workflow

import (
	"fmt"
	"maps"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/pycompat"
)

// Python's regex whitespace and word classes include Unicode characters.
const planWhitespace = "[" + pythonWhitespace + "]"
const planNonWord = `[^\pL\pN_]`

var namespaceDir = regexp.MustCompile(`-[0-9a-f]{12}$`)

var (
	planStageFilename = regexp.MustCompile(`^STAGE-(\p{Nd}{2})-[A-Za-z0-9][A-Za-z0-9._-]*\.md$`)
	planStageToken    = regexp.MustCompile(`(?i)^(?:stage(?:-|` + planWhitespace + `)*)?(\p{Nd}+)(?:-[A-Za-z0-9İı._-]+(?:\.md)?)?$`)
	planStagePrefix   = regexp.MustCompile(`(?i)^stages?` + planWhitespace + `+(.+)$`)
	planDigits        = regexp.MustCompile(`^\p{Nd}+$`)
	planRequire       = regexp.MustCompile(`(?i)(?:^|[;\n])` + planWhitespace + `*\*?\*?requ[iİı]res:\*?\*?` + planWhitespace + `*([^\n;]+)`)
	planRequiredBy    = regexp.MustCompile(`(?i)(?:^|[;\n])` + planWhitespace + `*\*?\*?requ[iİı]red by:\*?\*?` + planWhitespace + `*([^\n;]+)`)
	planDepSeparator  = regexp.MustCompile(`(?i),|and`)

	planGapsNone      = regexp.MustCompile(`(?im)^gaps:[ \t]*none\.?[ \t]*$`)
	planQuestionsNone = regexp.MustCompile(`(?im)^open quest[iİı]ons:[ \t]*none\.?[ \t]*$`)
	planRepoID        = regexp.MustCompile(`^[0-9a-f]{40}$`)
	planStageSection  = regexp.MustCompile(`(?im)^#+` + planWhitespace + `+.*stages?(?:$|[^\pL\pN_])`)
	planOmitted       = planWordPattern(`(?i:om[iİı]tted|om[iİı]t|none|not needed|no prerequ[iİı]s[iİı]tes)`)
	planIndexFilename = planWordPattern(`STAGE-\p{Nd}{2}-[A-Za-z0-9._-]+\.md`)
	planIndexID       = planWordPattern(`STAGE-\p{Nd}{2}`)
	planStageZero     = planWordPattern(`STAGE-00`)

	planOwnership = regexp.MustCompile("`([^`]+)`" + `(?:.*` + planNonWord + `)?(?i:(exclus[iİı]ve|shared))(?:$|` + planNonWord + `)`)
	planHeading   = regexp.MustCompile(`^(#+)` + planWhitespace + `+(.*)$`)
	planCitation  = regexp.MustCompile("`([^`]+)`")
	planLocator   = regexp.MustCompile(`(?:#L\p{Nd}+(?:-L?\p{Nd}+)?|:\p{Nd}+(?:-\p{Nd}+)?)$`)
	planScheme    = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9+.-]*://`)
	planDrive     = regexp.MustCompile(`^[A-Za-z]:[\\/]`)
)

var planStageHeadings = []string{
	"Scope",
	"Acceptance criteria covered",
	"Dependencies",
	"Gaps resolved here",
	"Context",
	"Verification",
	"What the agent must not do",
	"Definition of done",
	"Open questions carried",
}

type planSet map[string]bool

type planStage struct {
	name          string
	requires      planSet
	requiredBy    planSet
	hasRequiredBy bool
}

type planOwner struct {
	stage string
	mode  string
}

// CheckPlan returns ordered diagnostics for a plan directory.
// An empty repoRoot disables checking cited repository paths.
func CheckPlan(planDir, repoRoot string) []string {
	planDir = joinPlanPath(planDir)
	if !identityDir(planDir) {
		return []string{"Plan directory does not exist: " + planDir}
	}
	if repoRoot != "" {
		repoRoot = joinPlanPath(repoRoot)
		if !identityDir(repoRoot) {
			return []string{"Repository root is not a directory: " + repoRoot}
		}
	}

	var diagnostics []string
	if _, err := readPlanBranch(joinPlanPath(planDir, "BRANCH")); err != nil {
		diagnostics = append(diagnostics, err.Error())
	}
	var readmeText string
	readme := joinPlanPath(planDir, "README.md")
	if identityFile(readme) {
		var err error
		readmeText, err = readWorkflowText(readme)
		if err != nil {
			return append(diagnostics, err.Error())
		}
	} else {
		diagnostics = append(diagnostics, "Missing required plan file: README.md")
		readme = ""
	}
	for _, req := range []struct {
		file, label string
		marker      *regexp.Regexp
	}{
		{"GAPS.md", "Gaps", planGapsNone},
		{"OPEN-QUESTIONS.md", "Open questions", planQuestionsNone},
	} {
		exists := identityFile(joinPlanPath(planDir, req.file))
		declaredNone := req.marker.MatchString(readmeText)
		if !exists && !declaredNone {
			diagnostics = append(diagnostics, fmt.Sprintf("Missing required plan file: %s (or README line '%s: none')", req.file, req.label))
		} else if exists && declaredNone {
			diagnostics = append(diagnostics, fmt.Sprintf("Contradictory plan state: %s exists but README says '%s: none'; delete the README line, the file takes precedence", req.file, req.label))
		}
	}

	readmeLines := planLines(readmeText)
	if readme != "" {
		head := strings.Join(readmeLines[:min(len(readmeLines), 10)], "\n")
		if !strings.Contains(head, "Repo:") && !strings.Contains(head, "Repo-ID:") {
			diagnostics = append(diagnostics, "README.md missing 'Repo:' or 'Repo-ID:' header")
		}
		for _, line := range readmeLines[:min(len(readmeLines), 25)] {
			line = pythonTrim(line)
			if strings.HasPrefix(strings.ToLower(line), "repo-id:") {
				if !planRepoID.MatchString(pythonTrim(line[len("Repo-ID:"):])) {
					diagnostics = append(diagnostics, "README.md has invalid 'Repo-ID:' header")
				}
				break
			}
		}
		if !strings.Contains(head, "Issue:") {
			diagnostics = append(diagnostics, "README.md missing 'Issue:' header")
		}
	}

	diagnostics = append(diagnostics, namespaceDecisionDiagnostics(planDir)...)

	entries, _ := os.ReadDir(planDir)
	filesByID := make(map[string][]string)
	var stageFiles []string
	for _, entry := range entries {
		name := entry.Name()
		if !strings.HasPrefix(name, "STAGE-") || !identityFile(joinPlanPath(planDir, name)) {
			continue
		}
		match := planStageFilename.FindStringSubmatch(name)
		if match == nil {
			diagnostics = append(diagnostics, fmt.Sprintf("Malformed stage filename %s (expected STAGE-NN-<slug>.md)", pythonRepr(name)))
			continue
		}
		id := planStageID(match[1])
		filesByID[id] = append(filesByID[id], name)
		stageFiles = append(stageFiles, name)
	}
	if len(stageFiles) == 0 {
		return append(diagnostics, "No STAGE-NN-*.md files found")
	}

	ids := slices.Sorted(maps.Keys(filesByID))
	stages := make(map[string]*planStage, len(ids))
	for _, id := range ids {
		files := filesByID[id]
		if len(files) > 1 {
			diagnostics = append(diagnostics, fmt.Sprintf("Duplicate stage ID %s: %s", id, strings.Join(files, ", ")))
		}
		stages[id] = &planStage{name: files[0], requires: make(planSet), requiredBy: make(planSet)}
	}
	diagnostics = append(diagnostics, planReadmeIndex(readmeText, readmeLines, stages, ids)...)

	owners := make(map[string][]planOwner)
	for _, name := range stageFiles {
		text, err := readWorkflowText(joinPlanPath(planDir, name))
		if err != nil {
			return []string{err.Error()}
		}
		id := planStageID(planStageFilename.FindStringSubmatch(name)[1])
		stage := stages[id]
		lines := planLines(text)
		var headings []string
		headerEnd := len(lines)
		for index, line := range lines {
			if strings.HasPrefix(line, "#") {
				headings = append(headings, planLower(pythonTrim(strings.TrimLeft(line, "#"))))
			}
			if strings.HasPrefix(line, "## ") && headerEnd == len(lines) {
				headerEnd = index
			}
			if match := planOwnership.FindStringSubmatch(line); match != nil {
				file := planNormPath(pythonTrim(match[1]))
				owners[file] = append(owners[file], planOwner{id, planLower(match[2])})
			}
		}
		for _, heading := range planStageHeadings {
			found := slices.ContainsFunc(headings, func(line string) bool {
				return strings.Contains(line, strings.ToLower(heading))
			})
			if !found {
				diagnostics = append(diagnostics, fmt.Sprintf("%s: missing section matching %s", name, pythonRepr(heading)))
			}
		}

		header := strings.Join(lines[:headerEnd], "\n")
		for _, match := range planRequire.FindAllStringSubmatch(header, -1) {
			if err := planParseDeps(match[1], stage.requires); err != "" {
				diagnostics = append(diagnostics, name+": "+err)
			}
		}
		for _, match := range planRequiredBy.FindAllStringSubmatch(header, -1) {
			stage.hasRequiredBy = true
			if err := planParseDeps(match[1], stage.requiredBy); err != "" {
				diagnostics = append(diagnostics, name+": "+err)
			}
		}
		if repoRoot != "" {
			diagnostics = append(diagnostics, planStageCitations(name, lines, repoRoot)...)
		}
	}

	diagnostics = append(diagnostics, planGraphDiagnostics(stages, ids, owners)...)
	return diagnostics
}

func planReadmeIndex(text string, lines []string, stages map[string]*planStage, ids []string) []string {
	mentionedIDs := make(planSet)
	mentionedFiles := make(planSet)
	omittedZero := false
	for _, line := range lines {
		if len(planWordMatches(planStageZero, line)) != 0 && len(planWordMatches(planOmitted, line)) != 0 {
			omittedZero = true
			continue
		}
		for _, file := range planWordMatches(planIndexFilename, line) {
			mentionedFiles[file] = true
			mentionedIDs[string([]rune(file)[:8])] = true
		}
		for _, id := range planWordMatches(planIndexID, line) {
			mentionedIDs[id] = true
		}
	}
	if len(mentionedIDs) == 0 && !planStageSection.MatchString(text) {
		return nil
	}

	var diagnostics []string
	actualFiles := make(planSet)
	for _, stage := range stages {
		actualFiles[stage.name] = true
	}
	for _, file := range slices.Sorted(maps.Keys(mentionedFiles)) {
		if !actualFiles[file] {
			diagnostics = append(diagnostics, "README.md stage index references missing file "+pythonRepr(file))
		}
	}
	for _, id := range slices.Sorted(maps.Keys(mentionedIDs)) {
		if stages[id] == nil && (id != "STAGE-00" || !omittedZero) {
			diagnostics = append(diagnostics, "README.md stage index references nonexistent stage "+id)
		}
	}
	for _, id := range ids {
		if !mentionedIDs[id] {
			diagnostics = append(diagnostics, fmt.Sprintf("README.md stage index is missing %s (%s)", id, stages[id].name))
		}
	}
	return diagnostics
}

func planParseDeps(clause string, dest planSet) string {
	text := pythonTrim(strings.TrimRight(strings.Trim(pythonTrim(clause), "*`"), "."))
	switch strings.ToLower(text) {
	case "", "none", "n/a", "-", "stage none", "stages none":
		return ""
	}
	prefix := planStagePrefix.FindStringSubmatch(text)
	if prefix != nil {
		text = pythonTrim(prefix[1])
	}

	var parts []string
	start := 0
	for _, match := range planDepSeparator.FindAllStringIndex(text, -1) {
		if text[match[0]] == ',' || planWholeWord(text, match) {
			parts = append(parts, text[start:match[0]])
			start = match[1]
		}
	}
	parts = append(parts, text[start:])
	for index, part := range parts {
		parts[index] = strings.Trim(pythonTrim(part), "`*")
		if parts[index] == "" {
			return "Malformed dependency declaration: " + pythonRepr(clause)
		}
	}
	var parsed []string
	for index, part := range parts {
		if prefix == nil && index == 0 && planDigits.MatchString(part) {
			return "Malformed dependency declaration (expected 'stage N' or 'STAGE-NN'): " + pythonRepr(clause)
		}
		match := planStageToken.FindStringSubmatch(part)
		if match == nil {
			return fmt.Sprintf("Malformed dependency declaration (unrecognized token %s): %s", pythonRepr(part), pythonRepr(clause))
		}
		parsed = append(parsed, planStageID(match[1]))
	}
	for _, id := range parsed {
		dest[id] = true
	}
	return ""
}

func planGraphDiagnostics(stages map[string]*planStage, ids []string, owners map[string][]planOwner) []string {
	var diagnostics []string
	graph := make(map[string]planSet, len(stages))
	for _, id := range ids {
		stage := stages[id]
		graph[id] = make(planSet)
		for _, dep := range slices.Sorted(maps.Keys(stage.requires)) {
			switch {
			case dep == id:
				diagnostics = append(diagnostics, fmt.Sprintf("%s: self-dependency on %s", id, dep))
			case stages[dep] == nil:
				diagnostics = append(diagnostics, fmt.Sprintf("%s: unknown dependency %s (stage file not found)", id, dep))
			default:
				graph[id][dep] = true
			}
		}
		for _, child := range slices.Sorted(maps.Keys(stage.requiredBy)) {
			switch {
			case child == id:
				diagnostics = append(diagnostics, fmt.Sprintf("%s: self-reference in 'required by:' (%s)", id, child))
			case stages[child] == nil:
				diagnostics = append(diagnostics, fmt.Sprintf("%s: unknown stage %s in 'required by:' (stage file not found)", id, child))
			}
		}
	}
	for _, id := range ids {
		stage := stages[id]
		if !stage.hasRequiredBy {
			continue
		}
		for _, child := range slices.Sorted(maps.Keys(stage.requiredBy)) {
			if stages[child] != nil && child != id && !graph[child][id] {
				diagnostics = append(diagnostics, fmt.Sprintf("Reciprocal dependency mismatch: %s declares 'required by: %s', but %s does not require %s", id, child, child, id))
			}
		}
		for _, child := range ids {
			if graph[child][id] && !stage.requiredBy[child] {
				diagnostics = append(diagnostics, fmt.Sprintf("Reciprocal dependency mismatch: %s requires %s, but %s 'required by:' omits %s", child, id, id, child))
			}
		}
	}

	visited := make(map[string]int, len(graph))
	var visit func(string, []string)
	visit = func(id string, stack []string) {
		visited[id] = 1
		stack = append(stack, id)
		for _, dep := range slices.Sorted(maps.Keys(graph[id])) {
			switch visited[dep] {
			case 1:
				cycle := strings.Join(stack[slices.Index(stack, dep):], " -> ") + " -> " + dep
				diagnostics = append(diagnostics, "Cyclic stage dependency: "+cycle)
			case 0:
				visit(dep, stack)
			}
		}
		visited[id] = 2
	}
	for _, id := range ids {
		if visited[id] == 0 {
			visit(id, nil)
		}
	}

	reach := make(map[string]planSet, len(graph))
	var collect func(string, planSet)
	collect = func(id string, seen planSet) {
		for dep := range graph[id] {
			if !seen[dep] {
				seen[dep] = true
				collect(dep, seen)
			}
		}
	}
	for _, id := range ids {
		reach[id] = make(planSet)
		collect(id, reach[id])
	}
	for _, file := range slices.Sorted(maps.Keys(owners)) {
		edits := owners[file]
		for index, a := range edits {
			for _, b := range edits[index+1:] {
				if a.stage == b.stage || reach[a.stage][b.stage] || reach[b.stage][a.stage] {
					continue
				}
				kind := "shared"
				if a.mode == "exclusive" || b.mode == "exclusive" {
					kind = "exclusive"
				}
				diagnostics = append(diagnostics, fmt.Sprintf("Unserialized %s file ownership conflict on %s between %s and %s", kind, pythonRepr(file), a.stage, b.stage))
			}
		}
	}
	return diagnostics
}

func planStageCitations(name string, lines []string, repoRoot string) []string {
	var diagnostics []string
	var fence string
	var contextLevel int
	for index, line := range lines {
		marker := strings.TrimLeftFunc(line, pythonSpace)
		if strings.HasPrefix(marker, "```") || strings.HasPrefix(marker, "~~~") {
			marker = marker[:3]
			if marker == fence {
				fence = ""
			} else if fence == "" {
				fence = marker
			}
			continue
		}
		if fence != "" {
			continue
		}
		if heading := planHeading.FindStringSubmatch(line); heading != nil {
			level := len(heading[1])
			if level <= contextLevel {
				contextLevel = 0
			}
			switch strings.ToLower(pythonTrim(heading[2])) {
			case "context", "context the implementing agent needs":
				contextLevel = level
			}
			continue
		}

		var citations []string
		if ownership := planOwnership.FindStringSubmatch(line); ownership != nil {
			citations = append(citations, ownership[1])
		}
		if contextLevel != 0 {
			for _, match := range planCitation.FindAllStringSubmatch(line, -1) {
				citations = append(citations, match[1])
			}
		}
		reported := make(planSet)
		for _, raw := range citations {
			candidate := planCitationPath(raw, repoRoot)
			if candidate == "" || reported[raw] {
				continue
			}
			reported[raw] = true
			if !identityExists(joinPlanPath(repoRoot, candidate)) && !identityDir(joinPlanPath(repoRoot, path.Dir(candidate))) {
				diagnostics = append(diagnostics, fmt.Sprintf("%s:%d: cited repository path %s does not resolve under %s", name, index+1, pythonRepr(raw), repoRoot))
			}
		}
	}
	return diagnostics
}

func planCitationPath(raw, repoRoot string) string {
	text := pythonTrim(raw)
	if strings.ContainsAny(text, "<>") {
		return ""
	}
	text = pythonTrim(planLocator.ReplaceAllString(text, ""))
	if text == "" || planScheme.MatchString(text) || planDrive.MatchString(text) || strings.ContainsAny(text[:1], "/~\\") || strings.ContainsAny(text, "*?[]{}") {
		return ""
	}
	if strings.ContainsFunc(text, pythonSpace) {
		if !strings.HasPrefix(text, "./") {
			return ""
		}
		fields := strings.FieldsFunc(text, pythonSpace)
		if slices.ContainsFunc(fields[1:], func(arg string) bool { return strings.HasPrefix(arg, "-") }) {
			return ""
		}
		if first := fields[0][2:]; first != "" && identityExists(joinPlanPath(repoRoot, first)) {
			return ""
		}
	}
	text = planNormPath(text)
	if text == "." || text == ".." || strings.HasPrefix(text, "../") || !strings.Contains(text, "/") {
		return ""
	}
	return text
}

func planLower(text string) string {
	return strings.ToLower(strings.ReplaceAll(text, "İ", "i\u0307"))
}

func planWordPattern(pattern string) *regexp.Regexp {
	return regexp.MustCompile(`(?:^|` + planNonWord + `)(` + pattern + `)(?:$|` + planNonWord + `)`)
}

func planWordMatches(pattern *regexp.Regexp, text string) []string {
	var words []string
	for {
		match := pattern.FindStringSubmatchIndex(text)
		if match == nil {
			return words
		}
		words = append(words, text[match[2]:match[3]])
		text = text[match[3]:]
	}
}

func planWholeWord(text string, match []int) bool {
	left, _ := utf8.DecodeLastRuneInString(text[:match[0]])
	right, _ := utf8.DecodeRuneInString(text[match[1]:])
	isWord := func(r rune) bool { return r == '_' || unicode.IsLetter(r) || unicode.IsNumber(r) }
	return !isWord(left) && !isWord(right)
}

func planStageID(digits string) string {
	ascii := strings.Map(func(r rune) rune {
		// Unicode decimal digits occur in contiguous runs of ten.
		first := r
		for unicode.IsDigit(first - 1) {
			first--
		}
		return '0' + (r-first)%10
	}, digits)
	ascii = strings.TrimLeft(ascii, "0")
	return "STAGE-" + strings.Repeat("0", max(0, 2-len(ascii))) + ascii
}

func planNormPath(text string) string {
	text = strings.ReplaceAll(text, "\\", "/")
	cleaned := path.Clean(text)
	if strings.HasPrefix(text, "//") && !strings.HasPrefix(text, "///") {
		return "/" + cleaned
	}
	return cleaned
}

func planLines(text string) []string {
	lines, _ := pycompat.SplitLines(text)
	for i, line := range lines {
		lines[i] = strings.TrimRight(line, "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")
	}
	return lines
}

func canonicalPlanNamespace(planDir string) string {
	absolute, err := filepath.Abs(planDir)
	if err != nil {
		return ""
	}
	namespace := filepath.Dir(absolute)
	if !namespaceDir.MatchString(filepath.Base(namespace)) {
		return ""
	}
	return namespace
}

// CheckPlanResearchLinks returns advisory warnings for research links in a canonical plan.
func CheckPlanResearchLinks(planDir string) []string {
	namespace := canonicalPlanNamespace(planDir)
	if namespace == "" {
		return nil
	}
	readme := joinPlanPath(planDir, "README.md")
	if !identityFile(readme) {
		return nil
	}
	text, err := readWorkflowText(readme)
	if err != nil {
		return nil
	}
	var warnings []string
	for line := range strings.SplitSeq(text, "\n") {
		value, ok := strings.CutPrefix(line, "Research:")
		if !ok {
			continue
		}
		slug := strings.Trim(value, " \t")
		if !validPlanSlug(slug) {
			warnings = append(warnings, "README.md: invalid research slug "+pythonRepr(slug))
		} else if !identityFile(joinPlanPath(namespace, "RESEARCH", slug+".md")) {
			warnings = append(warnings, "README.md: no saved report for Research: "+slug)
		}
	}
	return warnings
}

// namespaceDecisionDiagnostics checks the repository decision log beside a canonical plan.
func namespaceDecisionDiagnostics(planDir string) []string {
	namespace := canonicalPlanNamespace(planDir)
	if namespace == "" {
		return nil
	}
	path := joinPlanPath(namespace, "DECISIONS.md")
	if !identityFile(path) {
		return nil
	}
	text, err := readWorkflowText(path)
	if err != nil {
		return []string{"DECISIONS.md (namespace): " + err.Error()}
	}
	var diagnostics []string
	for _, problem := range CheckDecisions(text) {
		diagnostics = append(diagnostics, "DECISIONS.md (namespace): "+problem)
	}
	return diagnostics
}
