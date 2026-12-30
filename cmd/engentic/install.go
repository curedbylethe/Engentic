package main

import (
	"bufio"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/curedbylethe/Engentic/internal/install"
)

type stringSliceFlag []string

func (s *stringSliceFlag) String() string { return strings.Join(*s, ",") }
func (s *stringSliceFlag) Set(v string) error {
	*s = append(*s, v)
	return nil
}

// installerStdin is the approval-prompt input; tests replace it.
var installerStdin io.Reader = os.Stdin

func approveToklessInstall(home, reason string, input *bufio.Reader, stderr io.Writer) bool {
	dest := filepath.Join(home, ".local", "bin", "tokless")
	if runtime.GOOS == "windows" {
		dest += ".exe"
	}
	fmt.Fprintf(stderr, "No compatible Tokless found (%s).\n", reason)
	fmt.Fprintln(stderr, "Engentic uses the separate Tokless CLI to install and configure the selected optional tools.")
	fmt.Fprintln(stderr, "For core rules and skills only, leave all optional tools unselected in setup")
	fmt.Fprintln(stderr, "or run engentic install --apply without --with-tools.")
	fmt.Fprintf(stderr, "Install the latest Tokless binary (verified against the release SHA256SUMS) to %s? [y/N]: ", dest)
	line, err := input.ReadString('\n')
	if err != nil && line == "" {
		return false
	}
	answer := strings.ToLower(strings.TrimSpace(line))
	return answer == "y" || answer == "yes"
}

func runInstallerCommand(command string, args []string, stdout, stderr io.Writer) int {
	return runInstaller(command, args, stdout, stderr, nil)
}

func doctorTerminalCapable() bool {
	term := os.Getenv("TERM")
	return term != "dumb" && (term != "" || runtime.GOOS == "windows")
}

func doctorUnicode() bool {
	for _, name := range []string{"LC_ALL", "LC_CTYPE", "LANG"} {
		if locale := strings.ToLower(os.Getenv(name)); locale != "" {
			return strings.Contains(locale, "utf-8") || strings.Contains(locale, "utf8")
		}
	}
	return true
}

type installerSetup struct {
	input         *bufio.Reader
	tools         []string
	toolHarnesses []string
	reviewToken   string
	canceled      bool
}

