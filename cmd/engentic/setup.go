package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"

	"github.com/curedbylethe/Engentic/internal/install"
)

type setupPicker func(io.Writer, *bufio.Reader, string, []string, string) ([]string, bool)

const setupToolsQuestion = `Which optional tools do you want?
Press Enter with nothing selected to skip.
Tokless is a separate CLI that installs and configures
tools for supported agents. If needed, setup asks to
install Tokless alongside the tools you select.`

type setupCLIInstall struct {
	destination string
	apply       func() error
}

func runSetup(home string, input *bufio.Reader, out, stderr io.Writer, pick setupPicker, cli *setupCLIInstall) int {
	home = filepath.Clean(home)
	fmt.Fprintln(out, "Engentic setup")
	available := setupHarnesses()
	if len(available) == 0 {
		fmt.Fprintln(stderr, "ERROR: No supported coding agents found on PATH. Install a supported agent and run engentic again.")
		return 1
	}
	harnesses, ok := pick(out, input, "Which coding agents do you use?", available, "all")
	if !ok {
		fmt.Fprintln(out, "Setup canceled.")
		return 0
	}
	tools, ok := pick(out, input, setupToolsQuestion, install.ToklessTools(), "none")
	if !ok {
		fmt.Fprintln(out, "Setup canceled.")
		return 0
	}
	token, err := setupMigration(out, install.PlanOptions{Home: home, Only: harnesses})
	if err != nil {
		fmt.Fprintln(stderr, "ERROR:", err)
		return 1
	}

	fmt.Fprintf(out, "\nCoding agents: %s\n", strings.Join(harnesses, ", "))
	prompt := fmt.Sprintf("Apply this setup under %s? [y/N]: ", home)
	var toolHarnesses []string
	if len(tools) == 0 {
		fmt.Fprintln(out, "Optional tools: none")
	} else {
		toolHarnesses = install.ToklessSupportedHarnesses(harnesses)
		var unavailable []string
		for _, harness := range harnesses {
			if !slices.Contains(toolHarnesses, harness) {
				unavailable = append(unavailable, harness)
			}
		}
		if len(unavailable) > 0 {
			fmt.Fprintf(out, "Optional tools unavailable for %s.\n", strings.Join(unavailable, ", "))
		}
		if len(toolHarnesses) == 0 {
			prompt = fmt.Sprintf("Install Engentic skills and rules for the selected agents under %s? [y/N]: ", home)
		} else {
			targets := strings.Join(toolHarnesses, ", ")
			fmt.Fprintf(out, "Optional tools for %s: %s\n", targets, strings.Join(tools, ", "))
			if len(unavailable) > 0 {
				prompt = fmt.Sprintf("Install optional tools for %s and Engentic skills and rules for all selected agents under %s? [y/N]: ", targets, home)
			}
		}
		if slices.Contains(toolHarnesses, "opencode") {
			fmt.Fprintln(out, "Optional tools for OpenCode require OpenCode v2.")
		}
	}
	if cli != nil {
		fmt.Fprintf(out, "Setup will copy Engentic to %s and add its folder to your user PATH.\n", cli.destination)
		prompt = "Apply these setup changes? [y/N]: "
	}
	fmt.Fprint(out, prompt)
	if !readSetupYes(input) {
		fmt.Fprintln(out, "Setup canceled.")
		return 0
	}

	args := []string{"--apply", "--home", home}
	for _, harness := range harnesses {
		args = append(args, "--only", harness)
	}
	if len(toolHarnesses) > 0 {
		args = append(args, "--with-tools")
	}
	setup := &installerSetup{
		input: input, tools: tools, toolHarnesses: toolHarnesses, reviewToken: token,
	}
	code := runInstaller("install", args, out, stderr, setup)
	if code != 0 || setup.canceled || cli == nil {
		return code
	}
	if err := cli.apply(); err != nil {
		fmt.Fprintln(stderr, "ERROR: Could not put Engentic on your user PATH:", err)
		return 1
	}
	fmt.Fprintln(out, "Open a new PowerShell window from the Start menu and run engentic --version.")
	return 0
}

