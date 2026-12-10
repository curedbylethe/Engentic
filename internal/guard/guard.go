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

// Block reasons, byte-identical to the Python guard.
const (
	ReasonParse       = "One-way-door guard could not parse tool payload; interrupting before continuing."
	ReasonShape       = "One-way-door guard received unexpected payload shape; interrupting first."
	ReasonInput       = "One-way-door guard received non-object tool_input; interrupting first."
	ReasonEmpty       = "One-way-door guard received empty Bash command; interrupting first."
	ReasonProtected   = "One-way door (defense in depth): edit targets Aporia or global agent configuration. Confirm first."
	ReasonUnsupported = "One-way-door guard received unsupported --decision value; failing safe to deny."
)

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

var protectedPath = compile(`(?:^|[/<sc>"'=])(?:\.claude|\.codex|\.config/opencode|\.agents/skills|Aporia)(?:/|$|<s>|["'])`)

var patterns = []struct {
	rx     *regexp.Regexp
	reason string
}{
	{
		compile(gitPrefix + `push(?:<s>[^;&|\n]*?)?<s>["']?(?:--force(?:-with-lease|-if-includes)?(?:=<S>*)?|-[A-Za-z]*f[A-Za-z]*|\+<S>+)` + tail),
		"One-way door: git force push or +refspec push. Confirm before pushing.",
	},
	{
		compile(gitPrefix + `reset(?:<s>[^;&|\n]*?)?<s>--hard` + tail),
		"One-way door: git reset --hard discards uncommitted work. Confirm first.",
	},
	{
		compile(gitPrefix + `clean(?:<s>[^;&|\n]*?)?<s>(?:-[A-Za-z]*f[A-Za-z]*|--force)` + tail),
		"One-way door: git clean -f/--force deletes untracked files. Confirm first.",
	},
	{
		compile(`(?:^|[<sc>;&|(\x60/])(?:vercel|netlify|flyctl|wrangler)(?:@<S>*)?(?:<s>[^;&|\n]*?)?<s>["']?(?:--prod(?:=<S>*)?|--target(?:=|<s>+)["']?production|promote|deploy)` + tail),
		"One-way door: production deployment command. Confirm before deploying.",
	},
	{
		compile(`(?:^|[<sc>;&|(\x60/])rm<s>+(?:-[A-Za-z]*(?:r[A-Za-z]*f|f[A-Za-z]*r)[A-Za-z]*|(?:-[rR]|--recursive)<s>+(?:-f|--force)|(?:-f|--force)<s>+(?:-[rR]|--recursive))<s>+(?:/|~|\$HOME|\.\.)`),
		"One-way door: recursive forced deletion targeting root, home, or parent path. Confirm first.",
	},
	{
		// Python: (?:>|>>|\btee\b|...)[^\n]*(?:^|[/\s"'=]). A leading \b becomes a
		// consumed non-word character. A trailing \b folds into the optional
		// [^\n]* run: either the separator follows directly, or the run starts
		// with a non-word character other than a newline. Python's ^ cannot
		// match after a consumed character, so it is dropped from the separator.
		compile(`(?:>[^\n]*|(?:^|[^<w>])(?:tee|sed<s>+-i|cp|mv|rm|ln<s>+-s?f)(?:[^<w>\n][^\n]*)?)[/<sc>"'=](?:\.claude|\.codex|\.config/opencode|\.agents/skills|Aporia)(?:/|$|<s>|["'])`),
		"One-way door: shell command modifies Aporia or global agent configuration. Confirm first.",
	},
}

// Check returns the block reason for a PreToolUse payload, or "" to allow it.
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
		for _, key := range []string{"file_path", "path", "patch"} {
			if truthy(input[key]) {
				target = input[key]
				break
			}
		}
		text, ok := target.(string)
		if !ok {
			// Python would match str(value); no harness sends this shape, so fail safe.
			return ReasonShape
		}
		if protectedPath.MatchString(text) {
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
