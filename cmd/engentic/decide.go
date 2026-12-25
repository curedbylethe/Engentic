package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/curedbylethe/Engentic/internal/workflow"
)

var decideCommands = []string{"add", "list", "check"}

// supersedesList collects repeatable --supersedes D-<n> values.
type supersedesList []int

func (s *supersedesList) String() string {
	if s == nil || len(*s) == 0 {
		return ""
	}
	return fmt.Sprint(*s)
}

func (s *supersedesList) Set(value string) error {
	for _, ref := range strings.Split(value, ",") {
		id, err := strconv.Atoi(strings.TrimPrefix(strings.TrimSpace(ref), "D-"))
		if err != nil || id < 1 {
			return fmt.Errorf("invalid decision id %q, want D-<n>", ref)
		}
		*s = append(*s, id)
	}
	return nil
}

func runDecide(args []string, stdout, stderr io.Writer) int {
	usage := "Usage: engentic decide {" + strings.Join(decideCommands, ",") + "} [options]"
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Fprintln(stdout, usage)
		return 0
	}
	if len(args) == 0 || !slices.Contains(decideCommands, args[0]) {
		fmt.Fprintln(stderr, usage)
		return 2
	}
	command := args[0]
	flags := flag.NewFlagSet(command, flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	flags.Usage = func() {}
	var repoRoot, planRoot, title, decision, rejected, evidence, date string
	var all bool
	var supersedes supersedesList
	var taskValues stringList
	positional := ""
	if command == "check" {
		positional = "[file]"
	} else {
		flags.StringVar(&repoRoot, "repo-root", ".", "checkout directory")
		flags.StringVar(&planRoot, "plan-root", "", "override the plan root")
	}
	switch command {
	case "add":
		flags.StringVar(&title, "title", "", "one-line title")
		flags.StringVar(&decision, "decision", "", "the choice or discovered constraint")
		flags.StringVar(&rejected, "rejected", "", "alternatives rejected and why")
		flags.StringVar(&evidence, "evidence", "", "what supports it: test, file, measurement")
		flags.Var(&supersedes, "supersedes", "earlier decision this replaces, D-<n>; repeatable")
		flags.Var(&taskValues, "task", "`issue-or-slug` or none (repeatable)")
		flags.StringVar(&date, "date", time.Now().Format(time.DateOnly), "entry date, YYYY-MM-DD")
	case "list":
		flags.BoolVar(&all, "all", false, "print superseded entries too")
		flags.Var(&taskValues, "task", "filter by `issue-or-slug` or none")
	}
	maxPositionals := 0
	if command == "check" {
		maxPositionals = 1
	}
	positionals, err := parseCommandFlags(flags, args[1:], maxPositionals, false)
	if err == nil && len(positionals) > maxPositionals {
		err = fmt.Errorf("unexpected argument %q", positionals[maxPositionals])
	}
	if err == nil && command == "list" && len(taskValues) > 1 {
		err = errors.New("--task can only be used once with list")
	}
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(stdout, strings.TrimSpace(fmt.Sprintf("Usage: engentic decide %s [options] %s", command, positional)))
		printFlagDefaults(stdout, flags)
		return 0
	}
	var tasks []string
	if err == nil {
		tasks, err = workflow.NormalizeDecisionTasks(repoRoot, taskValues)
	}
	if err != nil {
		fmt.Fprintf(stderr, "engentic decide %s: %v\n", command, err)
		return 2
	}

	var path string
	if command == "check" && len(positionals) == 1 {
		path = positionals[0]
	} else {
		if planRoot == "" {
			if planRoot, err = workflow.DefaultPlanRoot(); err != nil {
				return validateError(stderr, err)
			}
		}
		namespace, err := workflow.ResolveNamespace(planRoot, repoRoot)
		if err != nil {
			return validateError(stderr, err)
		}
		path = namespace + string(os.PathSeparator) + "DECISIONS.md"
	}

	switch command {
	case "add":
		var inferenceErr error
		if len(tasks) == 0 {
			var task string
			task, inferenceErr = workflow.InferDecisionTask(planRoot, repoRoot)
			if inferenceErr == nil {
				tasks = []string{task}
			}
		}
		if err := os.MkdirAll(pathDir(path), 0o755); err != nil {
			return validateError(stderr, err)
		}
		id, err := workflow.AppendDecision(path, workflow.NewDecision{
			Date: date, Title: title, Decision: decision, Rejected: rejected, Evidence: evidence, Supersedes: supersedes, Tasks: tasks,
		})
		if err != nil {
			return validateError(stderr, err)
		}
		fmt.Fprintf(stdout, "D-%d appended to %s\n", id, path)
		if inferenceErr != nil {
			fmt.Fprintln(stderr, "engentic decide add: no task recorded.", strings.Join(strings.Fields(inferenceErr.Error()), " "))
		}
		return 0
	case "list":
		text, err := readDecisionLog(path)
		if err != nil {
			return validateError(stderr, err)
		}
		entries, _ := workflow.ParseDecisions(text)
		current := workflow.CurrentDecisions(entries)
		if !all {
			entries = current
		}
		if len(tasks) > 0 {
			missing := 0
			for _, entry := range current {
				if len(entry.Tasks) == 0 {
					missing++
				}
			}
			fmt.Fprintf(stderr, "Current decisions without a recorded task: %d\n", missing)
			entries = slices.DeleteFunc(entries, func(entry workflow.Decision) bool {
				// An all-digit selector can also be an inferred slug.
				return !slices.Contains(entry.Tasks, tasks[0]) && !slices.Contains(entry.Tasks, taskValues[0])
			})
		}
		if len(entries) == 0 && len(tasks) == 0 {
			fmt.Fprintln(stdout, "No decisions recorded in", path)
			return 0
		}
		for index, entry := range entries {
			if index > 0 {
				fmt.Fprintln(stdout)
			}
			fmt.Fprint(stdout, strings.TrimRight(entry.Text, "\n")+"\n")
		}
		return 0
	}
	text, err := readValidatorText(path)
	if err != nil {
		return validateError(stderr, err)
	}
	problems := workflow.CheckDecisions(text)
	for _, problem := range problems {
		fmt.Fprintln(stderr, "ERROR:", problem)
	}
	if len(problems) > 0 {
		return 1
	}
	fmt.Fprintln(stdout, "decide check: PASS")
	return 0
}

// readDecisionLog treats a missing log as empty.
func readDecisionLog(path string) (string, error) {
	text, err := readValidatorText(path)
	if errors.Is(err, os.ErrNotExist) {
		return workflow.DecisionsHeader + "\n", nil
	}
	return text, err
}

func pathDir(path string) string {
	if index := strings.LastIndexAny(path, `/\`); index > 0 {
		return path[:index]
	}
	return "."
}
