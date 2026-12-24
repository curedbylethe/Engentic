package install

import (
	"fmt"
	"io"
	"slices"
	"strings"
	"unicode"

	"github.com/rivo/uniseg"
)

const doctorReinstall = "engentic install --apply"

type doctorField struct{ label, value string }

// doctorPresentation carries evidence from the check site for text output only.
type doctorPresentation struct {
	title, harness, action, command string
	fields                          []doctorField
	missing, obsolete               []string
	omitFromText                    bool
}

func doctorFields(label string, values []string) []doctorField {
	fields := make([]doctorField, len(values))
	for i, value := range values {
		fields[i] = doctorField{label, value}
		label = ""
	}
	return fields
}

type DoctorTextOptions struct {
	Width                   int
	Color, Unicode, Verbose bool
	Unwrapped               bool
	ScopeFlags              []string
}

const (
	doctorRelease = iota
	doctorRules
	doctorHarnesses
	doctorHooks
	doctorTools
)

var doctorSections = [...]string{
	"Installation & release", "Managed rules & skills", "Harness configuration", "Safety hooks", "Optional toolchain",
}

func doctorCheckSection(check string) int {
	switch check {
	case "harness-not-installed", "duplicate-skill-discovery":
		return doctorHarnesses
	case "safety-hook", "hook-command-path", "hooks-posix-only":
		return doctorHooks
	case "stale-skill-set", "skill-integrity", "broken-managed-symlink", "foreign-broken-symlinks":
		return doctorRules
	}
	if strings.HasPrefix(check, "managed-") {
		return doctorRules
	}
	return doctorRelease
}

type doctorSeverity struct {
	code, heading, one, many, glyph, ascii, color string
}

var doctorSeverities = [...]doctorSeverity{
	{"FAIL", "FAILURES", "failed", "failed", "✕", "x", "1;31"},
	{"WARN", "WARNINGS", "warning", "warnings", "◈", "!", "33"},
	{"UNVERIFIED", "UNVERIFIED", "unverified", "unverified", "?", "?", "36"},
	{"PASS", "", "passed", "passed", "✓", "+", "32"},
	{"INFO", "", "info", "info", "·", "-", "2;36"},
}

type doctorFinding struct {
	DoctorCheck
	harnesses            []string
	tool, evidence, lane string
}

func (r DoctorReport) findings() []doctorFinding {
	findings := make([]doctorFinding, 0, len(r.Checks))
	for _, check := range r.Checks {
		if check.text.omitFromText {
			continue
		}
		finding := doctorFinding{DoctorCheck: check}
		if check.text.harness != "" {
			finding.harnesses = []string{check.text.harness}
		}
		findings = append(findings, finding)
	}
	if r.Toolchain != nil {
		for _, check := range r.Toolchain.Checks {
			findings = append(findings, doctorFinding{
				DoctorCheck: check.DoctorCheck, harnesses: []string{check.Harness},
				tool: check.Tool, evidence: check.Evidence, lane: check.Lane,
			})
		}
	}
	return findings
}

func groupDoctorFindings(findings []doctorFinding) []doctorFinding {
	var grouped []doctorFinding
	for _, finding := range findings {
		if finding.Check == "stale-skill-set" && finding.text.title != "" {
			match := slices.IndexFunc(grouped, func(other doctorFinding) bool {
				return other.Check == finding.Check && other.Severity == finding.Severity &&
					other.text.title == finding.text.title && other.text.action == finding.text.action &&
					other.text.command == finding.text.command && slices.Equal(other.text.fields, finding.text.fields) &&
					slices.Equal(other.text.missing, finding.text.missing) && slices.Equal(other.text.obsolete, finding.text.obsolete)
			})
			if match >= 0 {
				grouped[match].harnesses = append(grouped[match].harnesses, finding.harnesses...)
				continue
			}
		}
		grouped = append(grouped, finding)
	}
	return grouped
}

type doctorTextWriter struct {
	strings.Builder
	DoctorTextOptions
}

