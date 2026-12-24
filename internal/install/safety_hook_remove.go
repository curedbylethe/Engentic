package install

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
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
	Harness string `json:"harness"`
	Target  string `json:"target"`
	Reason  string `json:"reason"`
	Manual  string `json:"manual_steps"`
}

// SafetyHookRemovalPlan is the zero-write result of planning a removal.
type SafetyHookRemovalPlan struct {
	Home    string
	Entries []SafetyHookRemovalEntry
	Skipped []SafetyHookSkip
}

// historicalPluginSHA256 holds every distinct shipped plugin content by
// release tag (v0.1.0-v0.4.2, v0.5.0-v0.7.1). The embedded bundle hash is
// added at plan time so a sibling change to the adapter is never stale.
var historicalPluginSHA256 = []string{
	"ae486aa533c54ec49f3c681951d7ebe7afabaf51147a62691c0d41c29b5a2f41",
	"48b27c1c1fd5713f851de1ed8e44409e8b802bab382961519893e9ef8ca41c8c",
}

const (
	hookRemoveAction        = "hook_remove"
	hookDeletePluginAction  = "hook_delete_plugin"
	pluginRelpath           = "adapters/opencode/one-way-door-guard.ts"
	safetyHookManualJSON    = "No file was changed. Inspect the hook entry at the reported path and remove it manually only if it is the legacy Engentic one-way-door hook; keep every other hook unchanged."
	safetyHookManualPlugin  = "No file was changed. Inspect the plugin at the reported path; remove it manually only if it is the legacy Engentic one-way-door guard, otherwise keep it."
	safetyHookManualMalform = "No file was changed because the JSON could not be verified. Fix or inspect the file at the reported path manually; the legacy hook entry, if present, was left untouched."
)

// verifiedPluginSHA256 returns the accepted plugin hashes: every historical
// release plus the plugin embedded in the running binary.
func verifiedPluginSHA256(assets fs.FS) map[string]bool {
	set := make(map[string]bool, len(historicalPluginSHA256)+1)
	for _, h := range historicalPluginSHA256 {
		set[h] = true
	}
	if assets == nil {
		assets = DefaultAssetBundle().FS
	}
	if data, err := fs.ReadFile(assets, pluginRelpath); err == nil {
		sum := sha256.Sum256(data)
		set[hex.EncodeToString(sum[:])] = true
	}
	return set
}

