package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"
	"unicode"

	"github.com/curedbylethe/Engentic/internal/tabtext"
	"github.com/curedbylethe/Engentic/internal/workflow"
)

func runStatus(args []string, stdout, stderr io.Writer) int {
	const usage = "Usage: engentic status [--issue REF | --slug NAME | --branch NAME] [--repo-root PATH] [--json | --text]"
	flags := flag.NewFlagSet("status", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	issue := flags.String("issue", "", "select a task by issue reference")
	slug := flags.String("slug", "", "select a task by slug")
	branch := flags.String("branch", "", "select a task by recorded branch")
	repoRoot := flags.String("repo-root", ".", "inspect this checkout")
	asJSON := flags.Bool("json", false, "show JSON")
	asText := flags.Bool("text", false, "show a text report")

	positionals, err := parseCommandFlags(flags, args, 0, false)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(stdout, usage)
		printFlagDefaults(stdout, flags)
		return 0
	}
	if err == nil && len(positionals) != 0 {
		err = fmt.Errorf("unexpected argument %q", positionals[0])
	}
	selectors := 0
	flags.Visit(func(f *flag.Flag) {
		switch f.Name {
		case "issue", "slug", "branch":
			selectors++
			fallthrough
		case "repo-root":
			if err == nil && strings.TrimSpace(f.Value.String()) == "" {
				err = fmt.Errorf("--%s requires a nonempty value", f.Name)
			}
		}
	})
	if err == nil && selectors > 1 {
		err = errors.New("--issue, --slug and --branch are mutually exclusive")
	}
	if err == nil && *asJSON && *asText {
		err = errors.New("--json and --text are mutually exclusive")
	}
	if err == nil {
		err = workflow.ValidateStatusSelector(*issue, *slug)
	}
	if err != nil {
		fmt.Fprintln(stderr, "engentic status:", statusText(err.Error()))
		return 2
	}
	file, isFile := stdout.(*os.File)
	text := *asText || !*asJSON && isFile && setupTerminal(file)

	out, err := workflow.InspectStatus(*repoRoot, *issue, *slug, *branch)
	for _, warning := range out.Unreadable {
		fmt.Fprintln(stderr, "WARNING:", statusText(warning))
	}
	if err != nil {
		fmt.Fprintln(stderr, "ERROR:", statusText(err.Error()))
		if !text && len(out.Candidates) > 0 {
			if encodeErr := json.NewEncoder(stdout).Encode(out); encodeErr != nil {
				fmt.Fprintln(stderr, "ERROR:", statusText(encodeErr.Error()))
			}
		}
		return 1
	}
	if text {
		writeStatusText(stdout, out)
	} else if err := json.NewEncoder(stdout).Encode(out); err != nil {
		fmt.Fprintln(stderr, "ERROR:", statusText(err.Error()))
		return 1
	}
	return 0
}

func writeStatusText(stdout io.Writer, out workflow.StatusReport) {
	table := tabtext.NewWriter(stdout)
	row := func(label, value string) {
		fmt.Fprintf(table, "%s\t%s\n", label, tabtext.Cell(statusText(value)))
	}
	checkout := "detached HEAD"
	if out.Checkout.Branch != nil {
		checkout = *out.Checkout.Branch
	}
	tree := "clean"
	if out.Checkout.Dirty {
		tree = "dirty"
	}
	row("Checkout", checkout)
	row("HEAD", out.Checkout.Head+" ("+tree+")")
	if task := out.Task; task == nil {
		row("Task", "none recorded")
	} else {
		name := task.Path
		if task.Issue != nil {
			name = *task.Issue
		}
		row("Task", name+" ("+task.Lane+")")
		if task.Branch != nil {
			match := "matches checkout"
			if !*task.BranchMatches {
				match = "differs from checkout"
			}
			row("Task branch", *task.Branch+" ("+match+")")
		} else {
			row("Task branch", "none recorded")
		}
		if task.PlanErrors != nil {
			validity := "valid"
			if len(task.PlanErrors) != 0 {
				validity = fmt.Sprintf("invalid (%d diagnostics)", len(task.PlanErrors))
			}
			row("Plan", validity)
		}
		if task.PR != nil {
			row("PR", *task.PR+" recorded")
		} else {
			row("PR", "none recorded")
		}
		review := out.Review
		switch {
		case review.Reports == 0:
			row("Review", "none recorded")
		case review.Latest == nil:
			row("Review", fmt.Sprintf("%d reports, none apply to HEAD", review.Reports))
		default:
			detail := fmt.Sprintf("%s (%s, %s since review)", *review.Latest,
				statusCount(review.Reports, "report", "reports"), statusCount(*review.CommitsSince, "commit", "commits"))
			if *review.RemediationRecorded {
				detail += ", remediation recorded"
			}
			row("Review", detail)
			blocking := "not recorded"
			if review.Blocking != nil {
				blocking = fmt.Sprintf("%d blocking at the reviewed commit", *review.Blocking)
			}
			row("Blocking", blocking)
			criteria := "not recorded"
			if review.CriteriaNotMet != nil {
				criteria = statusCount(*review.CriteriaNotMet, "criterion", "criteria") + " not marked as met at the reviewed commit"
			}
			row("Criteria", criteria)
			if fixes := *review.RecordedFixes; fixes > 0 {
				row("Recorded fixes", statusCount(fixes, "fix", "fixes")+" recorded by the author, not confirmed by a later review")
			}
			if notFixed := *review.RecordedNotFixed; notFixed > 0 {
				row("Other outcomes", statusCount(notFixed, "finding", "findings")+" recorded as deferred, disagreed, or not reproducible")
			}
			files := review.ChangedFiles
			if files == nil {
				row("Since review", "not available")
				break
			}
			changed := statusCount(len(files), "changed file", "changed files")
			if len(files) > 0 {
				changed += ": " + strings.Join(files[:min(len(files), 5)], ", ")
			}
			if len(files) > 5 {
				changed += fmt.Sprintf(", %d more", len(files)-5)
			}
			row("Since review", changed)
		}
	}
	table.Flush()
}

func statusCount(count int, singular, plural string) string {
	if count == 1 {
		return fmt.Sprintf("%d %s", count, singular)
	}
	return fmt.Sprintf("%d %s", count, plural)
}

func statusText(s string) string {
	return strings.Map(func(r rune) rune {
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return -1
		}
		return r
	}, s)
}
