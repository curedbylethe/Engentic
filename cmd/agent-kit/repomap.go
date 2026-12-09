package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"github.com/curedbylethe/agent-kit/internal/repomap"
)

const repoMapUsage = "Usage: agent-kit repo-map [repo] [-o PATH | --output PATH] [--force] [--theme auto|aporia|neutral]"

func runRepoMap(args []string, stdout, stderr io.Writer) int {
	flags := flag.NewFlagSet("repo-map", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	output := flags.String("output", "", "")
	force := flags.Bool("force", false, "")
	theme := flags.String("theme", "auto", "")

	// Accept argparse's short output flag, including its attached-value form.
	normalized := append([]string(nil), args...)
	for i, arg := range normalized {
		if arg == "--" {
			break
		}
		if value, ok := strings.CutPrefix(arg, "-o"); ok {
			normalized[i] = "--output"
			if value != "" {
				normalized[i] += "=" + strings.TrimPrefix(value, "=")
			}
		}
	}
	positionals, err := parseCommandFlags(flags, normalized, 1, false)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(stdout, repoMapUsage)
		return 0
	}
	if err == nil && len(positionals) > 1 {
		err = fmt.Errorf("unexpected argument %q", positionals[1])
	}
	if err == nil && *theme != "auto" && *theme != "aporia" && *theme != "neutral" {
		err = fmt.Errorf("invalid theme %q", *theme)
	}
	if err != nil {
		fmt.Fprintln(stderr, repoMapUsage)
		fmt.Fprintln(stderr, "agent-kit repo-map:", err)
		return 2
	}
	flags.Visit(func(f *flag.Flag) {
		if f.Name == "output" {
			*output = normalizePathOperand(*output)
		}
	})

	repo := "."
	if len(positionals) == 1 {
		repo = positionals[0]
	}
	message, err := exportRepoMap(repo, *output, *theme, *force)
	if err != nil {
		fmt.Fprintln(stderr, "ERROR:", err)
		return 1
	}
	fmt.Fprintln(stdout, message)
	return 0
}

func exportRepoMap(repo, output, theme string, force bool) (string, error) {
	// Keep dot-dot components until symlinks have been resolved.
	if !filepath.IsAbs(repo) {
		cwd, err := os.Getwd()
		if err != nil {
			return "", err
		}
		repo = cwd + string(filepath.Separator) + repo
	}
	absolute, err := filepath.EvalSymlinks(repo)
	if errors.Is(err, os.ErrNotExist) {
		return "", fmt.Errorf("repository path does not exist: %s. Pass an existing checkout and run `codegraph init` there", repo)
	}
	if err != nil {
		return "", err
	}
	graph, err := repomap.Load(absolute)
	if err != nil {
		return "", err
	}
	report, selectedTheme, err := repomap.Render(graph, absolute, theme)
	if err != nil {
		return "", err
	}
	path, err := repomap.Write(report, graph.Repo, output, force)
	if err != nil {
		return "", err
	}
	return fmt.Sprintf("Exported on-demand map -> %s (%d modules, %d edges, theme=%s)",
		path, len(graph.Nodes), len(graph.Edges), selectedTheme), nil
}
