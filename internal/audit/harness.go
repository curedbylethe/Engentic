package audit

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"unicode/utf8"

	"github.com/BurntSushi/toml"
	"github.com/curedbylethe/Engentic/internal/pycompat"
	"github.com/curedbylethe/Engentic/internal/tabtext"
)

const harnessNote = "Static config checks only. Runtime tool-discovery and KV-cache metrics must be measured separately per harness."

type HarnessReport struct {
	Note      string          `json:"note"`
	Harnesses []HarnessResult `json:"harnesses"`
}

type HarnessResult struct {
	Harness          string           `json:"harness"`
	InstructionBytes int64            `json:"instruction_bytes"`
	Findings         []HarnessFinding `json:"findings"`
}

type HarnessFinding struct {
	Severity string `json:"severity"`
	Kind     string `json:"kind"`
	Check    string `json:"check"`
	Detail   string `json:"detail"`
}

// Preserve parent segments for filesystem resolution after a symlink.
func harnessPath(base, name string) string {
	separator := string(filepath.Separator)
	return strings.TrimRight(filepath.FromSlash(base), separator) + separator + filepath.FromSlash(name)
}

func Harness(home string) (HarnessReport, error) {
	if home == "" {
		home = "."
	}
	report := HarnessReport{Note: harnessNote}
	for _, spec := range []struct {
		name, root, instruction, sizeWarning string
		audit                                func(string, *HarnessResult) error
	}{
		{
			"claude-code", ".claude", "CLAUDE.md",
			"CLAUDE.md is %d bytes (>6000B); candidate for modular slimming (measure runtime impact before applying).",
			auditClaude,
		},
		{"codex", ".codex", "AGENTS.md", "Codex AGENTS.md is %d bytes (>6000B).", auditCodex},
		{"opencode", ".config/opencode", "AGENTS.md", "OpenCode AGENTS.md is %d bytes (>6000B).", auditOpenCode},
		{"pi", ".pi/agent", "AGENTS.md", "Pi AGENTS.md is %d bytes (>6000B).", auditPi},
		{"antigravity", ".gemini", "AGENTS.md", "Antigravity AGENTS.md is %d bytes (>6000B).", auditCoreOnly("config/skills", ".gemini/config/skills")},
		{"copilot", ".copilot", "", "Copilot instructions are %d bytes (>6000B).", auditCoreOnly("skills", ".copilot/skills")},
		{"cursor", ".cursor", "", "Cursor instructions are %d bytes (>6000B).", auditCoreOnly("skills", ".cursor/skills")},
	} {
		root := harnessPath(home, spec.root)
		result := HarnessResult{Harness: spec.name, Findings: []HarnessFinding{}}
		instructions, err := statHarnessPath(harnessPath(root, spec.instruction))
		if err != nil {
			return HarnessReport{}, err
		}
		if instructions != nil && instructions.Mode().IsRegular() {
			result.InstructionBytes = instructions.Size()
			if result.InstructionBytes > 6000 {
				result.add("WARN", "static", "instruction-size", fmt.Sprintf(spec.sizeWarning, result.InstructionBytes))
			}
		}
		if err := spec.audit(root, &result); err != nil {
			return HarnessReport{}, err
		}
		report.Harnesses = append(report.Harnesses, result)
	}
	return report, nil
}

func (r HarnessReport) Failed() bool {
	for _, harness := range r.Harnesses {
		for _, finding := range harness.Findings {
			if finding.Severity == "FAIL" {
				return true
			}
		}
	}
	return false
}

func (r HarnessReport) WriteText(w io.Writer) error {
	if _, err := fmt.Fprintln(w, r.Note); err != nil {
		return err
	}
	for _, harness := range r.Harnesses {
		if _, err := fmt.Fprintf(w, "\n== %s (instructions: %d B) ==\n", harness.Harness, harness.InstructionBytes); err != nil {
			return err
		}
		if len(harness.Findings) == 0 {
			if _, err := fmt.Fprintln(w, "  PASS: no static anomalies detected"); err != nil {
				return err
			}
			continue
		}
		tw := tabtext.NewWriter(w)
		fmt.Fprintln(tw, "  SEVERITY\tKIND\tCHECK\tDETAIL")
		for _, finding := range harness.Findings {
			fmt.Fprintf(tw, "  %s\t%s\t%s\t%s\n",
				tabtext.Cell(finding.Severity), tabtext.Cell(finding.Kind),
				tabtext.Cell(finding.Check), tabtext.Cell(finding.Detail))
		}
		if err := tw.Flush(); err != nil {
			return err
		}
	}
	return nil
}

