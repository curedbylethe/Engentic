package install

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

var toklessFlags = []string{"--add", "--no-project", "--no-self-update"}
var toklessTools = []string{"rtk", "projectmem", "context-mode", "codegraph"}

var toklessRedirects = []string{
	"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
	"CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2",
}

var toklessANSI = regexp.MustCompile("\x1b\\[[0-9;]*m")
var opencodeVersion = regexp.MustCompile(`\bv?([0-9]+)\.[0-9]+`)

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
	env       []string
}

// toklessEnv confines configuration redirects and captures the exact environment for apply.
func toklessEnv(home string, harnesses []string) ([]string, []string) {
	env := append(os.Environ(), "HOME="+home)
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
		}
	}
	return env, blockers
}

func toklessProbe(path, flag, dir string) string {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, path, flag)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "HOME="+dir, "TMPDIR="+dir)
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

func PrepareTokless(home string, harnesses []string) (*ToklessProvider, error) {
	selected, err := NormalizeHarnesses(harnesses)
	if err != nil {
		return nil, err
	}
	if home == "" {
		return nil, fmt.Errorf("--home is required for Tokless")
	}
	home = resolveNonStrict(home)
	p := &ToklessProvider{Provider: "tokless", CWD: home, Harnesses: map[string]string{}, Tools: slices.Clone(toklessTools)}
	p.env, p.Blockers = toklessEnv(home, selected)
	dir, err := os.MkdirTemp("", "agent-kit-probe-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(dir)
	path, err := exec.LookPath("tokless")
	if err != nil {
		p.Blockers = append(p.Blockers, "tokless not found on PATH; install it first: https://github.com/HoangP8/tokless")
	} else {
		p.Path, err = filepath.Abs(path)
		if err != nil {
			return nil, err
		}
		p.Version = toklessProbe(p.Path, "--version", dir)
		help := strings.Split(toklessProbe(p.Path, "--help", dir), "\n")
		var missing []string
		for _, flag := range toklessFlags {
			found := slices.ContainsFunc(help, func(line string) bool {
				fields := strings.Fields(line)
				return len(fields) > 0 && fields[0] == flag
			})
			if !found {
				missing = append(missing, flag)
			}
		}
		if len(missing) != 0 {
			p.Blockers = append(p.Blockers, "tokless lacks "+strings.Join(missing, ", ")+"; see docs/CLI.md")
		}
	}
	agents := make([]string, 0, len(selected))
	for _, harness := range selected {
		agent := harness
		switch harness {
		case "claude-code":
			agent = "claude"
		case "opencode":
			path, err := exec.LookPath("opencode")
			var version []string
			if err == nil {
				version = opencodeVersion.FindStringSubmatch(toklessProbe(path, "--version", dir))
			}
			if len(version) == 0 {
				p.Blockers = append(p.Blockers, "cannot read the OpenCode major version from opencode --version")
				continue
			}
			major, err := strconv.ParseUint(version[1], 10, 64)
			if err != nil {
				p.Blockers = append(p.Blockers, "invalid OpenCode major version")
				continue
			}
			if major != 2 {
				p.Blockers = append(p.Blockers, "Tokless integration requires OpenCode v2; use a core install or upgrade OpenCode")
				continue
			}
			agent = "opencode2"
		}
		p.Harnesses[harness] = agent
		agents = append(agents, agent)
	}
	bin := p.Path
	if bin == "" {
		bin = "tokless"
	}
	p.Command = append([]string{bin, "--tools", strings.Join(p.Tools, ","), "--agents", strings.Join(agents, ",")}, toklessFlags...)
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