func (w *doctorTextWriter) style(color, value string) string {
	if !w.Color || color == "" {
		return value
	}
	return "\x1b[" + color + "m" + value + "\x1b[0m"
}

func (w *doctorTextWriter) marker(severity doctorSeverity) string {
	glyph := severity.ascii
	if w.Unicode {
		glyph = severity.glyph
	}
	return w.style(severity.color, glyph)
}

func (w *doctorTextWriter) rule() {
	rule := "-"
	if w.Unicode {
		rule = "─"
	}
	fmt.Fprintln(w, w.style("2", strings.Repeat(rule, w.Width)))
}

func (w *doctorTextWriter) section(title string) {
	fmt.Fprintf(w, "\n%s\n", w.style("1", title))
	w.rule()
}

const doctorLabelWidth = 13

func (w *doctorTextWriter) field(label, value, color string) {
	w.wrap("    "+w.style("2", fmt.Sprintf("%-*s", doctorLabelWidth, label)), doctorLabelWidth+4, value, color)
}

func (w *doctorTextWriter) literal(label, value, color string) {
	value = doctorText(value)
	if w.Unwrapped || 4+doctorLabelWidth+uniseg.StringWidth(value) <= w.Width {
		w.field(label, value, color)
		return
	}
	// Let the terminal soft-wrap long paths and commands so they stay copyable.
	fmt.Fprintln(w, "    "+w.style("2", label))
	fmt.Fprintln(w, "    "+w.style(color, value))
}

func (w *doctorTextWriter) findingTitle(severity doctorSeverity, title string) {
	w.wrap(w.marker(severity)+" ", 2, title, "1")
}

func doctorCount(n int, severity doctorSeverity) string {
	label := severity.many
	if n == 1 {
		label = severity.one
	}
	return fmt.Sprintf("%d %s", n, label)
}

func (w *doctorTextWriter) counts(counts [len(doctorSeverities)]int, prefix string, columns int) {
	start := columns
	for i, severity := range doctorSeverities {
		if counts[i] == 0 {
			continue
		}
		value := doctorCount(counts[i], severity)
		if !w.Unwrapped && columns > start && columns+3+len(value) > w.Width {
			fmt.Fprintln(w)
			prefix, columns = strings.Repeat(" ", start), start
		}
		if columns > start {
			w.WriteString("   ")
			columns += 3
		} else {
			w.WriteString(prefix)
		}
		w.WriteString(w.style(severity.color, value))
		columns += len(value)
	}
	w.WriteByte('\n')
}

func (w *doctorTextWriter) summary(counts [len(doctorSeverities)]int, status string) {
	severity, verdict := doctorSeverities[3], "Installation is healthy"
	switch {
	case status == "fail":
		severity, verdict = doctorSeverities[0], "Installation requires attention"
	case status == "incomplete":
		severity, verdict = doctorSeverities[2], "Installation is partially verified"
	case counts[1] > 0:
		severity, verdict = doctorSeverities[1], "Installation has warnings"
	}
	fmt.Fprintln(w)
	w.wrap(w.marker(severity)+" ", 2, verdict, "1")
	w.counts(counts, "  ", 2)
}

func (w *doctorTextWriter) diagnostics(counts [len(doctorSections)][len(doctorSeverities)]int, ownershipFailed bool) {
	w.section("DIAGNOSTICS")
	for section, label := range doctorSections {
		row := counts[section]
		strongest := slices.IndexFunc(row[:], func(n int) bool { return n > 0 })
		prefix := "  "
		if strongest >= 0 {
			prefix = w.marker(doctorSeverities[strongest]) + " "
		}
		labelWidth, statusPrefix := 28, fmt.Sprintf("%s%-26s", prefix, label)
		if w.Width < 52 {
			fmt.Fprintln(w, prefix+label)
			labelWidth, statusPrefix = 4, "    "
		}
		if strongest < 0 {
			status := "No findings"
			switch {
			case ownershipFailed:
				status = "Not checked"
			case section == doctorTools:
				status = "No integration expected"
			}
			w.wrap(statusPrefix, labelWidth, status, "2")
		} else {
			w.counts(row, statusPrefix, labelWidth)
		}
	}
}

