package install

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"unicode/utf8"

	"github.com/BurntSushi/toml"
)

type ToklessCheck struct {
	Harness  string `json:"harness"`
	Tool     string `json:"tool"`
	Evidence string `json:"evidence,omitempty"`
	Lane     string `json:"lane,omitempty"`
	DoctorCheck
}

type ToklessVerification struct {
	Expected        bool                     `json:"expected"`
	Provider        string                   `json:"provider"`
	ProviderVersion string                   `json:"provider_version"`
	HarnessPhases   map[string]ToklessPhases `json:"harness_phases"`
	RuntimeProbed   bool                     `json:"runtime_probed"`
	Checks          []ToklessCheck           `json:"checks"`
}

func (v *ToklessVerification) Status() string {
	status := "ok"
	if v != nil {
		for _, c := range v.Checks {
			switch c.Severity {
			case "FAIL":
				return "fail"
			case "UNVERIFIED":
				status = "incomplete"
			}
		}
	}
	return status
}

type toklessEvidence struct {
	path  string
	found bool
	err   error
}

type toklessConfig struct {
	path string
	data map[string]any
	err  error
}

func readToklessConfig(path string, jsonc bool) toklessConfig {
	cfg := toklessConfig{path: path}
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return cfg
	}
	if err != nil {
		cfg.err = err
		return cfg
	}
	if !info.Mode().IsRegular() {
		cfg.err = errors.New("expected a regular file")
		return cfg
	}
	b, err := os.ReadFile(path)
	switch {
	case err != nil:
		cfg.err = err
	case !utf8.Valid(b):
		cfg.err = errors.New("invalid UTF-8")
	case filepath.Ext(path) == ".toml":
		_, cfg.err = toml.Decode(string(b), &cfg.data)
	default:
		s := string(b)
		if jsonc {
			s, cfg.err = stripJSONC(s)
		}
		if cfg.err == nil {
			cfg.err = json.Unmarshal([]byte(s), &cfg.data)
			if cfg.err == nil && cfg.data == nil {
				cfg.err = errors.New("expected a configuration object")
			}
		}
	}
	return cfg
}

func (c toklessConfig) evidence(found bool) toklessEvidence {
	return toklessEvidence{c.path, found, c.err}
}

func (c toklessConfig) hasHook(event, hook, agent string) toklessEvidence {
	hooks, _ := c.data["hooks"].(map[string]any)
	groups, _ := hooks[event].([]any)
	for _, group := range groups {
		g, _ := group.(map[string]any)
		entries, _ := g["hooks"].([]any)
		for _, entry := range entries {
			h, _ := entry.(map[string]any)
			cmd, _ := h["command"].(string)
			words := splitShellWords(cmd)
			if len(words) == 3 && filepath.Base(words[0]) == "tokless" && words[1] == hook && words[2] == agent {
				return c.evidence(true)
			}
		}
	}
	return c.evidence(false)
}

func (c toklessConfig) hasServer(servers map[string]any, names ...string) toklessEvidence {
	for _, name := range names {
		if entry, ok := servers[name].(map[string]any); ok && entry["enabled"] != false && entry["disabled"] != true {
			return c.evidence(true)
		}
	}
	return c.evidence(false)
}

func openCodeSharedDir(home string) string {
	xdg := toklessConfigPath(home, "XDG_CONFIG_HOME", filepath.Join(home, ".config"))
	return toklessConfigPath(home, "OPENCODE_CONFIG_DIR", filepath.Join(xdg, "opencode"))
}

func openCodeConfigPaths(home string) (string, string) {
	xdg := toklessConfigPath(home, "XDG_CONFIG_HOME", filepath.Join(home, ".config"))
	dir := openCodeSharedDir(home)
	names := []string{"opencode2.jsonc", "opencode2.json", "opencode2.config.json", "opencode.jsonc", "opencode.json", "config.json"}
	configIn := func(dir string) string {
		for _, n := range names {
			p := filepath.Join(dir, n)
			if pathExistsNoFollow(p) {
				return p
			}
		}
		return ""
	}
	if override := toklessConfigPath(home, "OPENCODE_CONFIG_DIR_V2", ""); override != "" {
		dir = override
	} else {
		current := filepath.Join(xdg, "opencode2")
		legacy := filepath.Join(home, ".opencode2")
		if p := configIn(current); p != "" {
			return current, p
		}
		if p := configIn(legacy); p != "" {
			return legacy, p
		}
		if isDirFollow(current) {
			dir = current
		}
	}
	if p := configIn(dir); p != "" {
		return dir, p
	}
	return dir, filepath.Join(dir, "opencode.jsonc")
}

func toklessConfigPath(home, key, fallback string) string {
	val := os.Getenv(key)
	if val == "" {
		return fallback
	}
	if !filepath.IsAbs(val) {
		return filepath.Join(home, val)
	}
	return val
}

