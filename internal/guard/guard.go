// Package guard decides whether a PreToolUse payload crosses a one-way door.
// It ports the inline Python in hooks/one-way-door-guard.sh and is defense in
// depth, not a security boundary (docs/SECURITY-MODEL.md).
package guard

import (
	"bytes"
	"encoding/json"
	"io"
	"regexp"
	"strconv"
	"strings"
	"unicode"
)

// Block reasons (base text; WithDecision adds the decision-specific suffix).
const (
	ReasonParse       = "One-way-door guard could not parse tool payload; interrupting before continuing."
	ReasonShape       = "One-way-door guard received unexpected payload shape; interrupting first."
	ReasonInput       = "One-way-door guard received non-object tool_input; interrupting first."
	ReasonEmpty       = "One-way-door guard received empty Bash command; interrupting first."
	ReasonProtected   = "One-way door (defense in depth): edit targets global agent configuration."
	ReasonShell       = "One-way door: shell command modifies global agent configuration."
	ReasonUnsupported = "One-way-door guard received unsupported --decision value; failing safe to deny."
)

// WithDecision renders a base reason for the selected decision. Ask prompts
// interactively, so it may suggest confirming; deny is a hard block that
// cannot be confirmed through the agent.
func WithDecision(reason, decision string) string {
	if reason == "" {
		return ""
	}
	if decision == "deny" {
		return reason + " Blocked by the legacy Engentic guard; run it outside the agent if intended."
	}
	return reason + " Confirm first."
}

// Python's re module treats \s, \S, and \w as Unicode classes; RE2's are ASCII
// and its \s also omits \v. These replacements restore Python's classes.
var pyClasses = strings.NewReplacer(
	`<s>`, `[\t\n\v\f\r\x1c-\x1f\x85\p{Z}]`,
	`<S>`, `[^\t\n\v\f\r\x1c-\x1f\x85\p{Z}]`,
	`<sc>`, `\t\n\v\f\r\x1c-\x1f\x85\p{Z}`,
	`<w>`, `\p{L}\p{N}_`,
)

func compile(pattern string) *regexp.Regexp {
	return regexp.MustCompile(pyClasses.Replace(pattern))
}

const gitPrefix = `(?:^|[<sc>;&|(\x60/])git(?:<s>+(?:-[cC]<s>+<S>+|--?[A-Za-z][<w>-]*(?:=<S>+)?))*<s>+`

// Python's trailing lookaheads (?=$|[...]) become consumed groups: the guard
// only needs a boolean search, so consuming the character changes no result.
const tail = `(?:$|[<sc>;&|)["'])`

var patterns = []struct {
	rx     *regexp.Regexp
	reason string
}{
	{
		compile(gitPrefix + `push(?:<s>[^;&|\n]*?)?<s>["']?(?:--force(?:-with-lease|-if-includes)?(?:=<S>*)?|-[A-Za-z]*f[A-Za-z]*|\+<S>+)` + tail),
		"One-way door: git force push or +refspec push.",
	},
	{
		compile(gitPrefix + `reset(?:<s>[^;&|\n]*?)?<s>--hard` + tail),
		"One-way door: git reset --hard discards uncommitted work.",
	},
	{
		compile(gitPrefix + `clean(?:<s>[^;&|\n]*?)?<s>(?:-[A-Za-z]*f[A-Za-z]*|--force)` + tail),
		"One-way door: git clean -f/--force deletes untracked files.",
	},
	{
		compile(`(?:^|[<sc>;&|(\x60/])(?:vercel|netlify|flyctl|wrangler)(?:@<S>*)?(?:<s>[^;&|\n]*?)?<s>["']?(?:--prod(?:=<S>*)?|--target(?:=|<s>+)["']?production|promote|deploy)` + tail),
		"One-way door: deployment command; its environment may be production.",
	},
	{
		compile(`(?:^|[<sc>;&|(\x60/])rm<s>+(?:-[A-Za-z]*(?:r[A-Za-z]*f|f[A-Za-z]*r)[A-Za-z]*|(?:-[rR]|--recursive)<s>+(?:-f|--force)|(?:-f|--force)<s>+(?:-[rR]|--recursive))<s>+(?:/|~|\$HOME|\.\.)`),
		"One-way door: recursive forced deletion targeting root, home, or parent path.",
	},
}

