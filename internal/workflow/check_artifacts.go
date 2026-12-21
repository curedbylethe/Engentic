package workflow

import (
	"fmt"
	"os"
	"regexp"
	"sort"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/pycompat"
)

var (
	artifactLocalToken = regexp.MustCompile(`~/|/Users/|/home/|\.opencode|REVIEW-|STAGE-[0-9]|GAPS\.md|OPEN-QUESTIONS`)
	artifactIssueToken = regexp.MustCompile(`[GQ]-[0-9]+|[A-Z][A-Z0-9]+-[0-9]{1,6}`)
	artifactSkillName  = regexp.MustCompile(`(?m)^name:[` + pythonWhitespace + `]*([^` + pythonWhitespace + `#]+)`)
	artifactSkillDesc  = regexp.MustCompile(`(?m)^description:[` + pythonWhitespace + `]*(.+)`)
	artifactHeadSHA    = regexp.MustCompile(`^[0-9a-f]{7,40}$`)
)

type yamlScanner struct {
	flow         bool
	quote        byte
	depth        int
	atTokenStart bool
	afterClosed  bool
}

func newYAMLScanner(inFlow bool) yamlScanner {
	return yamlScanner{flow: inFlow, atTokenStart: true}
}

func isYAMLColonSep(s string, i int, afterClosed, inFlow bool) bool {
	if afterClosed || i+1 == len(s) {
		return true
	}
	next := s[i+1]
	if next == ' ' || next == '\t' {
		return true
	}
	return inFlow && (next == ',' || next == '}' || next == ']')
}

func (sc *yamlScanner) step(s string, i int) int {
	c := s[i]
	if sc.quote == '"' {
		if c == '\\' && i+1 < len(s) {
			return i + 1
		}
		if c == '"' {
			sc.quote = 0
			sc.afterClosed = true
		}
		return i
	}
	if sc.quote == '\'' {
		if c == '\'' {
			if i+1 < len(s) && s[i+1] == '\'' {
				return i + 1
			}
			sc.quote = 0
			sc.afterClosed = true
		}
		return i
	}
	if c == ' ' || c == '\t' {
		return i
	}
	if (c == '"' || c == '\'') && sc.atTokenStart {
		sc.quote = c
		sc.atTokenStart = false
		sc.afterClosed = false
		return i
	}
	inFlow := sc.flow || sc.depth > 0
	switch c {
	case '{', '[':
		if inFlow || sc.atTokenStart {
			sc.depth++
			sc.atTokenStart = true
			sc.afterClosed = false
			return i
		}
	case '}', ']':
		if sc.depth > 0 {
			sc.depth--
			sc.atTokenStart = false
			sc.afterClosed = true
			return i
		}
	case ',':
		if inFlow {
			sc.atTokenStart = true
			sc.afterClosed = false
			return i
		}
	case ':':
		if inFlow && isYAMLColonSep(s, i, sc.afterClosed, true) {
			sc.atTokenStart = true
			sc.afterClosed = false
			return i
		}
	}
	sc.atTokenStart = false
	sc.afterClosed = false
	return i
}

func (sc *yamlScanner) lineEnd(val string) int {
	for i := 0; i < len(val); i++ {
		if sc.quote == 0 && val[i] == '#' && (i == 0 || val[i-1] == ' ' || val[i-1] == '\t') {
			return i
		}
		i = sc.step(val, i)
	}
	return len(val)
}

func stripYAMLInlineComment(val string) string {
	sc := newYAMLScanner(false)
	return strings.TrimSpace(val[:sc.lineEnd(val)])
}