func toklessPlugin(path string) toklessEvidence {
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return toklessEvidence{path: path}
	}
	return toklessEvidence{path, err == nil && info.Mode().IsRegular(), err}
}

// instructionSectionEvidence reports whether path carries the canonical
// Tokless section heading for an instruction-only tool (caveman, ponytail).
// Tokless writes canonical headings and strips legacy variants, so only the
// canonical heading counts; a missing file is a plain FAIL, while an
// unreadable or non-UTF-8 file is UNVERIFIED, mirroring readToklessConfig.
func instructionSectionEvidence(path, heading string) toklessEvidence {
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return toklessEvidence{path: path}
	}
	if err != nil {
		return toklessEvidence{path: path, err: err}
	}
	if !info.Mode().IsRegular() {
		return toklessEvidence{path: path, err: errors.New("expected a regular file")}
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return toklessEvidence{path: path, err: err}
	}
	if !utf8.Valid(b) {
		return toklessEvidence{path: path, err: errors.New("invalid UTF-8")}
	}
	for line := range strings.SplitSeq(string(b), "\n") {
		if strings.TrimSuffix(line, "\r") == heading {
			return toklessEvidence{path: path, found: true}
		}
	}
	return toklessEvidence{path: path}
}

// Return the last explicit setting in load order once every file is readable.
func openCodeConfigEvidence(configs []toklessConfig, tool string) toklessEvidence {
	result := toklessEvidence{path: configs[len(configs)-1].path}
	for _, cfg := range configs {
		if cfg.err != nil {
			return cfg.evidence(false)
		}
		if tool == "context-mode" {
			if entries, present := cfg.data["plugins"].([]any); present {
				found := slices.ContainsFunc(entries, func(value any) bool {
					name, _ := value.(string)
					return name == "context-mode" || strings.HasPrefix(name, "context-mode@")
				})
				result = cfg.evidence(found)
			}
			continue
		}
		mcp, _ := cfg.data["mcp"].(map[string]any)
		servers, _ := mcp["servers"].(map[string]any)
		for _, entries := range []map[string]any{mcp, servers} {
			raw, exists := entries[tool]
			if !exists {
				continue
			}
			entry, ok := raw.(map[string]any)
			found := ok && entry["enabled"] != false && entry["disabled"] != true
			if found && tool == "projectmem" {
				argv, _ := entry["command"].([]any)
				found = len(argv) >= 5 && commandBase(argv[0]) == "tokless" && argv[1] == "run-mcp" && argv[2] == "--tool" && argv[3] == "projectmem" && commandBase(argv[4]) == "pjm-mcp"
			}
			result = cfg.evidence(found)
			if found {
				break
			}
		}
	}
	return result
}

func commandBase(word any) string {
	s, _ := word.(string)
	return filepath.Base(s)
}

func openCodeEvidence(home string) (map[string]toklessEvidence, string) {
	dir, selected := openCodeConfigPaths(home)
	paths := []string{filepath.Join(dir, "config.json"), filepath.Join(dir, "opencode.json"), filepath.Join(dir, "opencode.jsonc")}
	if !slices.Contains(paths, selected) {
		paths = append(paths, selected)
	}
	configs := make([]toklessConfig, 0, len(paths))
	for _, path := range paths {
		configs = append(configs, readToklessConfig(path, true))
	}
	plugins := filepath.Join(dir, "plugins")
	shared := resolveNonStrict(openCodeSharedDir(home)) == resolveNonStrict(dir)
	label := "opencode2"
	if shared {
		label += " (shared directory)"
	}
	projectmem := openCodeConfigEvidence(configs, "projectmem")
	if projectmem.found {
		plugin := toklessPlugin(filepath.Join(plugins, "projectmem-context-v2.ts"))
		if !plugin.found && shared {
			if alternate := toklessPlugin(filepath.Join(plugins, "projectmem-context.ts")); alternate.found {
				plugin = alternate
			}
		}
		if !plugin.found {
			projectmem = plugin
		}
	}
	return map[string]toklessEvidence{
		"rtk":          toklessPlugin(filepath.Join(plugins, "tokless-rtk-v2.ts")),
		"codegraph":    openCodeConfigEvidence(configs, "codegraph"),
		"context-mode": openCodeConfigEvidence(configs, "context-mode"),
		"projectmem":   projectmem,
		"caveman":      instructionSectionEvidence(filepath.Join(dir, "AGENTS.md"), "## Response Style (caveman)"),
		"ponytail":     instructionSectionEvidence(filepath.Join(dir, "AGENTS.md"), "## Build Discipline (ponytail)"),
	}, label
}

