package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"github.com/curedbylethe/agent-kit/internal/audit"
)

func runAudit(args []string, stdout, stderr io.Writer) int {
	envAudit := len(args) > 0 && args[0] == "env"
	usage := "Usage: agent-kit audit [--home PATH] [--json]\n       agent-kit audit env [repos...] [--json]"
	if envAudit {
		args = args[1:]
		usage = "Usage: agent-kit audit env [repos...] [--json]"
	}

	flags := flag.NewFlagSet("audit", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	jsonOutput := flags.Bool("json", false, "")
	var home *string
	allowedPositionals := -1
	if !envAudit {
		defaultHome, _ := os.UserHomeDir()
		home = flags.String("home", defaultHome, "")
		allowedPositionals = 0
	}
	repos, err := parseCommandFlags(flags, args, allowedPositionals, envAudit)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(stdout, usage)
		return 0
	}
	if err == nil && !envAudit && len(repos) > 0 {
		err = fmt.Errorf("unexpected argument %q", repos[0])
	}
	if err != nil {
		fmt.Fprintln(stderr, usage)
		fmt.Fprintln(stderr, "agent-kit audit:", err)
		return 2
	}

	var report interface{ WriteText(io.Writer) error }
	status := 0
	if envAudit {
		report, err = audit.Environment(repos)
	} else {
		if *home == "" {
			fmt.Fprintln(stderr, "agent-kit audit: set HOME or pass --home PATH")
			return 1
		}
		var harnesses audit.HarnessReport
		harnesses, err = audit.Harness(*home)
		report = harnesses
		if harnesses.Failed() {
			status = 1
		}
	}
	if err == nil {
		if *jsonOutput {
			encoder := json.NewEncoder(stdout)
			encoder.SetIndent("", "  ")
			err = encoder.Encode(report)
		} else {
			err = report.WriteText(stdout)
		}
	}
	if err != nil {
		fmt.Fprintln(stderr, "agent-kit audit:", err)
		return 1
	}
	return status
}
