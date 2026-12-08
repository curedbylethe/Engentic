package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"

	agentkit "github.com/curedbylethe/agent-kit"
)

var commands = []string{"install", "uninstall", "rollback", "doctor", "audit", "validate", "init"}

func main() {
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}

func run(args []string, stdout, stderr io.Writer) int {
	flags := flag.NewFlagSet("agent-kit", flag.ContinueOnError)
	flags.SetOutput(stderr)
	showVersion := flags.Bool("version", false, "print the embedded version")
	flags.Usage = func() {
		fmt.Fprintln(stdout, "Usage: agent-kit [--help | --version] <command> [arguments]")
		fmt.Fprintln(stdout, "Commands:", strings.Join(commands, ", "))
	}
	if err := flags.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		return 2
	}
	if *showVersion {
		fmt.Fprint(stdout, agentkit.Version)
		return 0
	}
	if flags.NArg() == 0 {
		flags.Usage()
		return 2
	}

	command := flags.Arg(0)
	if !slices.Contains(commands, command) {
		fmt.Fprintf(stderr, "agent-kit: unknown command %q\n", command)
		return 2
	}
	if command == "validate" && flags.Arg(1) == "check-plan" {
		_, _, err := checkPlanFlags(flags.Args()[2:], stdout)
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		if err != nil {
			fmt.Fprintf(stderr, "agent-kit validate check-plan: %v\n", err)
			return 2
		}
		command = "validate check-plan"
	}
	fmt.Fprintf(stderr, "agent-kit: %s is not implemented in the Go scaffold\n", command)
	return 1
}

func checkPlanFlags(args []string, help io.Writer) (planDir, repoRoot string, err error) {
	flags := flag.NewFlagSet("validate check-plan", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	flags.Usage = func() {}
	flags.StringVar(&repoRoot, "repo-root", "", "checkout directory used to resolve plan paths")

	// flag stops at the first positional argument. Keep option values attached
	// while separating the plan directory from flags on either side of it.
	var options, positionals []string
	for len(args) > 0 {
		arg := args[0]
		args = args[1:]
		if arg == "--" {
			positionals = append(positionals, args...)
			break
		}
		switch {
		case arg == "-":
			positionals = append(positionals, arg)
		case strings.HasPrefix(arg, "-"):
			options = append(options, arg)
			if (arg == "--repo-root" || arg == "-repo-root") && len(args) > 0 {
				options = append(options, args[0])
				args = args[1:]
			}
		default:
			positionals = append(positionals, arg)
		}
	}
	if err := flags.Parse(options); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			fmt.Fprintln(help, "Usage: agent-kit validate check-plan <dir> [--repo-root <checkout>]")
			flags.SetOutput(help)
			flags.PrintDefaults()
		}
		return "", "", err
	}
	if len(positionals) != 1 {
		return "", "", errors.New("expected exactly one plan directory")
	}
	return positionals[0], repoRoot, nil
}
