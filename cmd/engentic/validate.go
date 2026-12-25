package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"regexp"
	"slices"
	"strings"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/workflow"
)

var validateCommands = []string{"lint-upstream", "check-plan", "check-skills", "validate-artifact", "resolve-plan", "migrate-plans", "verify-citations"}
var artifactKinds = []string{"handoff", "decisions", "aporia-proposal", "eval-fixture"}
var validateLanes = []string{"plan", "fastlane", "research"}
var negativeArgument = regexp.MustCompile(`^-(?:\p{Nd}+|\p{Nd}*\.\p{Nd}+)$`)

func runValidate(args []string, stdout, stderr io.Writer) int {
	usage := "Usage: engentic validate {" + strings.Join(validateCommands, ",") + "} [arguments]"
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Fprintln(stdout, usage)
		return 0
	}
	if len(args) == 0 || !slices.Contains(validateCommands, args[0]) {
		fmt.Fprintln(stderr, usage)
		return 2
	}
	command := args[0]
	flags := flag.NewFlagSet(command, flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	flags.Usage = func() {}
	var repoRoot, planRoot, remote, issue, branch, slug, lane string
	var apply, newIdentity, noLegacy bool
	var checkoutList stringList

	positionalUsage := map[string]string{
		"lint-upstream": "<file>", "check-plan": "<plan-dir>", "check-skills": "<skills-dir>",
		"validate-artifact": "<kind> <json-file>", "verify-citations": "<report>",
	}
	switch command {
	case "check-plan":
		flags.StringVar(&repoRoot, "repo-root", "", "checkout directory used to resolve plan paths")
	case "verify-citations":
		flags.Var(&checkoutList, "checkout", "local checkout of a cited repository as OWNER/REPO=PATH; repeat per repository")
	case "resolve-plan", "migrate-plans":
		flags.StringVar(&repoRoot, "repo-root", ".", "checkout directory")
		flags.StringVar(&planRoot, "plan-root", "", "override the plan root")
		flags.StringVar(&remote, "remote", "", "override the Git origin URL")
		if command == "resolve-plan" {
			flags.StringVar(&issue, "issue", "", "forge issue or legacy Linear key")
			flags.StringVar(&branch, "branch", "", "look up an existing plan by branch")
			flags.StringVar(&lane, "lane", "plan", "plan, fastlane, or research")
			flags.StringVar(&slug, "slug", "", "kebab-case slug")
			flags.BoolVar(&newIdentity, "new-identity", false, "start a fresh namespace")
			flags.BoolVar(&noLegacy, "no-legacy", false, "disable read-only legacy plan discovery")
		} else {
			flags.BoolVar(&apply, "apply", false, "move plans without replacing targets")
		}
	}

	required := len(strings.Fields(positionalUsage[command]))
	positionals, err := parseCommandFlags(flags, args[1:], required, false)
	if errors.Is(err, flag.ErrHelp) {
		fmt.Fprintf(stdout, "Usage: engentic validate %s [options] %s\n", command, positionalUsage[command])
		printFlagDefaults(stdout, flags)
		return 0
	}
	switch {
	case err != nil:
	case len(positionals) != required:
		err = fmt.Errorf("expected %d positional arguments", required)
	case command == "validate-artifact" && !slices.Contains(artifactKinds, positionals[0]):
		err = fmt.Errorf("invalid artifact kind %q", positionals[0])
	case command == "resolve-plan" && !slices.Contains(validateLanes, lane):
		err = fmt.Errorf("invalid lane %q", lane)
	}
	if err != nil {
		fmt.Fprintf(stderr, "engentic validate %s: %v\n", command, err)
		return 2
	}

	present := make(map[string]bool)
	flags.Visit(func(f *flag.Flag) { present[f.Name] = true })
	if present["repo-root"] && repoRoot == "" {
		repoRoot = "."
	}
	var diagnostics []string
	switch command {
	case "check-plan":
		dir := positionals[0]
		if dir == "" {
			dir = "."
		}
		diagnostics = workflow.CheckPlan(dir, repoRoot)
		for _, warning := range workflow.CheckPlanResearchLinks(dir) {
			fmt.Fprintln(stderr, "WARNING:", warning)
		}
	case "check-skills":
		dir := positionals[0]
		if dir == "" {
			dir = "."
		}
		diagnostics = workflow.CheckSkills(dir)
	case "lint-upstream":
		content, err := readValidatorText(positionals[0])
		if err != nil {
			return validateError(stderr, err)
		}
		diagnostics = workflow.LintUpstream(content)
	case "validate-artifact":
		content, err := readValidatorText(positionals[1])
		if err != nil {
			return validateError(stderr, err)
		}
		if !json.Valid([]byte(content)) {
			return validateError(stderr, errors.New("invalid JSON artifact"))
		}
		decoder := json.NewDecoder(strings.NewReader(content))
		decoder.UseNumber()
		var data any
		if err := decoder.Decode(&data); err != nil {
			return validateError(stderr, err)
		}
		diagnostics = workflow.ValidateArtifact(positionals[0], data)
	case "verify-citations":
		checkouts, err := workflow.ParseCheckouts(checkoutList)
		if err != nil {
			fmt.Fprintf(stderr, "engentic validate %s: %v\n", command, err)
			return 2
		}
		return workflow.VerifyCitations(positionals[0], checkouts, stdout, stderr)
	case "resolve-plan", "migrate-plans":
		if !present["plan-root"] {
			planRoot, err = workflow.DefaultPlanRoot()
			if err != nil {
				return validateError(stderr, err)
			}
		} else if planRoot == "" {
			planRoot = "."
		}
		var remoteArg *string
		if present["remote"] {
			remoteArg = &remote
		}
		encoder := json.NewEncoder(stdout)
		encoder.SetEscapeHTML(false)
		encoder.SetIndent("", "  ")
		if command == "migrate-plans" {
			items, err := workflow.MigratePlans(planRoot, repoRoot, remoteArg, apply)
			if err != nil {
				return validateError(stderr, err)
			}
			if err := encoder.Encode(items); err != nil {
				return validateError(stderr, err)
			}
			if apply && slices.ContainsFunc(items, func(item map[string]any) bool { return item["action"] != "moved" }) {
				return 1
			}
			return 0
		}

		if lane == "research" && present["branch"] {
			return validateError(stderr, errors.New("--branch is unavailable with --lane research"))
		}
		if lane == "research" && present["issue"] {
			return validateError(stderr, errors.New("Standalone research uses --lane research --slug <slug> without --issue; planning-local research belongs in issue-<N>/RESEARCH.md"))
		}
		result, err := workflow.ResolvePlanWithWarnings(planRoot, repoRoot, remoteArg, issue, branch, lane, slug, newIdentity, noLegacy, func(err error) {
			fmt.Fprintln(stderr, "WARNING:", err)
		})
		if err != nil {
			return validateError(stderr, err)
		}
		if err := encoder.Encode(result); err != nil {
			return validateError(stderr, err)
		}
		return 0
	}

	for _, problem := range diagnostics {
		fmt.Fprintln(stderr, "ERROR:", problem)
	}
	if len(diagnostics) != 0 {
		return 1
	}
	fmt.Fprintln(stdout, command+": PASS")
	return 0
}

