package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"github.com/curedbylethe/agent-kit/internal/initproj"
)

func runInit(args []string, stdout, stderr io.Writer) int {
	flags := flag.NewFlagSet("init", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	root := flags.String("root", ".", "target repository directory")
	apply := flags.String("apply", "", "apply a reviewed proposal JSON file")
	prepare := flags.String("prepare", "", "prepare an existing proposal JSON file")
	overlay := flags.String("overlay-file", "", "reviewed UTF-8 overlay text for --prepare")
	verbose := flags.Bool("verbose", false, "emit diagnostics to stderr")
	const usage = "Usage: agent-kit init [--root PATH] [--apply FILE | --prepare FILE --overlay-file FILE] [--verbose]"
	positionals, err := parseCommandFlags(flags, args, 0, false)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(stdout, usage)
		flags.SetOutput(stdout)
		flags.PrintDefaults()
		return 0
	}
	present := make(map[string]bool)
	flags.Visit(func(f *flag.Flag) { present[f.Name] = true })
	switch {
	case err != nil:
	case len(positionals) != 0:
		err = fmt.Errorf("unexpected argument %q", positionals[0])
	case present["prepare"] && present["apply"]:
		err = errors.New("--apply and --prepare are mutually exclusive")
	case present["prepare"] != present["overlay-file"]:
		err = errors.New("--prepare and --overlay-file must be used together")
	}
	if err != nil {
		fmt.Fprintln(stderr, usage)
		fmt.Fprintln(stderr, "agent-kit init:", err)
		return 2
	}
	// pathlib.Path("") represents the current directory.
	rootArgument := *root
	if *root == "" {
		*root = "."
	}
	info, err := os.Stat(*root)
	if err != nil {
		fmt.Fprintln(stderr, "ERROR: Root path does not exist:", rootArgument)
		return 1
	}
	if !info.IsDir() {
		fmt.Fprintln(stderr, "ERROR: Root path is not a directory:", rootArgument)
		return 1
	}

	var proposal map[string]any
	var problems []string
	exit := 0
	switch {
	case present["apply"]:
		var created bool
		proposal, created = initproj.ApplyProposal(*apply, *root)
		if !created {
			exit = 1
		}
	case present["prepare"]:
		proposal, problems = initproj.PrepareProposal(*prepare, *overlay)
	default:
		var diagnostics io.Writer
		if *verbose {
			diagnostics = stderr
		}
		proposal, err = initproj.BuildProposal(*root, diagnostics)
		if err == nil {
			problems = initproj.ValidateGeneratedProposal(proposal)
		} else {
			problems = []string{err.Error()}
		}
	}
	if len(problems) != 0 {
		for _, problem := range problems {
			fmt.Fprintln(stderr, "ERROR:", problem)
		}
		return 1
	}
	encoder := json.NewEncoder(stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(proposal); err != nil {
		fmt.Fprintln(stderr, "ERROR:", err)
		return 1
	}
	return exit
}
