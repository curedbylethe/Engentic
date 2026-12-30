package install

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"
)

var toklessFlags = []string{"--add", "--no-project", "--no-self-update"}
var toklessTools = []string{"rtk", "projectmem", "context-mode", "codegraph", "caveman", "ponytail"}

func ToklessTools() []string { return slices.Clone(toklessTools) }

func toklessAgent(harness string) string {
	switch harness {
	case "claude-code":
		return "claude"
	case "codex":
		return "codex"
	case "opencode":
		// The generic OpenCode target prefers v1.
		return "opencode2"
	default:
		return ""
	}
}

// ToklessSupportedHarnesses filters canonical harness names to those with a Tokless mapping.
func ToklessSupportedHarnesses(harnesses []string) []string {
	var supported []string
	for _, harness := range harnesses {
		if toklessAgent(harness) != "" {
			supported = append(supported, harness)
		}
	}
	return supported
}

// toklessMinVersion is the first release providing every flag in toklessFlags.
const toklessMinVersion = "1.0.19"

var toklessVersionParts = regexp.MustCompile(`v?([0-9]+)\.([0-9]+)(?:\.([0-9]+))?`)

func parseToklessVersion(version string) ([]int, bool) {
	m := toklessVersionParts.FindStringSubmatch(version)
	if m == nil {
		return nil, false
	}
	parts := make([]int, 3)
	for i := 1; i <= 3; i++ {
		if m[i] == "" {
			continue
		}
		n, err := strconv.Atoi(m[i])
		if err != nil {
			return nil, false
		}
		parts[i-1] = n
	}
	return parts, true
}

func toklessVersionSatisfies(version string) bool {
	got, ok := parseToklessVersion(version)
	if !ok {
		return false
	}
	want, _ := parseToklessVersion(toklessMinVersion)
	for i := range want {
		if got[i] != want[i] {
			return got[i] > want[i]
		}
	}
	return true
}

var toklessRedirects = []string{
	"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
	"CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2",
}

var toklessANSI = regexp.MustCompile("\x1b\\[[0-9;]*m")

type ToklessProvider struct {
	Provider  string            `json:"provider"`
	Path      string            `json:"provider_path"`
	Version   string            `json:"provider_version"`
	Harnesses map[string]string `json:"harnesses"`
	Tools     []string          `json:"tools"`
	Command   []string          `json:"command"`
	CWD       string            `json:"cwd"`
	Ready     bool              `json:"ready"`
	Blockers  []string          `json:"blockers"`
	// NeedsTokless explains why no compatible Tokless is installed, or is
	// empty when the installed Tokless satisfies the version and flag probes.
	NeedsTokless       string `json:"-"`
	ToklessBootstrapOK bool   `json:"-"`
	env                []string
}

func toklessHomeEnv(home string) []string {
	env := append(os.Environ(), "HOME="+home)
	if runtime.GOOS == "windows" {
		roaming, local := toklessWindowsAppData(home)
		env = append(env, "USERPROFILE="+home, "APPDATA="+roaming, "LOCALAPPDATA="+local)
	}
	return env
}

func toklessWindowsAppData(home string) (roaming, local string) {
	roaming = filepath.Join(home, "AppData", "Roaming")
	local = filepath.Join(home, "AppData", "Local")
	// Honor the current profile's redirects only when using that profile.
	if nativeHome, err := os.UserHomeDir(); err == nil && samePath(home, resolveNonStrict(nativeHome)) {
		if value := os.Getenv("APPDATA"); value != "" {
			roaming = value
		}
		if value := os.Getenv("LOCALAPPDATA"); value != "" {
			local = value
		}
	}
	return roaming, local
}