func setupHarnesses() []string {
	commands := map[string][]string{
		"claude-code": {"claude"},
		"opencode":    {"opencode", "opencode-native"},
		"antigravity": {"agy", "antigravity"},
		"cursor":      {"cursor-agent", "cursor"},
	}
	// Check explicit PATH entries, including relative ones, without Windows' implicit current-directory search.
	var dirs []string
	for _, entry := range filepath.SplitList(os.Getenv("PATH")) {
		if runtime.GOOS == "windows" && entry == "" {
			continue
		}
		if dir, err := filepath.Abs(entry); err == nil {
			dirs = append(dirs, dir)
		}
	}
	var available []string
	for _, harness := range install.DefaultHarnesses {
		names := commands[harness]
		if len(names) == 0 {
			names = []string{harness}
		}
		for _, name := range names {
			if slices.ContainsFunc(dirs, func(dir string) bool {
				_, err := exec.LookPath(filepath.Join(dir, name))
				return err == nil
			}) {
				available = append(available, harness)
				break
			}
		}
	}
	return available
}

func setupMigration(out io.Writer, opts install.PlanOptions) (string, error) {
	plan, err := install.PlanInstall(opts)
	if err != nil || len(plan.Collisions) == 0 {
		return "", err
	}
	plan, err = install.PlanMigrate(opts)
	if err != nil {
		return "", err
	}
	var replace, blocked []string
	for _, item := range *plan.Migrations {
		if item.Action == "replace" {
			replace = append(replace, strconv.Quote(item.Path))
		} else {
			blocked = append(blocked, fmt.Sprintf("  %q (%q)", item.Path, item.Reason))
		}
	}
	if len(blocked) > 0 {
		return "", fmt.Errorf("move these items aside and run setup again:\n%s", strings.Join(blocked, "\n"))
	}
	if len(replace) == 0 {
		return "", nil
	}
	fmt.Fprintln(out, "\nSetup will replace these skills and keep a rollback backup:")
	for _, path := range replace {
		fmt.Fprintln(out, " ", path)
	}
	return plan.ReviewToken, nil
}

func setupChoices(out io.Writer, input *bufio.Reader, question string, options []string, defaultChoice string) ([]string, bool) {
	fmt.Fprintln(out, question)
	for i, name := range options {
		fmt.Fprintf(out, "  %d. %s\n", i+1, setupLabel(name))
	}
	prompt := "Enter numbers separated by commas, or all"
	if defaultChoice == "none" {
		prompt += ", or none"
	}
	for {
		fmt.Fprintf(out, "%s [%s]: ", prompt, defaultChoice)
		line, err := input.ReadString('\n')
		if err != nil {
			return nil, false
		}
		choice := strings.ToLower(strings.TrimSpace(line))
		if choice == "" {
			choice = defaultChoice
		}
		if choice == "all" {
			return options, true
		}
		if choice == "none" && defaultChoice == "none" {
			return nil, true
		}
		fields := strings.Split(choice, ",")
		selected := make([]string, 0, len(fields))
		for _, field := range fields {
			number, err := strconv.Atoi(strings.TrimSpace(field))
			if err != nil || number < 1 || number > len(options) {
				selected = nil
				break
			}
			name := options[number-1]
			if !slices.Contains(selected, name) {
				selected = append(selected, name)
			}
		}
		if len(selected) > 0 {
			return selected, true
		}
		fmt.Fprintln(out, "Enter a choice from the list.")
	}
}

func readSetupYes(input *bufio.Reader) bool {
	line, err := input.ReadString('\n')
	answer := strings.ToLower(strings.TrimSpace(line))
	return err == nil && (answer == "y" || answer == "yes")
}

func printSetupResult(out, stderr io.Writer, result any) int {
	var core *install.ApplyResult
	switch result := result.(type) {
	case *install.ApplyResult:
		core = result
	case toolchainApplyResult:
		core = result.ApplyResult
		if result.Detail != "" {
			fmt.Fprintln(stderr, result.Detail)
		}
		if result.Status != "ok" && core != nil {
			if verification := result.Toolchain.Verification; verification.Status() != "ok" {
				fmt.Fprintln(stderr, "Optional tool setup is incomplete.")
			}
			fmt.Fprintln(stderr, "Verification found problems. Run Engentic doctor for details.")
		}
	}
	if core != nil {
		fmt.Fprintln(out, "Engentic skills and rules installed.")
		if core.Timestamp != nil {
			fmt.Fprintf(out, "Backup ID: %s\n", *core.Timestamp)
		}
	}
	return 0
}