func parseCommandFlags(flags *flag.FlagSet, args []string, required int, sessionArgs bool) ([]string, error) {
	// flag stops at the first positional. Separate options together with their values.
	var options, positionals []string
	var unknown string
	var closedPositionals, splitPositionals bool
	for len(args) > 0 {
		arg := args[0]
		args = args[1:]
		if arg == "--" {
			// Accepted divergence: a lone "--" is rejected by this shared
			// parser where argparse accepts it as a separator.
			if required == 0 {
				return nil, errors.New("unexpected argument --")
			}
			splitPositionals = splitPositionals || (closedPositionals && len(args) > 0)
			positionals = append(positionals, args...)
			break
		}
		if !commandOptionToken(flags, arg) {
			splitPositionals = splitPositionals || closedPositionals
			positionals = append(positionals, arg)
			continue
		}
		closedPositionals = closedPositionals || (sessionArgs && len(positionals) > 0)
		shortHelp := arg == "-h" || (sessionArgs && strings.HasPrefix(arg, "-h"))
		if !shortHelp && !strings.HasPrefix(arg, "--") {
			if sessionArgs {
				unknown = arg
				continue
			}
			return nil, fmt.Errorf("unknown option %q", arg)
		}
		name, _, attached := strings.Cut(strings.TrimPrefix(strings.TrimPrefix(arg, "-"), "-"), "=")
		if shortHelp || strings.HasPrefix(arg, "--") && name != "" && strings.HasPrefix("help", name) {
			if strings.HasPrefix(arg, "-h=") || (!shortHelp && attached) {
				return nil, errors.New("option --help does not take a value")
			}
			if sessionArgs {
				// Argparse checks earlier option values before processing help.
				if err := flags.Parse(options); err != nil {
					return nil, err
				}
			}
			return nil, flag.ErrHelp
		}
		option := flags.Lookup(name)
		if option == nil && strings.HasPrefix(arg, "--") {
			var matches []*flag.Flag
			flags.VisitAll(func(f *flag.Flag) {
				if strings.HasPrefix(f.Name, name) {
					matches = append(matches, f)
				}
			})
			if len(matches) > 1 {
				return nil, fmt.Errorf("ambiguous option %q", arg)
			}
			if len(matches) == 1 {
				option = matches[0]
				arg = "--" + option.Name + arg[len(name)+2:]
			}
		}
		if option == nil && sessionArgs {
			unknown = arg
			continue
		}
		options = append(options, arg)
		if option == nil {
			continue
		}
		if _, boolean := option.Value.(interface{ IsBoolFlag() bool }); boolean {
			if attached {
				return nil, fmt.Errorf("option --%s does not take a value", option.Name)
			}
		} else if !attached {
			if len(args) == 0 || commandOptionToken(flags, args[0]) {
				return nil, fmt.Errorf("option --%s requires a value", option.Name)
			}
			options = append(options, args[0])
			args = args[1:]
		}
	}
	if splitPositionals {
		return nil, errors.New("input paths must form one group")
	}
	if err := flags.Parse(options); err != nil {
		return nil, err
	}
	if unknown != "" {
		return nil, fmt.Errorf("unknown option %q", unknown)
	}
	return positionals, nil
}