func toklessHarnessEvidence(home, harness, agent string) map[string]toklessEvidence {
	var cfg, hooks toklessConfig
	var servers map[string]any
	var instructions string
	contextNames := []string{"context-mode"}
	if harness == "claude-code" {
		dir := toklessConfigPath(home, "CLAUDE_CONFIG_DIR", filepath.Join(home, ".claude"))
		global := filepath.Join(home, ".claude.json")
		if os.Getenv("CLAUDE_CONFIG_DIR") != "" {
			global = filepath.Join(dir, ".claude.json")
		}
		cfg = readToklessConfig(global, false)
		hooks = readToklessConfig(filepath.Join(dir, "settings.json"), false)
		servers, _ = cfg.data["mcpServers"].(map[string]any)
		instructions = filepath.Join(dir, "CLAUDE.md")
	} else {
		dir := toklessConfigPath(home, "CODEX_HOME", filepath.Join(home, ".codex"))
		cfg = readToklessConfig(filepath.Join(dir, "config.toml"), false)
		hooks = readToklessConfig(filepath.Join(dir, "hooks.json"), false)
		servers, _ = cfg.data["mcp_servers"].(map[string]any)
		contextNames = append(contextNames, "context_mode")
		instructions = filepath.Join(dir, "AGENTS.md")
	}
	pm := cfg.hasServer(servers, "projectmem")
	if pm.found {
		pm = hooks.hasHook("SessionStart", "projectmem-hook", "claude")
	}
	return map[string]toklessEvidence{"rtk": hooks.hasHook("PreToolUse", "rtk-hook", agent), "codegraph": cfg.hasServer(servers, "codegraph"), "projectmem": pm, "context-mode": cfg.hasServer(servers, contextNames...), "caveman": instructionSectionEvidence(instructions, "## Response Style (caveman)"), "ponytail": instructionSectionEvidence(instructions, "## Build Discipline (ponytail)")}
}

func inspectTokless(home string, rec *ToklessExpectation, harnesses []string) *ToklessVerification {
	if rec == nil {
		return nil
	}
	v := &ToklessVerification{Expected: true, Provider: "tokless", ProviderVersion: rec.ProviderVersionEffective, HarnessPhases: map[string]ToklessPhases{}, Checks: []ToklessCheck{}}
	for _, h := range harnesses {
		agent, ok := rec.Harnesses[h]
		if !ok {
			continue
		}
		provider, core := rec.Phases(h)
		v.HarnessPhases[h] = ToklessPhases{provider, core}
		if provider != "applied" || core != "applied" {
			v.Checks = append(v.Checks, ToklessCheck{Harness: h, DoctorCheck: DoctorCheck{
				Severity: "FAIL", Check: "toolchain-phase",
				Detail: fmt.Sprintf("Last tool setup for %s: provider %s, engentic %s. Resolve the failure, then run Engentic setup and repeat the selection.", h, provider, core),
				text: doctorPresentation{title: "Toolchain setup is incomplete", fields: []doctorField{
					{"Provider", provider}, {"Engentic", core},
				}, action: "Resolve the failure, then run Engentic setup and repeat the selection."},
			}})
		}
		var evidence map[string]toklessEvidence
		var lane string
		if h == "opencode" {
			if agent != "opencode2" {
				v.Checks = append(v.Checks, ToklessCheck{Harness: h, DoctorCheck: DoctorCheck{
					Severity: "UNVERIFIED", Check: "toolchain",
					Detail: "Tokless integration requires OpenCode v2. Upgrade OpenCode and re-run 'engentic install --with-tools --apply --only opencode'.",
					text:   doctorPresentation{title: "Tokless integration requires OpenCode v2", action: "Upgrade OpenCode.", command: "engentic install --with-tools --apply --only opencode"},
				}})
				continue
			}
			evidence, lane = openCodeEvidence(home)
		} else {
			evidence = toklessHarnessEvidence(home, h, agent)
		}
		tools := rec.toolsForHarness(h)
		for _, tool := range toklessTools {
			if !slices.Contains(tools, tool) {
				continue
			}
			e := evidence[tool]
			c := ToklessCheck{Harness: h, Tool: tool, Evidence: e.path, Lane: lane, DoctorCheck: DoctorCheck{Severity: "PASS", Check: "toolchain", Detail: "Configured (static check)."}}
			switch {
			case e.err != nil:
				c.Severity, c.Detail = "UNVERIFIED", "Cannot read or parse configuration."
				c.text = doctorPresentation{title: "Cannot read or parse configuration"}
			case !e.found:
				c.Severity, c.Detail = "FAIL", "Expected wiring missing. Run Engentic setup and select this harness and tool."
				c.text = doctorPresentation{title: "Expected tool wiring is missing", action: "Run Engentic setup and select this harness and tool."}
			}
			v.Checks = append(v.Checks, c)
		}
	}
	return v
}
