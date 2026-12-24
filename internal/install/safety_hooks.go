package install

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"unicode/utf8"
)

// safetyHookTargetPath resolves the harness config file the installer
// writes the safety hook into and removal reads it from. One helper so
// install and removal cannot drift apart.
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

func planSafetyHooks(home string, harnesses []string, assets fs.FS) ([]WritePlan, error) {
	var writes []WritePlan
	for _, harness := range harnesses {
		if _, ok := HookSnippetRelpath(harness, runtime.GOOS); !ok {
			continue // core-only harness: no safety hook planned, never an error
		}
		target, ok := safetyHookTargetPath(home, harness)
		if !ok {
			continue
		}
		rel, err := filepath.Rel(home, target)
		if err != nil || !filepath.IsLocal(rel) {
			return nil, fmt.Errorf("safety hook target is outside the install home: %s", target)
		}
		if err := checkMigrationAncestors(target, home); err != nil {
			return nil, err
		}
		if err := preflightWriteTarget(target, true); err != nil {
			return nil, err
		}
		before, err := os.ReadFile(target)
		exists := err == nil
		if err != nil && !os.IsNotExist(err) {
			return nil, err
		}
		snippet, _ := HookSnippetRelpath(harness, runtime.GOOS)
		after, err := fs.ReadFile(assets, snippet)
		if err != nil {
			return nil, err
		}
		if harness != "opencode" {
			after, err = mergeSafetyHook(before, after)
			if err != nil {
				return nil, fmt.Errorf("cannot install safety hook in %s: %w", target, err)
			}
		} else if exists && !bytes.Equal(before, after) {
			return nil, fmt.Errorf("refusing to replace existing safety hook plugin: %s", target)
		}
		if bytes.Equal(before, after) {
			continue
		}
		var beforeSHA *string
		if exists {
			sum := sha256Bytes(before)
			beforeSHA = &sum
		}
		// Configs can contain credentials. The preview reports paths and hashes only.
		writes = append(writes, WritePlan{
			Harness: harness, Target: target, Exists: exists,
			BeforeBytes: len(before), AfterBytes: len(after),
			BeforeSHA256: beforeSHA, AfterSHA256: sha256Bytes(after),
			hasSHAs: true, safetyHook: after,
		})
	}
	return writes, nil
}

func mergeSafetyHook(before, snippet []byte) ([]byte, error) {
	var asset struct {
		Hooks map[string][]json.RawMessage `json:"hooks"`
	}
	if err := json.Unmarshal(snippet, &asset); err != nil {
		return nil, err
	}
	var hook any
	if groups := asset.Hooks["PreToolUse"]; len(groups) != 1 || json.Unmarshal(groups[0], &hook) != nil || hook == nil {
		return nil, fmt.Errorf("expected one PreToolUse hook group in the bundled snippet")
	}
	doc := map[string]json.RawMessage{}
	if before != nil {
		if !utf8.Valid(before) || json.Unmarshal(before, &doc) != nil || doc == nil {
			return nil, fmt.Errorf("expected a UTF-8 JSON object")
		}
	}
	hooks := map[string]json.RawMessage{}
	if raw, ok := doc["hooks"]; ok {
		if json.Unmarshal(raw, &hooks) != nil || hooks == nil {
			return nil, fmt.Errorf("expected hooks to be an object")
		}
	}
	var groups []json.RawMessage
	if raw, ok := hooks["PreToolUse"]; ok {
		if json.Unmarshal(raw, &groups) != nil || groups == nil {
			return nil, fmt.Errorf("expected PreToolUse to be an array")
		}
	}
	for _, group := range groups {
		var existing any
		if json.Unmarshal(group, &existing) == nil && reflect.DeepEqual(existing, hook) {
			return before, nil
		}
	}
	hooks["PreToolUse"], _ = json.Marshal(append(groups, asset.Hooks["PreToolUse"][0]))
	doc["hooks"], _ = json.Marshal(hooks)
	after, err := json.MarshalIndent(doc, "", "  ")
	return append(after, '\n'), err
}