func commandOptionToken(flags *flag.FlagSet, arg string) bool {
	if !strings.HasPrefix(arg, "-") || arg == "-" || negativeArgument.MatchString(arg) {
		return false
	}
	if !strings.Contains(arg, " ") || strings.HasPrefix(arg, "-h") {
		return true
	}
	// argparse accepts an unrecognized token with a literal space as an operand.
	long, ok := strings.CutPrefix(arg, "--")
	name, _, attached := strings.Cut(long, "=")
	if !ok || !attached || name == "" {
		return false
	}
	known := strings.HasPrefix("help", name)
	flags.VisitAll(func(option *flag.Flag) {
		known = known || strings.HasPrefix(option.Name, name)
	})
	return known
}

func readValidatorText(path string) (string, error) {
	if path == "" {
		path = "."
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	if !utf8.Valid(data) {
		return "", fmt.Errorf("%s is not valid UTF-8", path)
	}
	return strings.NewReplacer("\r\n", "\n", "\r", "\n").Replace(string(data)), nil
}

func validateError(stderr io.Writer, err error) int {
	fmt.Fprintln(stderr, "ERROR:", err)
	return 1
}

// stringList collects a repeatable option, such as --checkout.
type stringList []string

func (values *stringList) String() string { return strings.Join(*values, ",") }

func (values *stringList) Set(value string) error {
	*values = append(*values, value)
	return nil
}
