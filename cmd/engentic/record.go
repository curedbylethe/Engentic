package main

import (
	"errors"
	"flag"
	"fmt"
	"io"

	"github.com/curedbylethe/Engentic/internal/workflow"
)

func runRecord(args []string, stdout, stderr io.Writer) int {
	var options workflow.RecordOptions
	flags := flag.NewFlagSet("record", flag.ContinueOnError)
	flags.SetOutput(stderr)
	flags.StringVar(&options.Summary, "summary", "", "author summary file (up to 200 words)")
	flags.BoolVar(&options.Check, "check", false, "check for private data without writing HTML")
	flags.BoolVar(&options.Share, "share", false, "write a checked record if the privacy check passes")
	flags.Func("research", "include a linked research slug (repeatable)", func(value string) error {
		options.Research = append(options.Research, value)
		return nil
	})
	flags.StringVar(&options.Keep, "keep", "", "keep comma-separated finding IDs")
	flags.StringVar(&options.Replace, "replace", "", "replace comma-separated finding IDs")
	flags.StringVar(&options.Omit, "omit", "", "leave out a selected file by its preview name")
	flags.StringVar(&options.Reason, "reason", "", "reason for --keep, --replace, or --omit")
	flags.Usage = func() {
		fmt.Fprintln(stdout, "Usage: engentic record <task> [--summary FILE] [--check | --share]")
		printFlagDefaults(stdout, flags)
	}
	positionals, err := parseCommandFlags(flags, args, 1, false)
	if errors.Is(err, flag.ErrHelp) {
		flags.Usage()
		return 0
	}
	if err != nil {
		fmt.Fprintln(stderr, "engentic record:", err)
		return 2
	}
	if len(positionals) != 1 {
		fmt.Fprintln(stderr, "engentic record: expected one issue reference, task slug, or branch")
		return 2
	}
	if err := workflow.WriteRecord(".", positionals[0], options, stdout); err != nil {
		fmt.Fprintln(stderr, "engentic record:", err)
		return 1
	}
	return 0
}
