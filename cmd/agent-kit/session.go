package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"unicode"

	"github.com/curedbylethe/agent-kit/internal/session"
)

var sessionCountPattern = regexp.MustCompile(`^[+-]?[0-9](?:_?[0-9])*$`)

func parseSessionCount(value string) (int, error) {
	decimal := strings.Map(func(r rune) rune {
		if r < unicode.MaxASCII || !unicode.IsDigit(r) {
			return r
		}
		// Unicode decimal digits occur in consecutive sets of ten.
		first := r
		for unicode.IsDigit(first - 1) {
			first--
		}
		return '0' + (r-first)%10
	}, strings.TrimSpace(value))
	if !sessionCountPattern.MatchString(decimal) {
		return 0, errors.New("expected a decimal integer")
	}
	decimal = strings.ReplaceAll(decimal, "_", "")
	// Python 3.11 and later cap decimal conversions at 4300 digits by default.
	if len(strings.TrimLeft(decimal, "+-")) > 4300 {
		return 0, errors.New("decimal integer exceeds 4300 digits")
	}
	count, err := strconv.ParseInt(decimal, 10, strconv.IntSize)
	// Larger magnitudes cannot change which excerpts fit in memory.
	if errors.Is(err, strconv.ErrRange) {
		err = nil
	}
	return int(count), err
}

func runSession(args []string, stdout, stderr io.Writer) int {
	subcommands := []string{"extract", "approve", "revoke", "check-approval"}
	usage := "Usage: agent-kit session {" + strings.Join(subcommands, ",") + "} [arguments]"
	if len(args) == 0 {
		fmt.Fprintln(stderr, usage)
		return 2
	}
	if strings.HasPrefix(args[0], "-h") || args[0] == "--help" {
		if strings.HasPrefix(args[0], "-h=") {
			fmt.Fprintln(stderr, "agent-kit session: option -h does not take a value")
			return 2
		}
		fmt.Fprintln(stdout, usage)
		return 0
	}
	command := "extract"
	if slices.Contains(subcommands, args[0]) {
		command, args = args[0], args[1:]
	}

	flags := flag.NewFlagSet(command, flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	flags.Usage = func() {}
	var output string
	var excerpts, outside bool
	maxSnippets := 40
	outputSet := false
	positionalUsage := "<digest>"
	if command == "extract" {
		positionalUsage = "<input> [<input> ...]"
		flags.Func("output", "digest output path (short form -o)", func(path string) error {
			output, outputSet = path, true
			return nil
		})
		flags.BoolVar(&excerpts, "include-excerpts", false, "include redacted excerpts")
		flags.BoolVar(&outside, "allow-outside-staging", false, "permit output outside evals/staging")
		flags.Func("max-snippets", "maximum excerpts of each kind (default 40)", func(value string) error {
			limit, err := parseSessionCount(value)
			if err == nil {
				maxSnippets = limit
			}
			return err
		})

		args = slices.Clone(args)
		for index, arg := range args {
			if arg == "--" {
				break
			}
			if suffix, short := strings.CutPrefix(arg, "-o"); short {
				args[index] = "--output"
				if suffix != "" {
					args[index] += "=" + strings.TrimPrefix(suffix, "=")
				}
			}
		}
	}

	positionals, err := parseCommandFlags(flags, args, 1, true)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintf(stdout, "Usage: agent-kit session %s [options] %s\n", command, positionalUsage)
		flags.SetOutput(stdout)
		flags.PrintDefaults()
		return 0
	}
	if err == nil {
		if command == "extract" && (len(positionals) == 0 || !outputSet) {
			err = errors.New("expected at least one input and -o/--output")
		} else if command != "extract" && len(positionals) != 1 {
			err = errors.New("expected one digest path")
		}
	}
	if err != nil {
		fmt.Fprintf(stderr, "agent-kit session %s: %v\n", command, err)
		return 2
	}

	var result map[string]any
	switch command {
	case "extract":
		var digest map[string]any
		digest, err = session.Extract(positionals, excerpts, maxSnippets)
		if err == nil {
			result, err = session.WriteDigest(output, digest, outside)
		}
	case "approve":
		result, err = session.Approve(positionals[0])
	case "revoke":
		result, err = session.Revoke(positionals[0])
	case "check-approval":
		result, err = session.CheckApproval(positionals[0])
	}
	if err != nil {
		return validateError(stderr, err)
	}
	encoder := json.NewEncoder(stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		return validateError(stderr, err)
	}
	if command == "check-approval" && result["approved"] != true {
		return 1
	}
	return 0
}
