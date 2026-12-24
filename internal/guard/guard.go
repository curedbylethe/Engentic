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

const homePrefix = `["']?(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE|(?:[A-Za-z]:|/[A-Za-z])?[/\\](?:Users|home)[/\\][^/\\<sc>"']+|/root)["']?[/\\]+`
const protectedSeg = `(?:\.claude|\.codex|\.config[/\\]opencode|\.agents[/\\]skills)`
const segBoundary = `(?:$|[/\\<sc>"'\x60;&|)\n])`
const segAny = `[^\n;&|]*?[<sc>"'=]`
const verbPrefix = `(?:^|[^<w>.-])`

// Accepted limit: an unquoted -> before a home path is not matched (the '-'
// before '>' fails the redirect alternative).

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
	{
		compile(`(?i)(?:(?:^|[^-\n])>[|&]?[<sc>]*` + homePrefix + protectedSeg + segBoundary +
			`|` + verbPrefix + `(?:tee|mv|rm|sed<s>+(?:-[<w>]+<s>+)*-[<w>]*i<S>*|ln<s>+(?:-[<w>]+<s>+)*-[<w>]*f[<w>]*)` + segAny + homePrefix + protectedSeg + segBoundary +
			`|` + verbPrefix + `cp<s>(?:` + segAny + `)?` + homePrefix + protectedSeg + `(?:[/\\][^\s;&|)"'\x60]*)?["']?(?:[<sc>]+-<S>)*[<sc>]*(?:\\?$|\\?\n|[;&|)\n#"'\x60]|\d*>)` +
			`|` + verbPrefix + `cp<s>+-t<s>*` + homePrefix + protectedSeg + segBoundary + `)`),
		ReasonShell,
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