func (r *HarnessResult) add(severity, kind, check, detail string) {
	r.Findings = append(r.Findings, HarnessFinding{severity, kind, check, detail})
}

// auditBrokenSkillLinks is the minimal static audit for core-only harnesses:
// broken skill symlinks under the harness skill root relative to its config
// root. Pi reads the shared ~/.agents/skills root, two levels above
// ~/.pi/agent.
func auditBrokenSkillLinks(root, rel, label string, result *HarnessResult) error {
	broken, err := scanBrokenSymlinks(harnessPath(root, rel))
	if err != nil {
		return err
	}
	if len(broken) > 0 {
		result.add("FAIL", "static", "broken-symlinks", "Broken skill symlinks in "+label+": "+strings.Join(broken, ", "))
	}
	return nil
}

func auditCoreOnly(rel, label string) func(string, *HarnessResult) error {
	return func(root string, result *HarnessResult) error {
		return auditBrokenSkillLinks(root, rel, label, result)
	}
}

func auditPi(root string, result *HarnessResult) error {
	return auditBrokenSkillLinks(root, "../../.agents/skills", ".agents/skills", result)
}

func auditClaude(root string, result *HarnessResult) error {
	broken, err := scanBrokenSymlinks(harnessPath(root, "skills"))
	if err != nil {
		return err
	}
	if len(broken) > 0 {
		result.add("FAIL", "static", "broken-symlinks", "Broken skill symlinks in .claude/skills: "+strings.Join(broken, ", "))
	}

	path := harnessPath(root, "settings.json")
	settings, err := readHarnessJSON(path)
	if err != nil {
		return err
	}
	plugins, err := harnessObject(settings, "enabledPlugins", path)
	if err != nil {
		return err
	}
	var frontendDesign, superpowers bool
	for name, enabled := range plugins {
		if jsonTruthy(enabled) {
			frontendDesign = frontendDesign || strings.Contains(name, "frontend-design")
			superpowers = superpowers || strings.Contains(name, "superpowers")
		}
	}
	if frontendDesign {
		result.add("INFO", "static", "aporia-precedence",
			"frontend-design plugin enabled (retain for unrelated projects; enforce upstream aporia-design precedence in Aporia-opted repos).")
	}
	if superpowers {
		result.add("WARN", "static", "workflow-overlap", "superpowers plugin overlaps personal 6-skill lifecycle.")
	}
	hooks, err := harnessObject(settings, "hooks", path)
	if err != nil {
		return err
	}
	if _, found := hooks["UserPromptSubmit"]; found {
		result.add("WARN", "runtime-unmeasured", "prompt-submit-hook",
			"UserPromptSubmit hook configured; measure actual Claude cache_read_input_tokens impact at runtime before concluding cache loss.")
	}
	return nil
}

func auditCodex(root string, result *HarnessResult) error {
	path := harnessPath(root, "config.toml")
	raw, err := readHarnessConfig(path)
	if err != nil {
		return err
	}
	var config map[string]any
	if _, err := toml.Decode(string(raw), &config); err != nil {
		return fmt.Errorf("%s: invalid TOML configuration", path)
	}
	servers, err := harnessObject(config, "mcp_servers", path)
	if err != nil {
		return err
	}
	for _, name := range slices.Sorted(maps.Keys(servers)) {
		entry, ok := servers[name].(map[string]any)
		if !ok {
			return fmt.Errorf("%s: MCP server must be a table", path)
		}
		stale := hasDownloadsPath(entry["command"])
		switch args := entry["args"].(type) {
		case nil:
		case []any:
			stale = stale || slices.ContainsFunc(args, hasDownloadsPath)
		case []map[string]any:
			for _, arg := range args {
				stale = stale || hasDownloadsPath(arg)
			}
		default:
			return fmt.Errorf("%s: MCP args must be an array", path)
		}
		env, err := harnessObject(entry, "env", path)
		if err != nil {
			return err
		}
		for _, value := range env {
			stale = stale || hasDownloadsPath(value)
		}
		if stale {
			result.add("FAIL", "static", "stale-downloads-path",
				fmt.Sprintf("Codex MCP %s references a /Downloads/ path.", pycompat.Repr(name)))
		}
	}
	if provider, ok := config["model_provider"].(string); ok && provider != "" && provider != "openai" {
		result.add("INFO", "runtime-unmeasured", "proxy-cache",
			"Custom model_provider configured; measure actual Responses API cached_tokens ratio at runtime.")
	}

	path = harnessPath(root, "hooks.json")
	configuredHooks, err := readHarnessJSON(path)
	if err != nil {
		return err
	}
	hooks, err := harnessObject(configuredHooks, "hooks", path)
	if err != nil {
		return err
	}
	if _, found := hooks["UserPromptSubmit"]; found {
		result.add("WARN", "runtime-unmeasured", "prompt-submit-hook",
			"Codex UserPromptSubmit hook present; verify runtime prefix stability separately from Claude Code.")
	}
	return nil
}