func (sc *yamlScanner) foldLine(line string) (part, separator string) {
	part = strings.TrimSpace(line[:sc.lineEnd(line)])
	// A final unescaped backslash suppresses the newline in a double-quoted scalar.
	if sc.quote == '"' && (len(line)-len(strings.TrimRight(line, `\`)))%2 != 0 {
		return part[:len(part)-1], ""
	}
	return part, " "
}

func readYAMLFlowMapping(line string, continuation []string) (string, int) {
	sc := newYAMLScanner(true)
	var mapping strings.Builder
	for consumed := 0; ; consumed++ {
		part, separator := sc.foldLine(line)
		mapping.WriteString(part)
		if sc.depth == 0 {
			if strings.HasSuffix(part, "}") {
				return mapping.String(), consumed
			}
			break
		}
		if consumed == len(continuation) {
			break
		}
		mapping.WriteString(separator)
		line = continuation[consumed]
	}
	return "", 0
}

// shortcut: read plain and quoted alias scalars, extend only if alias metadata needs other YAML node types.
func readYAMLBlockScalar(value string, continuation []string, indent int) (string, int) {
	sc := newYAMLScanner(false)
	part, separator := sc.foldLine(value)
	var scalar strings.Builder
	scalar.WriteString(part)
	consumed := 0
	for i, line := range continuation {
		if sc.quote == 0 {
			if sc.afterClosed {
				break
			}
			trimmed := strings.TrimSpace(line)
			if trimmed == "" || strings.HasPrefix(trimmed, "#") {
				continue
			}
			nextIndent, ok := yamlBlockIndent(line)
			if !ok || nextIndent <= indent {
				break
			}
			_, _, mapping := splitYAMLKeyValue(trimmed, false)
			if mapping || strings.HasPrefix(trimmed, "{") || strings.HasPrefix(trimmed, "[") ||
				trimmed == "-" || strings.HasPrefix(trimmed, "- ") || strings.HasPrefix(trimmed, "-\t") {
				break
			}
		}
		if scalar.Len() != 0 {
			scalar.WriteString(separator)
		}
		part, separator = sc.foldLine(line)
		scalar.WriteString(part)
		consumed = i + 1
	}
	if sc.quote != 0 {
		return value, 0
	}
	return scalar.String(), consumed
}

func unquoteYAMLScalar(raw string) string {
	val := stripYAMLInlineComment(raw)
	if len(val) < 2 {
		return val
	}
	if val[0] == '\'' && val[len(val)-1] == '\'' {
		return strings.ReplaceAll(val[1:len(val)-1], "''", "'")
	}
	if val[0] == '"' && val[len(val)-1] == '"' {
		inner := val[1 : len(val)-1]
		var b strings.Builder
		b.Grow(len(inner))
		for i := 0; i < len(inner); i++ {
			if inner[i] == '\\' && i+1 < len(inner) {
				i++
				switch inner[i] {
				case '\\', '"', '/':
					b.WriteByte(inner[i])
				case 'n':
					b.WriteByte('\n')
				case 'r':
					b.WriteByte('\r')
				case 't':
					b.WriteByte('\t')
				default:
					b.WriteByte('\\')
					b.WriteByte(inner[i])
				}
				continue
			}
			b.WriteByte(inner[i])
		}
		return b.String()
	}
	return val
}

func splitYAMLFlowEntries(inner string) []string {
	var entries []string
	sc := newYAMLScanner(true)
	start := 0
	for i := 0; i < len(inner); i++ {
		if sc.quote == 0 && sc.depth == 0 && inner[i] == ',' {
			if part := strings.TrimSpace(inner[start:i]); part != "" {
				entries = append(entries, part)
			}
			start = i + 1
		}
		i = sc.step(inner, i)
	}
	if part := strings.TrimSpace(inner[start:]); part != "" {
		entries = append(entries, part)
	}
	return entries
}

func splitYAMLKeyValue(entry string, inFlow bool) (key, val string, ok bool) {
	sc := newYAMLScanner(inFlow)
	for i := 0; i < len(entry); i++ {
		if sc.quote == 0 && sc.depth == 0 && entry[i] == ':' && isYAMLColonSep(entry, i, sc.afterClosed, inFlow) {
			return unquoteYAMLScalar(entry[:i]), entry[i+1:], true
		}
		i = sc.step(entry, i)
	}
	return "", "", false
}

func yamlBlockIndent(line string) (int, bool) {
	spaces := 0
	for i := 0; i < len(line); i++ {
		switch line[i] {
		case ' ':
			spaces++
		case '\t':
			return -1, false
		default:
			return spaces, true
		}
	}
	return spaces, true
}

func parseSkillDeprecation(frontmatter string) (deprecated bool, canonical string) {
	var (
		hasMetaDep, metaDep bool
		hasMetaCan, topDep  bool
		hasTopDep           bool
		metaCan, topCan     string
		inMetadata          bool
		metadataIndent      int
		metadataChildIndent = -1
	)
	assign := func(isMeta bool, key, rawVal string) {
		val := unquoteYAMLScalar(rawVal)
		switch key {
		case "deprecated":
			if isMeta {
				hasMetaDep = true
				metaDep = strings.EqualFold(val, "true")
			} else {
				hasTopDep = true
				topDep = strings.EqualFold(val, "true")
			}
		case "canonical":
			if isMeta {
				hasMetaCan = true
				metaCan = val
			} else {
				topCan = val
			}
		}
	}
	assignFlow := func(line string, continuation []string) int {
		mapping, consumed := readYAMLFlowMapping(line, continuation)
		if mapping == "" {
			return 0
		}
		for _, entry := range splitYAMLFlowEntries(mapping[1 : len(mapping)-1]) {
			key, value, ok := splitYAMLKeyValue(entry, true)
			if !ok {
				continue
			}
			trimmed := stripYAMLInlineComment(value)
			if !strings.HasPrefix(trimmed, "{") && !strings.HasPrefix(trimmed, "[") {
				assign(true, key, value)
			}
		}
		return consumed
	}
	lines := strings.Split(frontmatter, "\n")
	for i := 0; i < len(lines); i++ {
		line := lines[i]
		trimmed := strings.TrimSpace(line)
		if trimmed == "" || strings.HasPrefix(trimmed, "#") {
			continue
		}
		indent, ok := yamlBlockIndent(line)
		if !ok {
			continue
		}
		if inMetadata && indent <= metadataIndent {
			inMetadata = false
			metadataIndent = 0
			metadataChildIndent = -1
		}
		if inMetadata {
			if metadataChildIndent < 0 {
				if strings.HasPrefix(trimmed, "{") {
					i += assignFlow(trimmed, lines[i+1:])
					inMetadata = false
					continue
				}
				metadataChildIndent = indent
			} else if indent > metadataChildIndent {
				continue
			}
		} else if indent != 0 {
			continue
		}
		key, val, hasKV := splitYAMLKeyValue(line[indent:], false)
		if !hasKV {
			continue
		}
		if !inMetadata && indent == 0 && key == "metadata" {
			rest := stripYAMLInlineComment(val)
			if rest == "" {
				inMetadata = true
				metadataIndent = indent
				metadataChildIndent = -1
			} else if strings.HasPrefix(rest, "{") {
				i += assignFlow(val, lines[i+1:])
			}
			continue
		}
		if key == "deprecated" || key == "canonical" {
			value, consumed := readYAMLBlockScalar(val, lines[i+1:], indent)
			i += consumed
			assign(inMetadata, key, value)
		}
	}
	switch {
	case hasMetaDep:
		deprecated = metaDep
	case hasTopDep:
		deprecated = topDep
	}
	switch {
	case hasMetaCan:
		canonical = metaCan
	default:
		canonical = topCan
	}
	return deprecated, canonical
}

func artifactWordCharacter(r rune) bool {
	return r == '_' || unicode.IsLetter(r) || unicode.IsNumber(r)
}

// LintUpstream reports local paths and internal tokens in line order.
func LintUpstream(text string) []string {
	lines, err := pycompat.SplitLines(text)
	if err != nil {
		return []string{err.Error()}
	}

	var diagnostics []string
	for i, line := range lines {
		matches := artifactLocalToken.FindAllStringIndex(line, -1)
		for _, match := range artifactIssueToken.FindAllStringIndex(line, -1) {
			before, _ := utf8.DecodeLastRuneInString(line[:match[0]])
			after, _ := utf8.DecodeRuneInString(line[match[1]:])
			if !artifactWordCharacter(before) && !artifactWordCharacter(after) {
				matches = append(matches, match)
			}
		}

		// Literal alternatives take precedence at the same offset.
		sort.SliceStable(matches, func(a, b int) bool { return matches[a][0] < matches[b][0] })
		end := 0
		for _, match := range matches {
			if match[0] < end {
				continue
			}
			end = match[1]
			token := line[match[0]:end]
			switch token {
			case "SHA-256", "UTF-8", "CC-BY", "ASCII-7", "ISO-8601":
				continue
			}
			diagnostics = append(diagnostics, fmt.Sprintf("line %d: forbidden local/internal token '%s'", i+1, token))
		}
	}
	return diagnostics
}

// CheckSkills validates the frontmatter of each immediate child skill.
func CheckSkills(dir string) []string {
	dir = joinPlanPath(dir)
	info, err := os.Stat(dir)
	if err != nil || !info.IsDir() {
		return []string{"Skills directory does not exist: " + dir}
	}

	children, _ := os.ReadDir(dir)
	found := false
	var diagnostics []string
	seenNames := make(map[string]bool)
	type deprecatedSkill struct {
		path      string
		name      string
		canonical string
	}
	deprecatedByName := make(map[string]bool)
	var deprecatedList []deprecatedSkill
	for _, child := range children {
		if !child.IsDir() && child.Type()&os.ModeSymlink == 0 {
			continue
		}
		path := joinPlanPath(dir, child.Name(), "SKILL.md")
		if _, err := os.Lstat(path); err != nil {
			continue
		}
		found = true
		text, err := readWorkflowText(path)
		if err != nil {
			diagnostics = append(diagnostics, err.Error())
			continue
		}
		if !strings.HasPrefix(text, "---\n") {
			diagnostics = append(diagnostics, path+": missing YAML frontmatter")
			continue
		}
		parts := strings.SplitN(text, "---\n", 3)
		if len(parts) < 3 {
			diagnostics = append(diagnostics, path+": unclosed YAML frontmatter")
			continue
		}
		frontmatter := parts[1]
		var name string
		if match := artifactSkillName.FindStringSubmatch(frontmatter); match == nil {
			diagnostics = append(diagnostics, path+": missing frontmatter 'name'")
		} else {
			name = strings.Trim(match[1], `"'`)
			if name != child.Name() {
				diagnostics = append(diagnostics, fmt.Sprintf("%s: frontmatter name %s != directory %s", path, pythonRepr(name), pythonRepr(child.Name())))
			}
			if seenNames[name] {
				diagnostics = append(diagnostics, fmt.Sprintf("%s: duplicate skill name %s", path, pythonRepr(name)))
			}
			seenNames[name] = true
		}
		if !artifactSkillDesc.MatchString(frontmatter) {
			diagnostics = append(diagnostics, path+": missing frontmatter 'description'")
		}
		if deprecated, canonical := parseSkillDeprecation(frontmatter); deprecated {
			if name != "" {
				deprecatedByName[name] = true
			}
			deprecatedList = append(deprecatedList, deprecatedSkill{
				path:      path,
				name:      name,
				canonical: canonical,
			})
		}
	}

	for _, skill := range deprecatedList {
		switch {
		case skill.canonical == "":
			diagnostics = append(diagnostics, skill.path+": deprecated skill missing canonical target")
		case skill.canonical == skill.name:
			diagnostics = append(diagnostics, skill.path+": deprecated skill cannot alias itself")
		case !seenNames[skill.canonical]:
			diagnostics = append(diagnostics, fmt.Sprintf("%s: deprecated skill canonical target '%s' does not exist", skill.path, skill.canonical))
		case deprecatedByName[skill.canonical]:
			diagnostics = append(diagnostics, fmt.Sprintf("%s: deprecated skill canonical target '%s' is itself deprecated", skill.path, skill.canonical))
		}
	}

	if !found {
		return []string{"No */SKILL.md files found under " + dir}
	}
	return diagnostics
}

func artifactNonBlank(value any) bool {
	text, ok := value.(string)
	return ok && pythonTrim(text) != ""
}

func artifactStringList(value any, nonEmpty bool) bool {
	list, ok := value.([]any)
	if !ok || nonEmpty && len(list) == 0 {
		return false
	}
	for _, item := range list {
		if _, ok := item.(string); !ok || nonEmpty && !artifactNonBlank(item) {
			return false
		}
	}
	return true
}

// ValidateArtifact checks the structure of a decoded JSON artifact.
func ValidateArtifact(kind string, data any) []string {
	object, ok := data.(map[string]any)
	if !ok {
		return []string{"Root JSON value must be an object"}
	}

	var diagnostics []string
	textFields := func(prefix string, values map[string]any, keys ...string) {
		for _, key := range keys {
			if !artifactNonBlank(values[key]) {
				diagnostics = append(diagnostics, prefix+"."+key+" must be a non-empty string")
			}
		}
	}

	switch kind {
	case "handoff":
		textFields(kind, object, "repo", "branch", "head_sha", "active_stage", "verification_status", "next_exact_step")
		if sha, ok := object["head_sha"].(string); ok && !artifactHeadSHA.MatchString(sha) {
			diagnostics = append(diagnostics, "handoff.head_sha must be a 7-40 char lowercase hex SHA")
		}
		status, _ := object["verification_status"].(string)
		switch status {
		case "pass", "fail", "partial", "not_run":
		default:
			diagnostics = append(diagnostics, "handoff.verification_status must be one of pass|fail|partial|not_run")
		}
		for _, key := range []string{"completed_commits", "failed_attempts", "open_blockers"} {
			if value, present := object[key]; present && !artifactStringList(value, false) {
				diagnostics = append(diagnostics, "handoff."+key+" must be a list of strings")
			}
		}
	case "decisions":
		decisions, ok := object["decisions"].([]any)
		if !ok {
			return []string{"decisions.decisions must be a list"}
		}
		for i, value := range decisions {
			prefix := fmt.Sprintf("decisions[%d]", i)
			decision, ok := value.(map[string]any)
			if !ok {
				diagnostics = append(diagnostics, prefix+" must be an object")
				continue
			}
			textFields(prefix, decision, "summary", "choice", "rationale")
			if _, ok := decision["needs_confirmation"].(bool); !ok {
				diagnostics = append(diagnostics, prefix+".needs_confirmation must be a boolean")
			}
		}
	case "aporia-proposal":
		classification, _ := object["classification"].(string)
		if classification != "project-exception" && classification != "aporia-candidate" {
			diagnostics = append(diagnostics, "aporia-proposal.classification must be project-exception|aporia-candidate")
		}
		tag, _ := object["scope_tag"].(string)
		switch tag {
		case "CORE", "EDIT", "UI", "PLATFORM":
		default:
			diagnostics = append(diagnostics, "aporia-proposal.scope_tag must be CORE|EDIT|UI|PLATFORM")
		}
		textFields(kind, object, "rule_text", "rationale")
		if !artifactStringList(object["evidence"], true) {
			diagnostics = append(diagnostics, "aporia-proposal.evidence must be a non-empty list of strings")
		}
		if approved, ok := object["approved"].(bool); !ok || approved {
			diagnostics = append(diagnostics, "aporia-proposal.approved must be false in staged proposals")
		}
	case "eval-fixture":
		textFields(kind, object, "id", "version", "title", "prompt")
		for _, key := range []string{"capabilities", "planted_defects", "checks", "milestone_groups"} {
			if !artifactStringList(object[key], true) {
				diagnostics = append(diagnostics, "eval-fixture."+key+" must be a non-empty list of strings")
			}
		}
		status, _ := object["expected_initial_status"].(string)
		switch status {
		case "pass":
		case "fail":
			failures, ok := object["expected_failures"].([]any)
			if !ok || len(failures) == 0 {
				diagnostics = append(diagnostics, "eval-fixture.expected_failures must be a non-empty list when expected_initial_status='fail'")
			}
			for i, failure := range failures {
				item, _ := failure.(map[string]any)
				if !artifactNonBlank(item["expected_test_id"]) {
					diagnostics = append(diagnostics, fmt.Sprintf("eval-fixture.expected_failures[%d].expected_test_id must be a non-empty string", i))
				}
			}
		default:
			diagnostics = append(diagnostics, "eval-fixture.expected_initial_status must be 'pass' or 'fail'")
		}
	default:
		diagnostics = append(diagnostics, "Unknown artifact kind: "+kind)
	}
	return diagnostics
}
