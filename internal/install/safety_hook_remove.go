package install

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"slices"
	"strings"
	"unicode/utf8"
)

// SafetyHookRemovalEntry is one planned legacy safety-hook removal.
type SafetyHookRemovalEntry struct {
	Harness      string
	Target       string
	Action       string // hook_remove | hook_delete_plugin
	BeforeSHA256 string
	AfterSHA256  *string
	BeforeBytes  []byte
	AfterBytes   []byte
	Mode         os.FileMode
}

// SafetyHookSkip is a file that planning deliberately did not change.
type SafetyHookSkip struct {
	Harness         string `json:"harness"`
	Target          string `json:"target"`
	Reason          string `json:"reason"`
	Manual          string `json:"manual_steps"`
	legacyReference bool
}

// SafetyHookRemovalPlan is the zero-write result of planning a removal.
type SafetyHookRemovalPlan struct {
	Home    string
	Entries []SafetyHookRemovalEntry
	Skipped []SafetyHookSkip
}

// historicalPluginSHA256 holds the exact hashes of the shipped plugins
// through v0.7.2.
var historicalPluginSHA256 = []string{
	"ae486aa533c54ec49f3c681951d7ebe7afabaf51147a62691c0d41c29b5a2f41",
	"48b27c1c1fd5713f851de1ed8e44409e8b802bab382961519893e9ef8ca41c8c",
	"cb58d5679b07e677b21680b88bdf3d7ef49b6ca7dcec9f0428b2eb4365244d5f",
}

const (
	hookRemoveAction       = "hook_remove"
	hookDeletePluginAction = "hook_delete_plugin"

	safetyHookManualJSON    = "No file was changed. Inspect the hook entry at the reported path and remove it manually only if it is the legacy Engentic one-way-door hook; keep every other hook unchanged."
	safetyHookManualPlugin  = "No file was changed. Inspect the plugin at the reported path; remove it manually only if it is the legacy Engentic one-way-door guard, otherwise keep it."
	safetyHookManualMalform = "No file was changed because the JSON could not be verified. Fix or inspect the file at the reported path manually; the legacy hook entry, if present, was left untouched."
	safetyHookManualPath    = "No file was changed. Path-safety checks refused this hook target. Resolve the redirect or symlink so the config lives under the home directory, or remove the legacy hook entry manually at the reported path; keep every other hook unchanged."
)

// safetyHookRemovalTarget resolves one harness hook target with the same
// path discovery the installer uses, then applies install path safety.
func safetyHookTargetPath(home, harness string) (string, bool) {
	switch harness {
	case "claude-code":
		return filepath.Join(toklessConfigPath(home, "CLAUDE_CONFIG_DIR", filepath.Join(home, ".claude")), "settings.json"), true
	case "codex":
		return filepath.Join(toklessConfigPath(home, "CODEX_HOME", filepath.Join(home, ".codex")), "hooks.json"), true
	case "opencode":
		dir, _ := openCodeConfigPaths(home)
		return filepath.Join(dir, "plugins", "engentic-one-way-door-guard.ts"), true
	default:
		return "", false
	}
}

// checkLegacyHookInstall keeps a release switch from breaking the old
// stable hooks link. Cleanup stays an explicit, backed-up operation.
func checkLegacyHookInstall(home string) error {
	if runtime.GOOS == "windows" {
		return nil
	}
	assets := filepath.Join(home, ".agents", "engentic")
	hooks := filepath.Join(assets, "hooks")
	target, err := os.Readlink(hooks)
	if err != nil {
		return nil
	}
	if !filepath.IsAbs(target) {
		target = filepath.Join(assets, target)
	}
	if !samePath(filepath.Clean(target), filepath.Join(assets, "current", "hooks")) {
		return nil
	}
	plan, err := planSafetyHookRemovalMode(home, []string{"claude-code", "codex"}, true)
	if err != nil {
		return err
	}
	usesWrapper := func(data []byte) bool {
		return hookConfigMatches(data, legacyWrapperName, func(entry map[string]any) bool {
			command, _ := entry["command"].(string)
			token := extractHookScriptToken(command)
			return filepath.Base(token) == legacyWrapperName && isStrictlyInsideDir(expandHomePrefix(token, home), hooks)
		})
	}
	for _, entry := range plan.Entries {
		if usesWrapper(entry.BeforeBytes) {
			return legacyHookInstallError(entry.Target, home)
		}
	}
	for _, skip := range plan.Skipped {
		if skip.Manual == safetyHookManualPath {
			return legacyHookInstallError(skip.Target, home)
		}
		if skip.Manual == safetyHookManualJSON || skip.legacyReference {
			data, err := readRegularNoFollow(skip.Target)
			if os.IsNotExist(err) {
				continue
			}
			if err != nil {
				return err
			}
			if usesWrapper(data) {
				return legacyHookInstallError(skip.Target, home)
			}
		}
	}
	return nil
}