var protectedSegments = []string{".claude", ".codex", ".config/opencode", ".agents/skills"}

// isProtectedPath reports whether p names a global agent configuration path
// anchored at a home directory. Repo-local and temporary paths that merely
// contain a protected-looking segment are not protected.
func isProtectedPath(p string) bool {
	p = strings.TrimFunc(p, isSpace)
	for len(p) >= 2 {
		first, last := p[0], p[len(p)-1]
		if (first == '"' && last == '"') || (first == '\'' && last == '\'') || (first == '`' && last == '`') {
			p = strings.TrimFunc(p[1:len(p)-1], isSpace)
			continue
		}
		break
	}
	rest, ok := homeRest(strings.ReplaceAll(p, "\\", "/"))
	if !ok {
		return false
	}
	rest = strings.ToLower(rest)
	for _, segment := range protectedSegments {
		if rest == segment || strings.HasPrefix(rest, segment+"/") {
			return true
		}
	}
	return false
}

// homeRest returns the path below a home anchor, for slash-normalized paths.
func homeRest(norm string) (string, bool) {
	lower := strings.ToLower(norm)
	for _, prefix := range []string{"~/", "$home/", "${home}/", "%userprofile%/", "$env:userprofile/"} {
		if strings.HasPrefix(lower, prefix) {
			return norm[len(prefix):], true
		}
	}
	parts := strings.Split(lower, "/")
	join := func(from int) string { return strings.Join(parts[from:], "/") }
	if len(parts) >= 3 && parts[0] == "" && (parts[1] == "users" || parts[1] == "home") && parts[2] != "" {
		return join(3), true
	}
	if len(parts) >= 2 && parts[0] == "" && parts[1] == "root" {
		return join(2), true
	}
	if len(parts) >= 4 && len(parts[0]) == 2 && parts[0][1] == ':' && parts[0][0] >= 'a' && parts[0][0] <= 'z' && parts[1] == "users" && parts[2] != "" {
		return join(3), true
	}
	return "", false
}

var patchHeader = regexp.MustCompile(`(?m)^\*\*\* (?:Add File|Update File|Delete File|Move to):[ \t]*(.+)$`)

func isProtectedPatch(text string) bool {
	for _, match := range patchHeader.FindAllStringSubmatch(text, -1) {
		if isProtectedPath(match[1]) {
			return true
		}
	}
	return false
}

// --- shell command matching (quote-aware tokeniser, not a parser) ---

type tokenKind int

const (
	tokWord tokenKind = iota
	tokSep
	tokRedir
	tokDup
)

type token struct {
	kind tokenKind
	val  string
}