// toklessEnv confines configuration redirects and captures the exact environment for apply.
func toklessEnv(home string, harnesses []string) ([]string, []string) {
	env := toklessHomeEnv(home)
	blockers := []string{}
	checkPath := func(label, path string) string {
		path = resolveNonStrict(path)
		rel, err := filepath.Rel(home, path)
		if err != nil || !filepath.IsLocal(rel) {
			blockers = append(blockers, fmt.Sprintf("%s is outside --home %s", label, home))
			return ""
		}
		return path
	}
	for _, key := range toklessRedirects {
		value := os.Getenv(key)
		if value == "" {
			continue
		}
		// Reject ambiguous paths before cleaning. A symlink before ".." can change its destination.
		if slices.Contains(strings.Split(value, string(filepath.Separator)), "..") {
			blockers = append(blockers, fmt.Sprintf("%s must name a path inside --home %s", key, home))
			continue
		}
		if !filepath.IsAbs(value) {
			value = filepath.Join(home, value)
		}
		if path := checkPath(key, value); path != "" {
			env = append(env, key+"="+path)
		}
	}
	if len(blockers) != 0 {
		return env, blockers
	}

	for _, path := range []string{".config", ".local/share", ".local/state", ".cache", ".local/bin", ".local/lib"} {
		checkPath(path, filepath.Join(home, path))
	}
	if runtime.GOOS == "windows" {
		roaming, local := toklessWindowsAppData(home)
		checkPath("APPDATA", roaming)
		checkPath("LOCALAPPDATA", local)
		checkPath("Tokless install record", filepath.Join(local, "tokless", "install.json"))
	}
	for _, harness := range harnesses {
		switch harness {
		case "claude-code":
			dir := toklessConfigPath(home, "CLAUDE_CONFIG_DIR", filepath.Join(home, ".claude"))
			checkPath("Claude config directory", dir)
			checkPath(".claude.json", filepath.Join(home, ".claude.json"))
			checkPath("Claude config", filepath.Join(dir, ".claude.json"))
			checkPath("Claude settings", filepath.Join(dir, "settings.json"))
		case "codex":
			dir := toklessConfigPath(home, "CODEX_HOME", filepath.Join(home, ".codex"))
			checkPath("Codex config directory", dir)
			checkPath("Codex config", filepath.Join(dir, "config.toml"))
			checkPath("Codex hooks", filepath.Join(dir, "hooks.json"))
		case "opencode":
			dir, config := openCodeConfigPaths(home)
			checkPath("OpenCode config directory", dir)
			checkPath("OpenCode config", config)
			for _, path := range []string{"plugins", "plugins/tokless-rtk-v2.ts", "plugins/projectmem-context-v2.ts", "plugins/projectmem-context.ts"} {
				checkPath("OpenCode "+path, filepath.Join(dir, path))
			}
		default:
			blockers = append(blockers, fmt.Sprintf("Tokless does not support harness %q (core-only harness with no Tokless agent mapping)", harness))
		}
	}
	return env, blockers
}

func toklessProbe(path, flag, dir string) string {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, path, flag)
	cmd.Dir = dir
	cmd.Env = append(toklessHomeEnv(dir), "TMPDIR="+dir)
	if runtime.GOOS == "windows" {
		cmd.Env = append(cmd.Env, "TMP="+dir, "TEMP="+dir)
	}
	// Some providers initialize configuration even for --help or --version.
	for _, key := range toklessRedirects {
		cmd.Env = append(cmd.Env, key+"=")
	}
	cmd.WaitDelay = time.Second
	out, err := cmd.Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(toklessANSI.ReplaceAllString(string(out), ""))
}