// safetyHookRemovalTarget resolves one harness hook target with the same
// path discovery the installer uses, then applies install path safety.
func safetyHookRemovalTarget(home, harness string) (string, error) {
	var target string
	switch harness {
	case "claude-code":
		target = filepath.Join(toklessConfigPath(home, "CLAUDE_CONFIG_DIR", filepath.Join(home, ".claude")), "settings.json")
	case "codex":
		target = filepath.Join(toklessConfigPath(home, "CODEX_HOME", filepath.Join(home, ".codex")), "hooks.json")
	case "opencode":
		dir, _ := openCodeConfigPaths(home)
		target = filepath.Join(dir, "plugins", "engentic-one-way-door-guard.ts")
	default:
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
func planSafetyHookRemoval(home string, harnesses []string, assets fs.FS) (*SafetyHookRemovalPlan, error) {
	plan := &SafetyHookRemovalPlan{Home: home}
	pluginHashes := verifiedPluginSHA256(assets)
	for _, harness := range harnesses {
		if harness != "claude-code" && harness != "codex" && harness != "opencode" {
			continue
		}
		target, err := safetyHookRemovalTarget(home, harness)
		if err != nil {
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
			if !pluginHashes[beforeSHA] {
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
			plan.Skipped = append(plan.Skipped, SafetyHookSkip{
				Harness: harness, Target: target,
				Reason: "hook JSON is malformed or has an unexpected shape and was not rewritten",
				Manual: safetyHookManualMalform,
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

func sha256Hex(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

// --- ordered JSON -----------------------------------------------------------

type orderedObject struct {
	keys   []string
	values map[string]any
}

func newOrderedObject() *orderedObject {
	return &orderedObject{values: make(map[string]any)}
}

func (o *orderedObject) get(key string) (any, bool) {
	v, ok := o.values[key]
	return v, ok
}

func (o *orderedObject) set(key string, value any) {
	if _, ok := o.values[key]; !ok {
		o.keys = append(o.keys, key)
	}
	o.values[key] = value
}

func (o *orderedObject) delete(key string) {
	if _, ok := o.values[key]; !ok {
		return
	}
	delete(o.values, key)
	o.keys = slices.DeleteFunc(o.keys, func(k string) bool { return k == key })
}

func (o *orderedObject) MarshalJSON() ([]byte, error) {
	var buf bytes.Buffer
	buf.WriteByte('{')
	for i, k := range o.keys {
		if i > 0 {
			buf.WriteByte(',')
		}
		kb, err := json.Marshal(k)
		if err != nil {
			return nil, err
		}
		buf.Write(kb)
		buf.WriteByte(':')
		vb, err := json.Marshal(o.values[k])
		if err != nil {
			return nil, err
		}
		buf.Write(vb)
	}
	buf.WriteByte('}')
	return buf.Bytes(), nil
}

func parseOrderedJSON(data []byte) (any, error) {
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.UseNumber()
	v, err := readOrderedValue(dec)
	if err != nil {
		return nil, err
	}
	if tok, err := dec.Token(); err != io.EOF || tok != nil {
		if err == nil {
			err = fmt.Errorf("unexpected trailing JSON token %v", tok)
		}
		return nil, err
	}
	return v, nil
}

func readOrderedValue(dec *json.Decoder) (any, error) {
	tok, err := dec.Token()
	if err != nil {
		return nil, err
	}
	switch t := tok.(type) {
	case json.Delim:
		switch t {
		case '{':
			obj := newOrderedObject()
			for dec.More() {
				kt, err := dec.Token()
				if err != nil {
					return nil, err
				}
				key, ok := kt.(string)
				if !ok {
					return nil, fmt.Errorf("object key is not a string")
				}
				val, err := readOrderedValue(dec)
				if err != nil {
					return nil, err
				}
				obj.set(key, val)
			}
			if _, err := dec.Token(); err != nil {
				return nil, err
			}
			return obj, nil
		case '[':
			var arr []any
			for dec.More() {
				val, err := readOrderedValue(dec)
				if err != nil {
					return nil, err
				}
				arr = append(arr, val)
			}
			if _, err := dec.Token(); err != nil {
				return nil, err
			}
			if arr == nil {
				arr = []any{}
			}
			return arr, nil
		}
		return nil, fmt.Errorf("unexpected delimiter %q", string(t))
	default:
		return tok, nil
	}
}

func orderedEqual(a, b any) bool {
	ab, err1 := json.Marshal(a)
	bb, err2 := json.Marshal(b)
	return err1 == nil && err2 == nil && bytes.Equal(ab, bb)
}

// --- verified templates -----------------------------------------------------

type hookTemplate struct {
	matcher string
	hooks   []*orderedObject
}

func mustTemplate(s string) *orderedObject {
	v, err := parseOrderedJSON([]byte(s))
	if err != nil {
		panic(err)
	}
	obj, ok := v.(*orderedObject)
	if !ok {
		panic("template is not an object")
	}
	return obj
}

func templateGroup(matcher string, hooks ...string) hookTemplate {
	t := hookTemplate{matcher: matcher}
	for _, h := range hooks {
		// Normalize the hook to the same key order the shipped snippets
		// use; equality is checked on parsed values, not source bytes.
		t.hooks = append(t.hooks, mustTemplate(h))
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

func looksLikeEngenticHook(entry *orderedObject) bool {
	for _, key := range []string{"command", "commandWindows"} {
		v, ok := entry.get(key)
		s, isStr := v.(string)
		if !ok || !isStr {
			continue
		}
		if strings.Contains(s, "one-way-door-guard") {
			return true
		}
		if strings.Contains(s, "engentic.exe") && strings.Contains(s, "one-way-door") {
			return true
		}
	}
	if v, ok := entry.get("args"); ok {
		if arr, isArr := v.([]any); isArr {
			joined := ""
			for _, a := range arr {
				if s, isStr := a.(string); isStr {
					joined += s + " "
				}
			}
			if strings.Contains(joined, "engentic") && strings.Contains(joined, "one-way-door") {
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
	doc, err := parseOrderedJSON(data)
	if err != nil {
		return nil, false, false, true
	}
	root, ok := doc.(*orderedObject)
	if !ok {
		return nil, false, false, true
	}
	hooksVal, ok := root.get("hooks")
	if !ok {
		return data, false, false, false
	}
	hooksObj, ok := hooksVal.(*orderedObject)
	if !ok {
		return nil, false, false, true
	}
	preVal, ok := hooksObj.get("PreToolUse")
	if !ok {
		return data, false, false, false
	}
	preArr, ok := preVal.([]any)
	if !ok {
		return nil, false, false, true
	}
	templates := safetyHookTemplates(harness)
	newGroups := make([]any, 0, len(preArr))
	for _, gv := range preArr {
		group, ok := gv.(*orderedObject)
		if !ok {
			return nil, false, false, true
		}
		hooksInner, ok := group.get("hooks")
		if !ok {
			newGroups = append(newGroups, gv)
			continue
		}
		innerArr, ok := hooksInner.([]any)
		if !ok {
			return nil, false, false, true
		}
		var matcher string
		if mv, ok := group.get("matcher"); ok {
			matcher, _ = mv.(string)
		}
		// Whole-group verified: exact key set, matcher, and every hook.
		if groupVerified(group, templates) {
			changed = true
			continue
		}
		kept := make([]any, 0, len(innerArr))
		for _, hv := range innerArr {
			entry, ok := hv.(*orderedObject)
			if !ok {
				kept = append(kept, hv)
				continue
			}
			if entryMatchesTemplate(entry, matcher, templates) {
				changed = true
				continue
			}
			if looksLikeEngenticHook(entry) {
				ambiguous = true
			}
			kept = append(kept, hv)
		}
		if len(kept) != len(innerArr) {
			ng := newOrderedObject()
			for _, k := range group.keys {
				if k == "hooks" {
					ng.set(k, kept)
				} else {
					ng.set(k, group.values[k])
				}
			}
			newGroups = append(newGroups, ng)
		} else {
			newGroups = append(newGroups, gv)
		}
	}
	if !changed {
		return data, false, ambiguous, false
	}
	if len(newGroups) == 0 {
		hooksObj.delete("PreToolUse")
	} else {
		hooksObj.set("PreToolUse", newGroups)
	}
	if len(hooksObj.keys) == 0 {
		root.delete("hooks")
	}
	out, err := json.MarshalIndent(root, "", "  ")
	if err != nil {
		return nil, false, false, true
	}
	return append(out, '\n'), true, ambiguous, false
}

func groupVerified(group *orderedObject, templates []hookTemplate) bool {
	if len(group.keys) != 2 {
		return false
	}
	mv, ok := group.get("matcher")
	if !ok {
		return false
	}
	matcher, ok := mv.(string)
	if !ok || matcher == "" {
		return false
	}
	hv, ok := group.get("hooks")
	if !ok {
		return false
	}
	inner, ok := hv.([]any)
	if !ok || len(inner) == 0 {
		return false
	}
	for _, t := range templates {
		if t.matcher != matcher || len(inner) != len(t.hooks) {
			continue
		}
		all := true
		for i, entry := range inner {
			eo, ok := entry.(*orderedObject)
			if !ok || !orderedEqual(eo, t.hooks[i]) {
				all = false
				break
			}
		}
		if all {
			return true
		}
	}
	return false
}

func entryMatchesTemplate(entry *orderedObject, matcher string, templates []hookTemplate) bool {
	if !looksLikeEngenticHook(entry) {
		return false
	}
	for _, t := range templates {
		if t.matcher != matcher {
			continue
		}
		for _, th := range t.hooks {
			if orderedEqual(entry, th) {
				return true
			}
		}
	}
	return false
}