func runInstaller(command string, args []string, stdout, stderr io.Writer, setup *installerSetup) int {
	flags := flag.NewFlagSet(command, flag.ContinueOnError)
	flags.SetOutput(io.Discard)

	defaultHome, err := os.UserHomeDir()
	if err != nil {
		defaultHome = ""
	}

	home := flags.String("home", defaultHome, "target home directory")
	backupRoot := flags.String("backup-root", "", "Backup directory (default: <home>/.agents/backups)")
	ownershipFile := flags.String("ownership-file", "", "Ownership manifest path")
	var only stringSliceFlag
	flags.Var(&only, "only", "Limit to harness(es): claude-code, codex, opencode, pi, antigravity, copilot, cursor")
	withTools := flags.Bool("with-tools", false, "Add RTK, ProjectMem, Context-Mode, CodeGraph, Caveman and Ponytail through Tokless")
	withHooks := flags.Bool("with-hooks", false, "Deprecated: accepted for compatibility. Legacy hook snippets have been retired")
	pruneManagedBroken := flags.Bool("prune-managed-broken", false, "Remove broken symlinks owned by engentic")
	fullDiff := flags.Bool("full-diff", false, "Include surrounding lines in dry-run diffs")
	linkBin := flags.Bool("link-bin", false, "Unsupported in standalone binary (refused; install binary on PATH directly)")
	force := flags.Bool("force", false, "Allow --rollback to overwrite post-install edits")
	migrate := flags.Bool("migrate", false, "Preview or replace colliding skill installations with a backup")
	reviewToken := flags.String("review-token", "", "Token returned by --migrate --dry-run")

	dryRun := flags.Bool("dry-run", false, "Preview install plan without modifying disk (default)")
	apply := flags.Bool("apply", false, "Install managed rule blocks, skill links, and shared contracts")
	doctor := flags.Bool("doctor", false, "Validate installed state, release freshness, PATH, and hooks")
	uninstall := flags.Bool("uninstall", false, "Remove managed rule blocks and owned symlinks")
	rollback := flags.String("rollback", "", "Restore exact prior state from backup timestamp")

	requiredPos := 0
	usage := "Usage: engentic install [options]"
	var jsonOutput, textOutput, verboseDoctor bool
	switch command {
	case "uninstall":
		usage = "Usage: engentic uninstall [options]"
	case "doctor":
		usage = "Usage: engentic doctor [--json | --text] [--verbose] [options]"
		flags.BoolVar(&jsonOutput, "json", false, "Write JSON (default when stdout is not a terminal)")
		flags.BoolVar(&textOutput, "text", false, "Write a text report (default when stdout is a terminal)")
		flags.BoolVar(&verboseDoctor, "verbose", false, "Show check details (incompatible with --json). Hook notes cover managed harnesses.")
	case "rollback":
		usage = "Usage: engentic rollback <timestamp> [options]"
		requiredPos = 1
	}

	positionals, parseErr := parseExactInstallerFlags(flags, args, requiredPos)
	if errors.Is(parseErr, flag.ErrHelp) {
		fmt.Fprintln(stdout, usage)
		printFlagDefaults(stdout, flags)
		return 0
	}

	present := map[string]bool{}
	flags.Visit(func(f *flag.Flag) { present[f.Name] = true })

	if command == "rollback" && parseErr == nil {
		if len(positionals) == 1 && !present["rollback"] {
			*rollback = positionals[0]
			present["rollback"] = true
			positionals = nil
		}
	}

	if parseErr == nil {
		switch command {
		case "uninstall":
			if present["dry-run"] || present["apply"] || present["doctor"] || present["rollback"] {
				parseErr = errors.New("mode flags are mutually exclusive with uninstall")
			}
			*uninstall = true
			present["uninstall"] = true
		case "doctor":
			if present["dry-run"] || present["apply"] || present["uninstall"] || present["rollback"] {
				parseErr = errors.New("mode flags are mutually exclusive with doctor")
			} else if jsonOutput && textOutput {
				parseErr = errors.New("--json and --text are mutually exclusive")
			} else if jsonOutput && verboseDoctor {
				parseErr = errors.New("--json and --verbose are mutually exclusive")
			}
			*doctor = true
			present["doctor"] = true
		case "rollback":
			if present["dry-run"] || present["apply"] || present["doctor"] || present["uninstall"] {
				parseErr = errors.New("mode flags are mutually exclusive with rollback")
			}
			if !present["rollback"] || *rollback == "" {
				parseErr = errors.New("rollback requires a timestamp")
			}
		case "install":
			modeCount := 0
			for _, m := range []string{"dry-run", "apply", "doctor", "uninstall", "rollback"} {
				if present[m] {
					modeCount++
				}
			}
			if modeCount > 1 {
				parseErr = errors.New("--dry-run, --apply, --doctor, --uninstall, and --rollback are mutually exclusive")
			}
		}
		if parseErr == nil && len(positionals) != 0 {
			parseErr = fmt.Errorf("unexpected argument %q", positionals[0])
		}
	}
	if parseErr != nil {
		fmt.Fprintln(stderr, usage)
		fmt.Fprintf(stderr, "engentic %s: %v\n", command, parseErr)
		return 2
	}

	if *home == "" {
		*home = "."
	} else {
		*home = filepath.Clean(*home)
	}
	bRoot := *backupRoot
	if bRoot == "" {
		bRoot = filepath.Join(*home, ".agents", "backups")
	} else {
		bRoot = filepath.Clean(bRoot)
	}
	if *ownershipFile != "" {
		*ownershipFile = filepath.Clean(*ownershipFile)
	}

	if *withTools && (*migrate || *rollback != "" || *doctor || *uninstall) {
		fmt.Fprintln(stderr, "ERROR: --with-tools requires a plain --dry-run or --apply install")
		return 1
	}
	if *migrate && (*rollback != "" || *doctor || *uninstall) {
		fmt.Fprintln(stderr, "ERROR: --migrate requires --dry-run or --apply")
		return 1
	}
	if present["review-token"] && *reviewToken != "" && (!*migrate || !*apply) {
		fmt.Fprintln(stderr, "ERROR: --review-token requires --migrate --apply")
		return 1
	}

	emitJSON := func(v any) int {
		enc := json.NewEncoder(stdout)
		enc.SetEscapeHTML(false)
		enc.SetIndent("", "  ")
		if err := enc.Encode(v); err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		return 0
	}
	var tools []string
	toolHarnesses := []string(only)
	if setup != nil {
		tools = setup.tools
		toolHarnesses = setup.toolHarnesses
		emitJSON = func(v any) int { return printSetupResult(stdout, stderr, v) }
	}

	if *withHooks {
		fmt.Fprintln(stderr, install.LegacySafetyHookRetirement)
	}

	opts := install.PlanOptions{
		Home: *home, Only: only, OwnershipPath: *ownershipFile,
		PruneManagedBroken: *pruneManagedBroken, FullDiff: *fullDiff, LinkBin: *linkBin,
	}
	applyOpts := install.ApplyOptions{PlanOptions: opts, BackupRoot: bRoot, Migrate: *migrate, ReviewToken: *reviewToken}
	if setup != nil && setup.reviewToken != "" {
		applyOpts.Migrate = true
		applyOpts.ReviewToken = setup.reviewToken
	}
	applyCore := func() int {
		res, err := install.ApplyInstall(applyOpts)
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		return emitJSON(res)
	}
	if *withTools {
		if err := install.PreflightToklessCore(applyOpts); err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		provider, err := install.PrepareTokless(*home, toolHarnesses, tools...)
		if setup != nil && err != nil && (provider == nil || !provider.ToklessBootstrapOK) {
			fmt.Fprintf(stderr, "Optional tools unavailable: %v\n", err)
			fmt.Fprint(stdout, "Continue setup without optional tools? [y/N]: ")
			if !readSetupYes(setup.input) {
				setup.canceled = true
				fmt.Fprintln(stdout, "Setup canceled.")
				return 0
			}
			return applyCore()
		}
		if *apply && provider != nil && provider.ToklessBootstrapOK {
			input := bufio.NewReader(installerStdin)
			if setup != nil {
				input = setup.input
			}
			if !approveToklessInstall(*home, provider.NeedsTokless, input, stderr) {
				fmt.Fprintln(stderr, "ERROR: Tokless not installed. Nothing was changed; install Tokless v1.0.19 or newer and re-run, or approve the bootstrap prompt on --apply.")
				return 1
			}
			if installErr := install.InstallLatestTokless(*home); installErr != nil {
				fmt.Fprintln(stderr, "ERROR: installing Tokless:", installErr)
				return 1
			}
			provider, err = install.PrepareTokless(*home, toolHarnesses, tools...)
		}
		if err != nil && (provider == nil || *apply) {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		if *apply {
			return applyWithTools(applyOpts, provider, emitJSON, stderr)
		}
		plan, err := install.PlanInstall(opts)
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		code := emitJSON(struct {
			Mode string `json:"mode"`
			*install.InstallPlan
			Toolchain *install.ToklessProvider `json:"toolchain"`
		}{"dry-run", plan, provider})
		if !provider.Ready {
			return 1
		}
		return code
	}
	switch {
	case *rollback != "":
		res, err := install.Rollback(bRoot, *rollback, *force, false)
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		return emitJSON(res)

	case *doctor:
		res, err := install.RunDoctorWithOptions(install.DoctorOptions{
			Home:          *home,
			Only:          only,
			OwnershipPath: *ownershipFile,
		})
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		display := install.DoctorTextOptions{Verbose: verboseDoctor}
		terminal := false
		if command == "doctor" && !jsonOutput {
			if file, ok := stdout.(*os.File); ok {
				display.Width, terminal = terminalSize(file)
				if terminal && doctorTerminalCapable() {
					display.Unicode = doctorUnicode()
					if terminalColorEnabled() {
						if restore := beginDoctorANSI(file); restore != nil {
							defer restore()
							display.Color = true
						}
					}
				}
			}
		}
		if textOutput || verboseDoctor || terminal {
			display.Unwrapped = !terminal
			for _, name := range []string{"home", "only", "ownership-file"} {
				if present[name] {
					display.ScopeFlags = append(display.ScopeFlags, "--"+name)
				}
			}
			if err := res.WriteText(stdout, display); err != nil {
				fmt.Fprintln(stderr, "ERROR:", err)
				return 1
			}
		} else if code := emitJSON(res); code != 0 {
			return code
		}
		if res.Status == "ok" {
			return 0
		}
		return 1

	case *uninstall:
		res, err := install.ApplyUninstall(*home, bRoot, only, *ownershipFile)
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		for _, s := range res.HookSkipped {
			fmt.Fprintf(stderr, "WARNING: legacy safety hook not removed at %s (%s): %s %s\n", s.Target, s.Harness, s.Reason, s.Manual)
		}
		if res.LegacyHookWrapperRemoved != "" {
			fmt.Fprintf(stderr, "WARNING: removed the legacy safety hook wrapper at %s. Review user and project Claude Code and Codex hook settings for remaining references and remove them manually.\n", res.LegacyHookWrapperRemoved)
		}
		return emitJSON(res)

	case *apply:
		return applyCore()

	default:
		_ = *dryRun

		var plan *install.InstallPlan
		if *migrate {
			plan, err = install.PlanMigrate(opts)
		} else {
			plan, err = install.PlanInstall(opts)
		}
		if err != nil {
			fmt.Fprintln(stderr, "ERROR:", err)
			return 1
		}
		out := struct {
			Mode string `json:"mode"`
			*install.InstallPlan
		}{
			Mode:        "dry-run",
			InstallPlan: plan,
		}
		return emitJSON(out)
	}
}

func parseExactInstallerFlags(flags *flag.FlagSet, args []string, allowedPos int) ([]string, error) {
	var options, positionals []string
	for len(args) > 0 {
		arg := args[0]
		args = args[1:]
		if arg == "--" {
			if allowedPos == 0 {
				return nil, errors.New("unexpected argument --")
			}
			positionals = append(positionals, args...)
			break
		}
		if arg == "-h" || arg == "--help" {
			return nil, flag.ErrHelp
		}
		if !strings.HasPrefix(arg, "-") || arg == "-" {
			positionals = append(positionals, arg)
			continue
		}
		if !strings.HasPrefix(arg, "--") {
			return nil, fmt.Errorf("unknown option %q", arg)
		}
		name, _, attached := strings.Cut(strings.TrimPrefix(arg, "--"), "=")
		if name == "help" {
			if attached {
				return nil, errors.New("option --help does not take a value")
			}
			return nil, flag.ErrHelp
		}
		option := flags.Lookup(name)
		if option == nil {
			return nil, fmt.Errorf("unknown option %q", arg)
		}
		options = append(options, arg)
		if _, boolean := option.Value.(interface{ IsBoolFlag() bool }); boolean {
			if attached {
				return nil, fmt.Errorf("option --%s does not take a value", option.Name)
			}
		} else if !attached {
			if len(args) == 0 || args[0] == "--" || commandOptionToken(flags, args[0]) {
				return nil, fmt.Errorf("option --%s requires a value", option.Name)
			}
			options = append(options, args[0])
			args = args[1:]
		}
	}
	return positionals, flags.Parse(options)
}

type toolchainApplyResult struct {
	*install.ApplyResult
	Mode      string `json:"mode"`
	Status    string `json:"status"`
	Detail    string `json:"detail,omitempty"`
	Toolchain struct {
		*install.ToklessProvider
		Exit         int                          `json:"provider_exit"`
		Verification *install.ToklessVerification `json:"verification,omitempty"`
	} `json:"toolchain"`
}

func applyWithTools(opts install.ApplyOptions, provider *install.ToklessProvider, emit func(any) int, stderr io.Writer) int {
	path := opts.OwnershipPath
	if path == "" {
		path = install.DefaultOwnershipPath(opts.Home)
	}
	record := func(providerPhase, corePhase string) error {
		return install.RecordToklessExpectation(path, provider.Harnesses, provider.Tools, provider.Version, providerPhase, corePhase)
	}
	out := toolchainApplyResult{Mode: "apply", Status: "incomplete"}
	out.Toolchain.ToklessProvider = provider
	if err := provider.Apply(); err != nil {
		out.Toolchain.Exit = -1
		var exitErr *exec.ExitError
		if errors.As(err, &exitErr) {
			out.Toolchain.Exit = exitErr.ExitCode()
		}
		out.Detail = fmt.Sprintf("Tokless failed (%v). Provider changes may be partial. Check tokless doctor, then retry.", err)
		if err := record("failed", "not-started"); err != nil {
			fmt.Fprintln(stderr, "ERROR: recording provider failure:", err)
		}
		emit(out)
		return 1
	}
	if err := record("applied", "pending"); err != nil {
		fmt.Fprintln(stderr, "ERROR: Tokless applied, recording state:", err)
		return 1
	}
	res, err := install.ApplyInstall(opts)
	if err != nil {
		fmt.Fprintln(stderr, "ERROR: core install after Tokless applied:", err)
		if err := record("applied", "failed"); err != nil {
			fmt.Fprintln(stderr, "ERROR: recording core failure:", err)
		}
		return 1
	}
	if err := record("applied", "applied"); err != nil {
		fmt.Fprintln(stderr, "ERROR: recording completed install:", err)
		return 1
	}
	report, err := install.RunDoctorWithOptions(install.DoctorOptions{Home: opts.Home, Only: opts.Only, OwnershipPath: path})
	if err != nil {
		fmt.Fprintln(stderr, "ERROR:", err)
		return 1
	}
	out.ApplyResult, out.Status, out.Toolchain.Verification = res, report.Status, report.Toolchain
	code := emit(out)
	if out.Status != "ok" {
		return 1
	}
	return code
}