func hasDownloadsPath(value any) bool {
	return strings.Contains(fmt.Sprint(value), "/Downloads/")
}

func auditOpenCode(root string, result *HarnessResult) error {
	config, err := readHarnessJSON(harnessPath(root, "opencode.jsonc"))
	if err != nil {
		return err
	}
	if mcp, ok := config["mcp"].(map[string]any); ok {
		if servers, ok := mcp["servers"].(map[string]any); ok {
			var duplicates []string
			for key := range servers {
				if _, exists := mcp[key]; exists {
					duplicates = append(duplicates, key)
				}
			}
			slices.Sort(duplicates)
			overlap := strings.Join(duplicates, ", ")
			if overlap == "" {
				overlap = "none"
			}
			result.add("FAIL", "static", "nested-mcp-servers",
				fmt.Sprintf("opencode.jsonc has nested mcp.servers block (overlapping keys: %s). Verify whether OpenCode ignores or double-spawns it at runtime.", overlap))
		}
	}
	plugins, hasPlugins := config["plugins"]
	plugin, hasPlugin := config["plugin"]
	if hasPlugins && hasPlugin {
		result.add("FAIL", "static", "dual-plugin-keys", "opencode.jsonc defines both 'plugins' (plural) and 'plugin' (singular).")
	}
	if strings.Contains(fmt.Sprint(plugins), "opencode-dcp") || strings.Contains(fmt.Sprint(plugin), "opencode-dcp") {
		result.add("WARN", "runtime-unmeasured", "dynamic-context-pruning",
			"opencode-dcp plugin configured; measure runtime KV-cache hit rate impact before judging.")
	}
	return nil
}

func statHarnessPath(path string) (fs.FileInfo, error) {
	info, err := os.Stat(path)
	if errors.Is(err, fs.ErrNotExist) || errors.Is(err, syscall.ENOTDIR) || errors.Is(err, syscall.ELOOP) {
		return nil, nil
	}
	return info, err
}

func scanBrokenSymlinks(path string) ([]string, error) {
	info, err := statHarnessPath(path)
	if err != nil || info == nil || !info.IsDir() {
		return nil, err
	}
	entries, err := os.ReadDir(path)
	if err != nil {
		return nil, err
	}
	var broken []string
	for _, entry := range entries {
		if entry.Type()&fs.ModeSymlink == 0 {
			continue
		}
		target, err := statHarnessPath(harnessPath(path, entry.Name()))
		if err != nil {
			return nil, err
		}
		if target == nil {
			broken = append(broken, entry.Name())
		}
	}
	return broken, nil
}

func readHarnessConfig(path string) ([]byte, error) {
	info, err := statHarnessPath(path)
	if err != nil || info == nil || !info.Mode().IsRegular() {
		return nil, err
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if !utf8.Valid(raw) {
		return nil, fmt.Errorf("%s: configuration is not valid UTF-8", path)
	}
	return []byte(pycompat.NormalizeNewlines(string(raw))), nil
}

func readHarnessJSON(path string) (map[string]any, error) {
	raw, err := readHarnessConfig(path)
	if err != nil || raw == nil {
		return nil, err
	}
	clean, err := stripJSONC(raw)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	var object map[string]any
	if err := json.Unmarshal(clean, &object); err != nil || object == nil {
		return nil, fmt.Errorf("%s: invalid JSONC object", path)
	}
	return object, nil
}

func harnessObject(config map[string]any, key, path string) (map[string]any, error) {
	value, exists := config[key]
	if !exists {
		return nil, nil
	}
	object, ok := value.(map[string]any)
	if !ok {
		return nil, fmt.Errorf("%s: %s must be an object", path, key)
	}
	return object, nil
}

func jsonTruthy(value any) bool {
	switch value := value.(type) {
	case nil:
		return false
	case bool:
		return value
	case float64:
		return value != 0
	case string:
		return value != ""
	case []any:
		return len(value) != 0
	case map[string]any:
		return len(value) != 0
	}
	return false
}