func PrepareTokless(home string, harnesses []string, tools ...string) (*ToklessProvider, error) {
	selected, err := NormalizeHarnesses(harnesses)
	if err != nil {
		return nil, err
	}
	// Tokless maps only claude-code/codex/opencode agents (GAP-5). An explicit
	// core-only selection fails clearly; the default set (no explicit
	// selection) narrows to the Tokless-supported harnesses so
	// --with-tools without --only keeps its previous meaning.
	supported := ToklessSupportedHarnesses(selected)
	if len(harnesses) > 0 && len(supported) != len(selected) {
		var unsupported []string
		for _, h := range selected {
			if !slices.Contains(supported, h) {
				unsupported = append(unsupported, fmt.Sprintf("%q", h))
			}
		}
		return nil, fmt.Errorf("Tokless does not support harness(es) %s: core-only harness with no Tokless agent mapping; install it without --with-tools or select claude-code, codex, or opencode for Tokless", strings.Join(unsupported, ", "))
	}
	selected = supported
	if home == "" {
		return nil, fmt.Errorf("--home is required for Tokless")
	}
	home = resolveNonStrict(home)
	if len(tools) == 0 {
		tools = toklessTools
	}
	for _, tool := range tools {
		if !slices.Contains(toklessTools, tool) {
			return nil, fmt.Errorf("unsupported Tokless tool %q", tool)
		}
	}
	p := &ToklessProvider{Provider: "tokless", CWD: home, Harnesses: map[string]string{}, Tools: slices.Clone(tools)}
	p.env, p.Blockers = toklessEnv(home, selected)
	dir, err := os.MkdirTemp("", "engentic-probe-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(dir)
	probeStart := len(p.Blockers)
	// Probe both the PATH binary and any bootstrapped binary in the target
	// home; prefer one that satisfies the version floor and required flags,
	// so an approved bootstrap wins over an outdated PATH installation.
	var candidates []string
	if pathBinary, lookErr := exec.LookPath("tokless"); lookErr == nil {
		candidates = append(candidates, pathBinary)
	}
	homeBinary := filepath.Join(home, ".local", "bin", toklessBinaryName())
	if info, statErr := os.Stat(homeBinary); statErr == nil && !info.IsDir() {
		if !slices.Contains(candidates, homeBinary) {
			candidates = append(candidates, homeBinary)
		}
	}
	type probeResult struct {
		path    string
		version string
		missing []string
	}
	probe := func(path string) probeResult {
		abs, err := filepath.Abs(path)
		if err != nil {
			abs = path
		}
		result := probeResult{path: abs, version: toklessProbe(abs, "--version", dir)}
		help := strings.Split(toklessProbe(abs, "--help", dir), "\n")
		for _, flag := range toklessFlags {
			found := slices.ContainsFunc(help, func(line string) bool {
				fields := strings.Fields(line)
				return len(fields) > 0 && fields[0] == flag
			})
			if !found {
				result.missing = append(result.missing, flag)
			}
		}
		return result
	}
	if len(candidates) == 0 {
		p.NeedsTokless = "tokless not found on PATH"
		p.Blockers = append(p.Blockers, "tokless not found on PATH; approved bootstrap installs the latest Tokless from https://github.com/HoangP8/tokless/releases")
	} else {
		probes := make([]probeResult, 0, len(candidates))
		for _, candidate := range candidates {
			probes = append(probes, probe(candidate))
		}
		chosen := probes[0]
		for _, result := range probes {
			if _, parsed := parseToklessVersion(result.version); parsed && toklessVersionSatisfies(result.version) && len(result.missing) == 0 {
				chosen = result
				break
			}
		}
		p.Path = chosen.path
		p.Version = chosen.version
		if _, parsed := parseToklessVersion(p.Version); !parsed {
			p.NeedsTokless = fmt.Sprintf("cannot read the tokless version from %q", p.Version)
			p.Blockers = append(p.Blockers, "cannot read the tokless version; approved bootstrap installs the latest Tokless")
		} else if !toklessVersionSatisfies(p.Version) {
			p.NeedsTokless = fmt.Sprintf("tokless %s is below the required version %s", p.Version, toklessMinVersion)
			p.Blockers = append(p.Blockers, fmt.Sprintf("tokless %s is below the required version %s; approved bootstrap installs the latest Tokless", p.Version, toklessMinVersion))
		}
		if len(chosen.missing) != 0 {
			if p.NeedsTokless == "" {
				p.NeedsTokless = fmt.Sprintf("tokless %s lacks %s", p.Version, strings.Join(chosen.missing, ", "))
			}
			p.Blockers = append(p.Blockers, "tokless lacks "+strings.Join(chosen.missing, ", ")+"; approved bootstrap installs the latest Tokless (see docs/CLI.md)")
		}
	}
	agents := make([]string, 0, len(selected))
	for _, harness := range selected {
		agent := toklessAgent(harness)
		p.Harnesses[harness] = agent
		agents = append(agents, agent)
	}
	bin := p.Path
	if bin == "" {
		bin = "tokless"
	}
	p.Command = append([]string{bin, "--tools", strings.Join(p.Tools, ","), "--agents", strings.Join(agents, ",")}, toklessFlags...)
	// Bootstrap is only offered when probe blockers are the only blockers:
	// any other preflight failure would abort the apply anyway.
	p.ToklessBootstrapOK = p.NeedsTokless != "" && probeStart == 0 && len(p.Blockers) > 0
	p.Ready = len(p.Blockers) == 0
	if !p.Ready {
		return p, fmt.Errorf("%s", strings.Join(p.Blockers, "; "))
	}
	return p, nil
}

func (p *ToklessProvider) Apply() error {
	if !p.Ready || len(p.Command) == 0 {
		return fmt.Errorf("Tokless preflight did not pass")
	}
	cmd := exec.Command(p.Command[0], p.Command[1:]...)
	cmd.Dir, cmd.Env = p.CWD, p.env
	cmd.Stdout, cmd.Stderr = os.Stderr, os.Stderr
	return cmd.Run()
}