func legacyHookInstallError(target, home string) error {
	return fmt.Errorf("install would remove the legacy hook script used by %s. Configure native permissions and sandboxing, then run engentic doctor%s for removal instructions", target, flagArg("home", home))
}

func safetyHookRemovalTarget(home, harness string) (string, error) {
	target, ok := safetyHookTargetPath(home, harness)
	if !ok {
		return "", nil
	}
	rel, err := filepath.Rel(home, target)
	if err != nil || !filepath.IsLocal(rel) {
		return "", fmt.Errorf("safety hook target %s is outside the install home %s", target, home)
	}
	if err := checkMigrationAncestors(target, home); err != nil {
		return "", err
	}
	return target, nil
}

// planSafetyHookRemoval plans (never writes) legacy safety-hook removal for
// the requested harnesses. Path-safety problems are errors and abort the
// whole plan; malformed or ambiguous files become per-file skips.
func planSafetyHookRemoval(home string, harnesses []string) (*SafetyHookRemovalPlan, error) {
	return planSafetyHookRemovalMode(home, harnesses, false)
}

// planSafetyHookRemovalMode optionally (uninstall) turns path refusals into
// per-harness skips instead of aborting: uninstall must still remove shared
// assets for users whose config dir is symlinked or redirected outside home.
func planSafetyHookRemovalMode(home string, harnesses []string, collectRefusals bool) (*SafetyHookRemovalPlan, error) {
	plan := &SafetyHookRemovalPlan{Home: home}
	for _, harness := range harnesses {
		if harness != "claude-code" && harness != "codex" && harness != "opencode" {
			continue
		}
		rawTarget, ok := safetyHookTargetPath(home, harness)
		if !ok {
			continue
		}
		// A config dir redirected outside home whose file does not exist
		// holds no hook: move on before any path refusal so one harness
		// cannot block the others (and uninstall does not warn about a
		// file that was never there). Existing files keep the refusal.
		if _, err := os.Lstat(rawTarget); os.IsNotExist(err) {
			continue
		}
		target, err := safetyHookRemovalTarget(home, harness)
		if err != nil {
			if collectRefusals {
				p, _ := safetyHookTargetPath(home, harness)
				plan.Skipped = append(plan.Skipped, SafetyHookSkip{
					Harness: harness, Target: p,
					Reason: err.Error(), Manual: safetyHookManualPath,
				})
				continue
			}
			return nil, err
		}
		info, statErr := os.Lstat(target)
		if os.IsNotExist(statErr) {
			continue
		}
		if statErr != nil {
			return nil, fmt.Errorf("stat safety hook target %s: %w", target, statErr)
		}
		if err := preflightWriteTarget(target, false); err != nil {
			if collectRefusals {
				plan.Skipped = append(plan.Skipped, SafetyHookSkip{
					Harness: harness, Target: target,
					Reason: err.Error(), Manual: safetyHookManualPath,
				})
				continue
			}
			return nil, err
		}
		data, err := os.ReadFile(target)
		if err != nil {
			return nil, fmt.Errorf("read safety hook target %s: %w", target, err)
		}
		beforeSHA := sha256Hex(data)
		entry := SafetyHookRemovalEntry{
			Harness: harness, Target: target, BeforeSHA256: beforeSHA,
			BeforeBytes: data, Mode: info.Mode().Perm(),
		}
		if harness == "opencode" {
			if !slices.Contains(historicalPluginSHA256, beforeSHA) {
				plan.Skipped = append(plan.Skipped, SafetyHookSkip{
					Harness: harness, Target: target,
					Reason: "plugin content does not match any verified Engentic release",
					Manual: safetyHookManualPlugin,
				})
				continue
			}
			entry.Action = hookDeletePluginAction
			plan.Entries = append(plan.Entries, entry)
			continue
		}
		after, changed, ambiguous, malformed := removeVerifiedSafetyHooks(data, harness)
		if malformed {
			// A file the removal planner cannot parse can still hold a legacy
			// reference. Keep this evidence separate from verified ownership.
			plan.Skipped = append(plan.Skipped, SafetyHookSkip{
				Harness: harness, Target: target,
				Reason:          "hook JSON is malformed or has an unexpected shape and was not rewritten",
				Manual:          safetyHookManualMalform,
				legacyReference: hookConfigMatches(data, "one-way-door", looksLikeEngenticHook),
			})
			continue
		}
		if ambiguous {
			plan.Skipped = append(plan.Skipped, SafetyHookSkip{
				Harness: harness, Target: target,
				Reason: "a hook entry looks like the legacy Engentic one-way-door hook but differs from every verified form (matcher, timeout, arguments, or command) and was kept",
				Manual: safetyHookManualJSON,
			})
		}
		if !changed {
			continue
		}
		afterSHA := sha256Hex(after)
		entry.Action = hookRemoveAction
		entry.AfterBytes = after
		entry.AfterSHA256 = &afterSHA
		plan.Entries = append(plan.Entries, entry)
	}
	return plan, nil
}

