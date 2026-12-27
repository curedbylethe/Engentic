package main

import (
	"bufio"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"

	engentic "github.com/curedbylethe/Engentic"
)

var commands = []string{"install", "uninstall", "rollback", "doctor", "audit", "validate", "init", "hook", "session", "review", "repo-map", "decide", "status", "record"}

func main() {
	if len(os.Args) == 1 && setupTerminal(os.Stdin) && setupTerminal(os.Stdout) {
		pause := setupStandaloneConsole()
		input := bufio.NewReader(os.Stdin)
		home, err := os.UserHomeDir()
		code := 1
		if err != nil {
			fmt.Fprintln(os.Stderr, "ERROR:", err)
		} else {
			code = runSetup(home, input, os.Stdout, os.Stderr, terminalSetupChoices, setupCLIForHome(home))
		}
		if pause {
			fmt.Fprint(os.Stdout, "Press Enter to close. ")
			input.ReadString('\n')
		}
		os.Exit(code)
	}
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}

func run(args []string, stdout, stderr io.Writer) int {
	flags := flag.NewFlagSet("engentic", flag.ContinueOnError)
	flags.SetOutput(stderr)
	showVersion := flags.Bool("version", false, "print the embedded version")
	flags.Usage = func() {
		fmt.Fprintln(stdout, "Usage: engentic [--help | --version] <command> [arguments]")
		fmt.Fprintln(stdout, "Commands:", strings.Join(commands, ", "))
	}
	if err := flags.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		return 2
	}
	if *showVersion {
		fmt.Fprint(stdout, engentic.Version)
		return 0
	}
	if flags.NArg() == 0 {
		flags.Usage()
		return 2
	}

	command := flags.Arg(0)
	if !slices.Contains(commands, command) {
		fmt.Fprintf(stderr, "engentic: unknown command %q\n", command)
		return 2
	}
	switch command {
	case "install", "uninstall", "rollback", "doctor":
		return runInstallerCommand(command, flags.Args()[1:], stdout, stderr)
	case "init":
		return runInit(flags.Args()[1:], stdout, stderr)
	case "validate":
		return runValidate(flags.Args()[1:], stdout, stderr)
	case "hook":
		return runHook(flags.Args()[1:], stdout, stderr)
	case "session":
		return runSession(flags.Args()[1:], stdout, stderr)
	case "audit":
		return runAudit(flags.Args()[1:], stdout, stderr)
	case "review":
		return runReview(flags.Args()[1:], stdout, stderr)
	case "repo-map":
		return runRepoMap(flags.Args()[1:], stdout, stderr)
	case "status":
		return runStatus(flags.Args()[1:], stdout, stderr)
	case "record":
		return runRecord(flags.Args()[1:], stdout, stderr)
	case "decide":
		return runDecide(flags.Args()[1:], stdout, stderr)
	}
	return 1
}
