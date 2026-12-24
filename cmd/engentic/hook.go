package main

import (
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/curedbylethe/Engentic/internal/guard"
)

var stdin io.Reader = os.Stdin

func runHook(args []string, stdout, stderr io.Writer) int {
	const usage = "Usage: engentic hook one-way-door [--decision ask|deny]"
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Fprintln(stdout, usage)
		return 0
	}
	if len(args) == 0 || args[0] != "one-way-door" {
		fmt.Fprintln(stderr, usage)
		return 2
	}

	// Mirror hooks/one-way-door-guard.sh: any unknown argument selects deny, and
	// every argument path prints a decision and exits 0 so the hook fails safe.
	decision := "ask"
	for rest := args[1:]; len(rest) > 0; {
		switch arg := rest[0]; {
		case arg == "--decision":
			decision = ""
			if len(rest) > 1 {
				decision = rest[1]
				rest = rest[1:]
			}
		case strings.HasPrefix(arg, "--decision="):
			decision = strings.TrimPrefix(arg, "--decision=")
		default:
			decision = "deny"
		}
		rest = rest[1:]
	}
	if decision != "ask" && decision != "deny" {
		stdout.Write(guard.Output("deny", guard.WithDecision(guard.ReasonUnsupported, "deny")))
		return 0
	}

	payload, err := io.ReadAll(stdin)
	reason := guard.ReasonParse
	if err == nil {
		reason = guard.Check(payload)
	}
	if reason != "" {
		stdout.Write(guard.Output(decision, guard.WithDecision(reason, decision)))
	}
	return 0
}