func tokenizeShell(command string) []token {
	r := []rune(command)
	var tokens []token
	i := 0
	appendWord := func(s string) { tokens = append(tokens, token{tokWord, s}) }
	for i < len(r) {
		c := r[i]
		if isSpace(c) {
			i++
			continue
		}
		if c == '\'' || c == '"' || c == '`' {
			text, next := scanQuoted(r, i)
			appendWord(text)
			i = next
			continue
		}
		if c == ';' || c == '\n' {
			tokens = append(tokens, token{tokSep, ";"})
			i++
			continue
		}
		if c == '|' || c == '&' {
			if c == '&' && i+1 < len(r) && r[i+1] == '>' {
				// &> or &>> redirect; target is the next word.
				tokens = append(tokens, token{tokRedir, "&>"})
				i += 2
				if i < len(r) && r[i] == '>' {
					i++
				}
				continue
			}
			tokens = append(tokens, token{tokSep, ";"})
			if i+1 < len(r) && r[i+1] == c {
				i += 2
			} else {
				i++
			}
			continue
		}
		if c >= '0' && c <= '9' {
			j := i
			for j < len(r) && r[j] >= '0' && r[j] <= '9' {
				j++
			}
			if j < len(r) && r[j] == '>' {
				j++
				if j < len(r) && r[j] == '>' {
					j++
				}
				if j+1 < len(r) && r[j] == '&' {
					// fd duplication (2>&1) is not a file write target.
					j++
					for j < len(r) && (isWordRune(r[j])) {
						j++
					}
					tokens = append(tokens, token{tokDup, ""})
				} else {
					tokens = append(tokens, token{tokRedir, ">"})
				}
				i = j
				continue
			}
		}
		if c == '>' {
			if i+1 < len(r) && r[i+1] == '&' {
				j := i + 2
				for j < len(r) && isWordRune(r[j]) {
					j++
				}
				tokens = append(tokens, token{tokDup, ""})
				i = j
				continue
			}
			// An arrow (->) is literal text, not a redirect.
			if i > 0 && r[i-1] == '-' && (i < 2 || isSpace(r[i-2]) || strings.ContainsRune(";|&(", r[i-2])) {
				appendWord("->")
				i++
				continue
			}
			tokens = append(tokens, token{tokRedir, ">"})
			i++
			if i < len(r) && r[i] == '>' {
				i++
			}
			continue
		}
		if c == '<' {
			i++
			continue
		}
		// Regular word, possibly with embedded quoted sections.
		var sb strings.Builder
		for i < len(r) {
			c = r[i]
			if isSpace(c) || strings.ContainsRune(";|&<>\n", c) {
				break
			}
			if c == '\'' || c == '"' || c == '`' {
				text, next := scanQuoted(r, i)
				sb.WriteString(text)
				i = next
				continue
			}
			if c == '\\' && i+1 < len(r) && (isSpace(r[i+1]) || strings.ContainsRune("\"'`;|&<>", r[i+1])) {
				sb.WriteRune(r[i+1])
				i += 2
				continue
			}
			sb.WriteRune(c)
			i++
		}
		appendWord(sb.String())
	}
	return tokens
}

func scanQuoted(r []rune, i int) (string, int) {
	quote := r[i]
	j := i + 1
	var sb strings.Builder
	for j < len(r) && r[j] != quote {
		if r[j] == '\\' && quote != '\'' && j+1 < len(r) && (r[j+1] == quote || r[j+1] == '\\') {
			sb.WriteRune(r[j+1])
			j += 2
			continue
		}
		sb.WriteRune(r[j])
		j++
	}
	if j < len(r) {
		j++
	}
	return sb.String(), j
}

func isWordRune(r rune) bool {
	return r == '-' || r == '_' || unicode.IsLetter(r) || unicode.IsDigit(r)
}

func isAssignment(word string) bool {
	eq := strings.IndexByte(word, '=')
	if eq <= 0 {
		return false
	}
	for _, c := range word[:eq] {
		if c != '_' && !unicode.IsLetter(c) && !unicode.IsDigit(c) {
			return false
		}
	}
	return true
}

func baseCommand(word string) string {
	word = strings.TrimLeft(word, "(")
	word = strings.ReplaceAll(word, "\\", "/")
	if idx := strings.LastIndexByte(word, '/'); idx >= 0 {
		word = word[idx+1:]
	}
	return strings.ToLower(word)
}

func shellWritesProtected(command string) bool {
	tokens := tokenizeShell(command)
	// Redirect targets anywhere in the command.
	for idx, tok := range tokens {
		if tok.kind != tokRedir {
			continue
		}
		for _, next := range tokens[idx+1:] {
			if next.kind == tokSep {
				break
			}
			if next.kind == tokWord {
				if isProtectedPath(next.val) {
					return true
				}
				break
			}
		}
	}
	// Verb segments split on separators (chains, pipes).
	var words []string
	flush := func() bool {
		if segmentWritesProtected(words) {
			return true
		}
		words = nil
		return false
	}
	for _, tok := range tokens {
		switch tok.kind {
		case tokSep:
			if flush() {
				return true
			}
		case tokWord:
			words = append(words, tok.val)
		}
	}
	return flush()
}