// Inspect decoded hook fields for guidance while keeping removal strict.
func hookConfigMatches(data []byte, malformedHint string, match func(map[string]any) bool) bool {
	config, err := stripJSONC(string(data))
	if err != nil {
		return strings.Contains(string(data), malformedHint)
	}
	doc, err := decodePlainObject([]byte(config))
	if err != nil {
		return strings.Contains(config, malformedHint)
	}
	return containsHookCommand(doc["hooks"], match)
}

func containsHookCommand(node any, match func(map[string]any) bool) bool {
	switch value := node.(type) {
	case map[string]any:
		if (value["command"] != nil || value["commandWindows"] != nil) && match(value) {
			return true
		}
		for _, child := range value {
			if containsHookCommand(child, match) {
				return true
			}
		}
	case []any:
		return slices.ContainsFunc(value, func(child any) bool { return containsHookCommand(child, match) })
	}
	return false
}

func hasLegacyHookEntries(raw []byte) bool {
	value, err := decodePlain(raw)
	return err == nil && containsHookCommand(value, looksLikeEngenticHook)
}

func sha256Hex(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

// --- raw-preserving JSON ----------------------------------------------------
//
// Unrelated values stay as json.RawMessage source text and are emitted
// verbatim, so key order, number lexemes and string escapes in untouched
// parts of a user's settings file never change. Only containers on the
// path to a removed entry are rebuilt.

type rawObject struct {
	keys   []string
	values map[string]json.RawMessage
}

func newRawObject() *rawObject { return &rawObject{values: map[string]json.RawMessage{}} }

func (o *rawObject) get(key string) (json.RawMessage, bool) {
	v, ok := o.values[key]
	return v, ok
}

func (o *rawObject) set(key string, value json.RawMessage) {
	if _, ok := o.values[key]; !ok {
		o.keys = append(o.keys, key)
	}
	o.values[key] = value
}

func (o *rawObject) delete(key string) {
	if _, ok := o.values[key]; !ok {
		return
	}
	delete(o.values, key)
	for i, k := range o.keys {
		if k == key {
			o.keys = append(o.keys[:i], o.keys[i+1:]...)
			break
		}
	}
}

// marshalKey renders a key verbatim (no HTML escaping of &, <, >).
func marshalKey(k string) []byte {
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(k)
	return bytes.TrimSpace(buf.Bytes())
}

// marshal renders the object with closing brace at indent. Raw values are
// written verbatim (trimmed of surrounding whitespace only).
func (o *rawObject) marshal(indent string) []byte {
	if len(o.keys) == 0 {
		return []byte("{}")
	}
	var buf bytes.Buffer
	buf.WriteString("{\n")
	for i, k := range o.keys {
		if i > 0 {
			buf.WriteString(",\n")
		}
		kb := marshalKey(k)
		buf.WriteString(indent + "  ")
		buf.Write(kb)
		buf.WriteString(": ")
		buf.Write(bytes.TrimSpace(o.values[k]))
	}
	buf.WriteString("\n" + indent + "}")
	return buf.Bytes()
}

func marshalRawArray(items []json.RawMessage, indent string) []byte {
	if len(items) == 0 {
		return []byte("[]")
	}
	var buf bytes.Buffer
	buf.WriteString("[\n")
	for i, it := range items {
		if i > 0 {
			buf.WriteString(",\n")
		}
		buf.WriteString(indent + "  ")
		buf.Write(bytes.TrimSpace(it))
	}
	buf.WriteString("\n" + indent + "]")
	return buf.Bytes()
}

func parseRawObject(raw []byte) (*rawObject, error) {
	dec := json.NewDecoder(bytes.NewReader(raw))
	tok, err := dec.Token()
	if err != nil {
		return nil, err
	}
	if d, ok := tok.(json.Delim); !ok || d != '{' {
		return nil, fmt.Errorf("expected JSON object")
	}
	obj := newRawObject()
	for dec.More() {
		kt, err := dec.Token()
		if err != nil {
			return nil, err
		}
		key, ok := kt.(string)
		if !ok {
			return nil, fmt.Errorf("object key is not a string")
		}
		var rm json.RawMessage
		if err := dec.Decode(&rm); err != nil {
			return nil, err
		}
		obj.set(key, rm)
	}
	if _, err := dec.Token(); err != nil {
		return nil, err
	}
	return obj, nil
}

func parseRawArray(raw []byte) ([]json.RawMessage, error) {
	var arr []json.RawMessage
	if err := json.Unmarshal(raw, &arr); err != nil {
		return nil, err
	}
	return arr, nil
}

func decodePlain(raw []byte) (any, error) {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var v any
	if err := dec.Decode(&v); err != nil {
		return nil, err
	}
	return v, nil
}

func decodePlainObject(raw []byte) (map[string]any, error) {
	v, err := decodePlain(raw)
	if err != nil {
		return nil, err
	}
	m, ok := v.(map[string]any)
	if !ok {
		return nil, fmt.Errorf("expected JSON object")
	}
	return m, nil
}

// hasUnpairedSurrogateEscape reports a \uD800-\uDFFF escape inside a JSON
// string that is not part of a valid surrogate pair. Go's decoder would
// silently replace it with U+FFFD, changing user data.
func hasUnpairedSurrogateEscape(data []byte) bool {
	hex4 := func(i int) (int, bool) {
		if i+4 > len(data) {
			return 0, false
		}
		v := 0
		for _, c := range data[i : i+4] {
			v <<= 4
			switch {
			case c >= '0' && c <= '9':
				v += int(c - '0')
			case c >= 'a' && c <= 'f':
				v += int(c-'a') + 10
			case c >= 'A' && c <= 'F':
				v += int(c-'A') + 10
			default:
				return 0, false
			}
		}
		return v, true
	}
	inStr := false
	for i := 0; i < len(data); i++ {
		c := data[i]
		if !inStr {
			if c == '"' {
				inStr = true
			}
			continue
		}
		if c == '"' {
			inStr = false
			continue
		}
		if c != '\\' || i+1 >= len(data) {
			continue
		}
		if data[i+1] != 'u' {
			i++ // skip escaped char
			continue
		}
		v, ok := hex4(i + 2)
		if !ok {
			return true
		}
		i += 5 // now at last hex digit; loop increments past it
		switch {
		case v >= 0xD800 && v <= 0xDBFF: // high surrogate: need \uDC00-DFFF next
			if i+2 >= len(data) || data[i+1] != '\\' || data[i+2] != 'u' {
				return true
			}
			v2, ok2 := hex4(i + 3)
			if !ok2 || v2 < 0xDC00 || v2 > 0xDFFF {
				return true
			}
			i += 6 // consume the low-surrogate escape except its last digit handling
		case v >= 0xDC00 && v <= 0xDFFF: // lone low surrogate
			return true
		}
	}
	return false
}

// --- verified templates -----------------------------------------------------

type hookTemplate struct {
	matcher string
	hooks   []map[string]any
}

func mustTemplateMap(s string) map[string]any {
	m, err := decodePlainObject([]byte(s))
	if err != nil {
		panic(err)
	}
	return m
}

func templateGroup(matcher string, hooks ...string) hookTemplate {
	t := hookTemplate{matcher: matcher}
	for _, h := range hooks {
		t.hooks = append(t.hooks, mustTemplateMap(h))
	}
	return t
}

var claudePOSIXHook = `{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh","timeout":5}`
var claudeWindowsHook = `{"type":"command","command":"engentic.exe","args":["hook","one-way-door"],"timeout":5}`
var codexCombinedHook = `{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","commandWindows":"engentic.exe hook one-way-door --decision deny","timeout":5}`
var codexPOSIXHook = `{"type":"command","command":"$HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny","timeout":5}`
var codexWindowsHook = `{"type":"command","commandWindows":"engentic.exe hook one-way-door --decision deny","timeout":5}`

func safetyHookTemplates(harness string) []hookTemplate {
	switch harness {
	case "claude-code":
		return []hookTemplate{
			templateGroup("Bash|Write|Edit|MultiEdit", claudePOSIXHook),
			templateGroup("Bash|PowerShell|Write|Edit|MultiEdit", claudeWindowsHook),
		}
	case "codex":
		return []hookTemplate{
			templateGroup("Bash|apply_patch", codexCombinedHook),
			templateGroup("Bash|apply_patch", codexPOSIXHook),
			templateGroup("Bash|apply_patch", codexWindowsHook),
		}
	}
	return nil
}

const legacyWrapperName = "one-way-door-guard.sh"

// Recognize actual wrapper or legacy CLI invocations. An unrelated command
// can use the words "one-way-door" without depending on Engentic.
func looksLikeEngenticHook(entry map[string]any) bool {
	for _, key := range []string{"command", "commandWindows"} {
		command, _ := entry[key].(string)
		if filepath.Base(extractHookScriptToken(command)) == legacyWrapperName {
			return true
		}

		// Native Windows forms can place the subcommand in a separate args
		// field. Normalize path separators before tokenizing the executable.
		words := splitShellWords(strings.ReplaceAll(command, "\\", "/"))
		if len(words) == 0 {
			continue
		}
		switch strings.ToLower(filepath.Base(words[0])) {
		case "engentic", "engentic.exe", "agent-kit", "agent-kit.exe":
		default:
			continue
		}
		if key == "command" && len(words) == 1 {
			switch args := entry["args"].(type) {
			case string:
				words = append(words, splitShellWords(args)...)
			case []any:
				for _, arg := range args {
					text, _ := arg.(string)
					words = append(words, text)
				}
			}
		}
		if len(words) >= 3 && words[1] == "hook" && words[2] == "one-way-door" {
			return true
		}
	}
	return false
}

func entryMatchesTemplate(entry map[string]any, matcher string, templates []hookTemplate) bool {
	for _, t := range templates {
		if t.matcher != matcher {
			continue
		}
		for _, th := range t.hooks {
			if reflect.DeepEqual(entry, th) {
				return true
			}
		}
	}
	return false
}

// removeVerifiedSafetyHooks removes only exact-template entries. It returns
// the new bytes, whether anything changed, whether an ambiguous
// Engentic-looking entry was kept, and whether the document was malformed.
func removeVerifiedSafetyHooks(data []byte, harness string) (after []byte, changed, ambiguous, malformed bool) {
	if !json.Valid(data) || !utf8.Valid(data) || hasUnpairedSurrogateEscape(data) {
		return nil, false, false, true
	}
	root, err := parseRawObject(data)
	if err != nil {
		return nil, false, false, true
	}
	hooksRaw, ok := root.get("hooks")
	if !ok {
		return data, false, false, false
	}
	hooksObj, err := parseRawObject(hooksRaw)
	if err != nil {
		return nil, false, false, true
	}
	preRaw, ok := hooksObj.get("PreToolUse")
	if !ok {
		return data, false, hasLegacyHookEntries(hooksRaw), false
	}
	preArr, err := parseRawArray(preRaw)
	if err != nil {
		return nil, false, false, true
	}
	templates := safetyHookTemplates(harness)
	newGroups := make([]json.RawMessage, 0, len(preArr))
	for _, gv := range preArr {
		group, err := parseRawObject(gv)
		if err != nil {
			return nil, false, false, true
		}
		hooksInnerRaw, ok := group.get("hooks")
		if !ok {
			newGroups = append(newGroups, gv)
			continue
		}
		innerArr, err := parseRawArray(hooksInnerRaw)
		if err != nil {
			return nil, false, false, true
		}
		var matcher string
		if mv, ok := group.get("matcher"); ok {
			if s, err := decodePlain(mv); err == nil {
				matcher, _ = s.(string)
			}
		}
		kept := make([]json.RawMessage, 0, len(innerArr))
		dropped := false
		for _, hv := range innerArr {
			entryMap, err := decodePlainObject(hv)
			if err != nil {
				kept = append(kept, hv)
				continue
			}
			if entryMatchesTemplate(entryMap, matcher, templates) {
				changed = true
				dropped = true
				continue
			}
			kept = append(kept, hv)
		}
		if !dropped {
			newGroups = append(newGroups, gv)
			continue
		}
		if len(kept) == 0 {
			continue // group emptied by removal: drop it entirely
		}
		group.set("hooks", marshalRawArray(kept, "        "))
		newGroups = append(newGroups, group.marshal("      "))
	}
	if !changed {
		return data, false, hasLegacyHookEntries(hooksRaw), false
	}
	if len(newGroups) == 0 {
		hooksObj.delete("PreToolUse")
	} else {
		hooksObj.set("PreToolUse", marshalRawArray(newGroups, "    "))
	}
	if len(hooksObj.keys) == 0 {
		root.delete("hooks")
	} else {
		remaining := hooksObj.marshal("  ")
		ambiguous = hasLegacyHookEntries(remaining)
		root.set("hooks", remaining)
	}
	return append(root.marshal(""), '\n'), true, ambiguous, false
}