func (w *doctorTextWriter) finding(severity doctorSeverity, finding doctorFinding, sharedReinstall bool) {
	text := finding.text
	if text.title == "" {
		text.title = strings.ReplaceAll(finding.Check, "-", " ")
	}
	w.findingTitle(severity, text.title)
	if len(finding.harnesses) > 0 {
		label := "Harness"
		if len(finding.harnesses) > 1 {
			label = "Harnesses"
		}
		w.field(label, strings.Join(finding.harnesses, ", "), "")
	}
	if finding.tool != "" {
		w.field("Tool", finding.tool, "")
	}
	if finding.evidence != "" {
		w.literal("Evidence", finding.evidence, "")
	}
	if finding.text.title == "" {
		w.field("Detail", finding.Detail, "")
	}
	for _, field := range text.fields {
		if field.label == "Alternative" {
			w.literal(field.label, field.value, "1;36")
		} else {
			w.literal(field.label, field.value, "")
		}
	}
	for _, skills := range []struct {
		label string
		names []string
	}{{"Missing", text.missing}, {"Obsolete", text.obsolete}} {
		if len(skills.names) > 0 {
			noun := "skills"
			if len(skills.names) == 1 {
				noun = "skill"
			}
			if len(finding.harnesses) > 1 {
				noun += " each"
			}
			w.field(skills.label, fmt.Sprintf("%d %s", len(skills.names), noun), "")
		}
	}
	if text.action != "" {
		w.field("Action", text.action, "")
	}
	if text.command != "" {
		if text.command == doctorReinstall && sharedReinstall {
			w.field("Command", "Reinstall (see Recovery)", "36")
		} else {
			w.literal("Command", text.command, "1;36")
		}
	}
}

func (w *doctorTextWriter) details(r DoctorReport, findings []doctorFinding) {
	w.section("FULL DETAILS")
	if r.OwnershipPath != "" {
		w.literal("Ownership", r.OwnershipPath, "")
	}
	if r.ReleaseID != "" {
		w.field("Release ID", r.ReleaseID, "")
	}
	if r.RepoRoot != nil {
		w.literal("Checkout", *r.RepoRoot, "")
	}
	if r.Toolchain != nil {
		w.field("Provider", strings.TrimSpace(r.Toolchain.Provider+" "+r.Toolchain.ProviderVersion), "")
	}
	for _, severity := range doctorSeverities {
		for _, finding := range findings {
			if finding.Severity != severity.code {
				continue
			}
			fmt.Fprintln(w)
			title := strings.Join(append([]string{finding.Check}, finding.harnesses...), " / ")
			if finding.tool != "" {
				title += " / " + finding.tool
			}
			w.findingTitle(severity, title)
			w.literal("Detail", finding.Detail, "")
			if finding.evidence != "" {
				w.literal("Evidence", finding.evidence, "")
			}
			if finding.lane != "" {
				w.field("Lane", finding.lane, "")
			}
		}
	}
}