func segmentWritesProtected(words []string) bool {
	idx := 0
	for idx < len(words) {
		base := baseCommand(words[idx])
		if isAssignment(words[idx]) {
			idx++
			continue
		}
		if base == "sudo" || base == "env" || base == "command" || base == "time" {
			idx++
			if base == "env" {
				for idx < len(words) && isAssignment(words[idx]) {
					idx++
				}
			}
			continue
		}
		break
	}
	if idx >= len(words) {
		return false
	}
	verb := baseCommand(words[idx])
	args := words[idx+1:]
	var positional []string
	afterDashDash := false
	for _, arg := range args {
		switch {
		case afterDashDash:
			positional = append(positional, arg)
		case arg == "--":
			afterDashDash = true
		case strings.HasPrefix(arg, "-") && arg != "-":
			// option; its value (if a separate word) stays positional and
			// cannot create a false destination for cp/mv/ln last-word checks
			// beyond what the old regexes risked.
		default:
			positional = append(positional, arg)
		}
	}
	anyProtected := func() bool {
		for _, pos := range positional {
			if isProtectedPath(pos) {
				return true
			}
		}
		return false
	}
	switch verb {
	case "cp", "mv":
		return len(positional) >= 2 && isProtectedPath(positional[len(positional)-1])
	case "ln":
		// Only forced link creation overwrites a destination (legacy regex
		// required -sf/-f); plain `ln -s` to a fresh link name stays allowed.
		forced := false
		for _, arg := range args {
			if arg == "-f" || arg == "-sf" {
				forced = true
			}
		}
		return forced && len(positional) >= 2 && isProtectedPath(positional[len(positional)-1])
	case "rm", "tee":
		return anyProtected()
	case "sed":
		for _, arg := range args {
			if arg == "-i" || strings.HasPrefix(arg, "-i.") || arg == "--in-place" || strings.HasPrefix(arg, "--in-place=") {
				return anyProtected()
			}
		}
	}
	return false
}

// Check returns the base block reason for a PreToolUse payload, or "" to allow it.
func Check(payload []byte) string {
	decoder := json.NewDecoder(bytes.NewReader(payload))
	decoder.UseNumber()
	var value any
	if err := decoder.Decode(&value); err != nil {
		return ReasonParse
	}
	if _, err := decoder.Token(); err != io.EOF {
		return ReasonParse
	}
	data, ok := value.(map[string]any)
	if !ok {
		return ReasonShape
	}
	tool, ok := data["tool_name"].(string)
	if !ok {
		return ReasonShape
	}
	input := map[string]any{}
	if truthy(data["tool_input"]) {
		if input, ok = data["tool_input"].(map[string]any); !ok {
			return ReasonInput
		}
	}

	switch tool {
	case "Edit", "Write", "MultiEdit", "apply_patch":
		var target any = ""
		selected := ""
		for _, key := range []string{"file_path", "path", "filePath", "patch"} {
			if truthy(input[key]) {
				target = input[key]
				selected = key
				break
			}
		}
		text, ok := target.(string)
		if !ok {
			// No harness sends this shape, so fail safe.
			return ReasonShape
		}
		if selected == "patch" {
			if isProtectedPatch(text) {
				return ReasonProtected
			}
		} else if isProtectedPath(text) {
			return ReasonProtected
		}
		return ""
	case "Bash", "PowerShell":
	default:
		return ""
	}

	command, ok := input["command"].(string)
	if !ok || strings.TrimFunc(command, isSpace) == "" {
		return ReasonEmpty
	}
	for _, pattern := range patterns {
		if pattern.rx.MatchString(command) {
			return pattern.reason
		}
	}
	if shellWritesProtected(command) {
		return ReasonShell
	}
	return ""
}

// Output renders the hook response like Python's json.dumps with default separators.
func Output(decision, reason string) []byte {
	quote := func(text string) string {
		encoded, _ := json.Marshal(text)
		return string(encoded)
	}
	return []byte(`{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": ` +
		quote(decision) + `, "permissionDecisionReason": ` + quote(reason) + "}}\n")
}

// truthy follows Python truthiness for decoded JSON values.
func truthy(value any) bool {
	switch typed := value.(type) {
	case nil:
		return false
	case bool:
		return typed
	case json.Number:
		number, _ := strconv.ParseFloat(string(typed), 64)
		return number != 0
	case string:
		return typed != ""
	case []any:
		return len(typed) > 0
	case map[string]any:
		return len(typed) > 0
	}
	return true
}

// isSpace matches Python's str.isspace, which str.strip() uses.
func isSpace(r rune) bool {
	return r >= '\t' && r <= '\r' || r >= 0x1c && r <= 0x1f || r == 0x85 || unicode.Is(unicode.Z, r)
}
