package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/curedbylethe/Engentic/internal/guard"
	"github.com/curedbylethe/Engentic/internal/install"
)

var stdin io.Reader = os.Stdin

const hookUsage = "Usage: engentic hook one-way-door [--decision ask|deny]\n       engentic hook remove [--apply|--dry-run] [--home PATH] [--only HARNESS]... [--backup-root PATH] [--ownership-file PATH] [--json|--text]"

func runHook(args []string, stdout, stderr io.Writer) int {
	if len(args) > 0 && args[0] == "remove" {
		return runHookRemove(args[1:], stdout, stderr)
	}
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Fprintln(stdout, hookUsage)
		return 0
	}
	if len(args) == 0 || args[0] != "one-way-door" {
		fmt.Fprintln(stderr, hookUsage)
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
		stdout.Write(guard.Output("deny", guard.ReasonUnsupported))
		return 0
	}

	payload, err := io.ReadAll(stdin)
	reason := guard.ReasonParse
	if err == nil {
		reason = guard.Check(payload)
	}
	if reason != "" {
		stdout.Write(guard.Output(decision, reason))
	}
	return 0
}

// runHookRemove implements `engentic hook remove` (default dry-run preview).
// Path-safety refusals from planning exit 1 before any write; per-file
// skips (ambiguous or malformed) are reported and exit 0. Usage errors
// exit 2.
func runHookRemove(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("hook remove", flag.ContinueOnError)
	fs.SetOutput(stderr)
	fs.Usage = func() { fmt.Fprintln(stderr, hookUsage) }
	homeDef, _ := os.UserHomeDir()
	home := fs.String("home", homeDef, "")
	var only stringSliceFlag
	fs.Var(&only, "only", "")
	backupRoot := fs.String("backup-root", "", "")
	ownershipFile := fs.String("ownership-file", "", "")
	apply := fs.Bool("apply", false, "")
	dryRun := fs.Bool("dry-run", false, "")
	jsonOut := fs.Bool("json", false, "")
	textOut := fs.Bool("text", false, "")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	if fs.NArg() > 0 || (*apply && *dryRun) || (*jsonOut && *textOut) {
		fmt.Fprintln(stderr, hookUsage)
		return 2
	}
	if *home == "" {
		fmt.Fprintln(stderr, "ERROR: --home is required")
		return 2
	}
	opts := install.HookRemoveOptions{
		Home: *home, Only: []string(only), BackupRoot: *backupRoot,
		OwnershipFile: *ownershipFile,
	}
	var result *install.HookRemoveResult
	var err error
	if *apply {
		result, err = install.ApplySafetyHookRemoval(opts)
	} else {
		var plan *install.SafetyHookRemovalPlan
		plan, err = install.PlanSafetyHookRemovalExport(opts.Home, opts.Only, nil)
		if err == nil {
			result = &install.HookRemoveResult{DryRun: true, ChangedFiles: []string{}, DeletedFiles: []string{}}
			for _, e := range plan.Entries {
				if e.Action == "hook_delete_plugin" {
					result.DeletedFiles = append(result.DeletedFiles, e.Target)
				} else {
					result.ChangedFiles = append(result.ChangedFiles, e.Target)
				}
			}
			result.Skipped = plan.Skipped
			if result.Skipped == nil {
				result.Skipped = []install.SafetyHookSkip{}
			}
		}
	}
	if err != nil {
		fmt.Fprintln(stderr, "ERROR:", err)
		if result != nil && result.ManifestPath != nil {
			ts := ""
			if result.Timestamp != nil {
				ts = *result.Timestamp
			}
			fmt.Fprintf(stderr, "Partial apply recorded in %s; restore with: engentic rollback %s\n", *result.ManifestPath, ts)
		}
		return 1
	}
	if *jsonOut {
		enc := json.NewEncoder(stdout)
		enc.SetEscapeHTML(false)
		enc.SetIndent("", "  ")
		if encErr := enc.Encode(result); encErr != nil {
			fmt.Fprintln(stderr, "ERROR:", encErr)
			return 1
		}
		return 0
	}
	if result.DryRun {
		fmt.Fprintln(stdout, "DRY-RUN: no files changed; pass --apply to remove the legacy safety hooks above")
	} else {
		fmt.Fprintf(stdout, "Removed legacy safety hooks from %d file(s); deleted %d plugin file(s)\n", len(result.ChangedFiles), len(result.DeletedFiles))
		if result.ManifestPath != nil {
			fmt.Fprintf(stdout, "Backup manifest: %s\n", *result.ManifestPath)
		}
	}
	for _, target := range result.ChangedFiles {
		fmt.Fprintf(stdout, "%s legacy safety hook: %s\n", map[bool]string{true: "would remove", false: "removed"}[!result.DryRun], target)
	}
	for _, target := range result.DeletedFiles {
		fmt.Fprintf(stdout, "%s plugin: %s\n", map[bool]string{true: "would delete", false: "deleted"}[!result.DryRun], target)
	}
	for _, skip := range result.Skipped {
		fmt.Fprintf(stdout, "SKIPPED %s (%s): %s\n", skip.Target, skip.Harness, skip.Reason)
		if skip.Manual != "" {
			fmt.Fprintf(stdout, "  Manual steps for %s: %s\n", skip.Target, skip.Manual)
		}
	}
	return 0
}