// WriteText renders existing static evidence. Layout measures plain values before adding ANSI.
func (r DoctorReport) WriteText(out io.Writer, options DoctorTextOptions) error {
	if options.Width <= 0 {
		options.Width = 80
	}
	w := doctorTextWriter{DoctorTextOptions: options}
	title, version := "ENGENTIC / DOCTOR", doctorText(r.BinaryVersion)
	if version != "" {
		version = "v" + version
	}
	versionWidth := uniseg.StringWidth(version)
	if gap := w.Width - len(title) - versionWidth; gap > 0 && version != "" {
		title = w.style("1", title) + strings.Repeat(" ", gap) + w.style("2", version)
	} else {
		title = w.style("1", title)
	}
	fmt.Fprintln(&w, title)
	w.rule()

	var bySection [len(doctorSections)][len(doctorSeverities)]int
	var totals [len(doctorSeverities)]int
	var noHooks []string
	ownershipFailed := false
	findings := r.findings()
	for _, finding := range findings {
		section := doctorCheckSection(finding.Check)
		if finding.tool != "" || finding.Check == "toolchain-phase" || finding.Check == "toolchain" {
			section = doctorTools
		}
		for i, severity := range doctorSeverities {
			if severity.code == finding.Severity {
				totals[i]++
				bySection[section][i]++
			}
		}
		ownershipFailed = ownershipFailed || finding.Check == "ownership-manifest" && finding.Severity == "FAIL"
		if finding.Check == "safety-hook" && finding.Severity == "INFO" {
			noHooks = append(noHooks, finding.harnesses...)
		}
	}
	w.summary(totals, r.Status)
	w.diagnostics(bySection, ownershipFailed)

	grouped := groupDoctorFindings(findings)
	reinstalls, hasCommand := 0, false
	for _, finding := range grouped {
		hasCommand = hasCommand || finding.text.command != ""
		if finding.text.command == doctorReinstall {
			reinstalls++
		}
	}
	scope := options.ScopeFlags
	for i, severity := range doctorSeverities {
		if severity.heading == "" || totals[i] == 0 {
			continue
		}
		w.section(severity.heading)
		if hasCommand && len(scope) > 0 {
			w.wrap("", 0, "Keep "+strings.Join(scope, ", ")+" when running installer recovery commands.", "2")
			scope = nil
		}
		for _, finding := range grouped {
			if finding.Severity == severity.code {
				fmt.Fprintln(&w)
				w.finding(severity, finding, reinstalls > 1)
			}
		}
	}
	if reinstalls > 1 {
		w.section("RECOVERY")
		w.literal("Reinstall", doctorReinstall, "1;36")
	}

	w.section("COVERAGE")
	info := w.marker(doctorSeverities[4]) + " "
	if len(noHooks) > 0 {
		w.wrap(info, 2, "No safety hook: "+strings.Join(noHooks, ", "), "")
	}
	for _, finding := range findings {
		if finding.Severity == "INFO" && (finding.Check != "safety-hook" || len(finding.harnesses) == 0) {
			w.wrap(info, 2, finding.Detail, "")
		}
	}
	w.wrap(info, 2, "Static checks. Runtime availability is unverified.", "2")
	if options.Verbose {
		w.details(r, findings)
	}
	fmt.Fprintln(&w)
	w.rule()
	if len(options.ScopeFlags) > 0 {
		if !options.Verbose {
			w.field("Details", "Add --verbose to this invocation.", "")
		}
		w.field("JSON", "Use --json with the same scope.", "")
	} else {
		if !options.Verbose {
			w.literal("Details", "engentic doctor --verbose", "36")
		}
		w.literal("JSON", "engentic doctor --json", "36")
	}
	_, err := io.WriteString(out, w.String())
	return err
}

func doctorText(value string) string {
	return strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return ' '
		}
		return r
	}, value)
}

func (w *doctorTextWriter) wrap(prefix string, indent int, value, color string) {
	value = doctorText(value)
	limit := w.Width - indent
	fmt.Fprint(w, prefix)
	for !w.Unwrapped && limit > 0 {
		cut := doctorWrapCut(value, limit)
		if cut == 0 || cut == len(value) {
			break
		}
		fmt.Fprintln(w, w.style(color, value[:cut]))
		fmt.Fprint(w, strings.Repeat(" ", indent))
		value = value[cut:]
	}
	fmt.Fprintln(w, w.style(color, value))
}

// doctorWrapCut counts cells before styling and never splits a grapheme.
func doctorWrapCut(value string, limit int) int {
	graphemes := uniseg.NewGraphemes(value)
	cells, space, slash := 0, 0, 0
	for graphemes.Next() {
		start, end := graphemes.Positions()
		cells += graphemes.Width()
		if cells > limit {
			if space > 0 {
				return space
			}
			if slash > 0 {
				return slash
			}
			return start
		}
		switch graphemes.Str() {
		case " ":
			if start > 0 && value[start-1] != ' ' && (end == len(value) || value[end] != ' ') {
				space = end
			}
		case "/", "\\":
			if cells >= limit/2 {
				slash = end
			}
		}
	}
	return len(value)
}
