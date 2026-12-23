package install

import (
	"fmt"
	"io"
	"slices"
	"strconv"
	"strings"
	"unicode"

	"github.com/curedbylethe/Engentic/internal/tabtext"
)

const (
	doctorRelease = iota
	doctorRules
	doctorHarnesses
	doctorHooks
	doctorTools
)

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

// WriteText renders existing static evidence. A zero width uses the plain-text default.
func (r DoctorReport) WriteText(w io.Writer, width int, scopeFlags []string) error {
	if width <= 0 {
		width = 80
	}
	var out strings.Builder
	title := "Engentic doctor"
	if r.BinaryVersion != "" {
		title += " " + r.BinaryVersion
	}
	fmt.Fprintln(&out, doctorText(title)+" | "+doctorText(strings.ToUpper(r.Status)))
	fmt.Fprintln(&out, "Static checks only. Runtime availability is unverified.")
	out.WriteByte('\n')

	sections := [...]string{
		"Installation and release", "Managed rules and skills", "Harness configuration", "Safety hooks", "Optional toolchain",
	}
	counts := [len(sections)]map[string]int{}
	type finding struct {
		severity, component, detail, evidence string
	}
	var notes, attention []finding
	add := func(section int, check DoctorCheck, component, evidence string) {
		if counts[section] == nil {
			counts[section] = map[string]int{}
		}
		counts[section][check.Severity]++
		entry := finding{check.Severity, component, check.Detail, evidence}
		switch check.Severity {
		case "PASS":
		case "INFO":
			notes = append(notes, entry)
		default:
			attention = append(attention, entry)
		}
	}
	ownershipFailed := false
	for _, check := range r.Checks {
		component := strings.ReplaceAll(check.Check, "-", " ")
		add(doctorCheckSection(check.Check), check, component, "")
		ownershipFailed = ownershipFailed || check.Check == "ownership-manifest" && check.Severity == "FAIL"
	}
	if r.Toolchain != nil {
		for _, check := range r.Toolchain.Checks {
			component := check.Harness
			if check.Tool != "" {
				component += " / " + check.Tool
			} else {
				component += " / " + strings.ReplaceAll(check.Check, "-", " ")
			}
			add(doctorTools, check.DoctorCheck, component, check.Evidence)
		}
	}

	var table strings.Builder
	tw := tabtext.NewWriter(&table)
	summaries := [len(sections)]string{}
	for i, section := range sections {
		var summary []string
		for _, severity := range []string{"FAIL", "WARN", "UNVERIFIED", "PASS", "INFO"} {
			if count := counts[i][severity]; count > 0 {
				summary = append(summary, strconv.Itoa(count)+" "+severity)
			}
		}
		status := strings.Join(summary, ", ")
		if status == "" {
			switch {
			case ownershipFailed:
				status = "Not checked"
			case i == doctorTools:
				status = "OPTIONAL (no integration expected in scope)"
			default:
				status = "No findings reported"
			}
		}
		summaries[i] = status
		fmt.Fprintf(tw, "%s\t%s\n", section, status)
	}
	_ = tw.Flush() // strings.Builder writes cannot fail.
	rows := strings.Split(table.String(), "\n")
	if slices.ContainsFunc(rows, func(row string) bool { return len(row) > width }) {
		for i, section := range sections {
			fmt.Fprintln(&out, section)
			fmt.Fprintln(&out, "  "+summaries[i])
		}
	} else {
		out.WriteString(table.String())
	}

	if len(notes) > 0 {
		out.WriteByte('\n')
		for _, note := range notes {
			fmt.Fprintln(&out, note.severity+" "+doctorText(note.detail))
		}
	}
	if len(attention) > 0 {
		out.WriteByte('\n')
		fmt.Fprintln(&out, "Attention")
		if len(scopeFlags) > 0 {
			fmt.Fprintf(&out, "Keep %s when running installer recovery commands.\n\n", strings.Join(scopeFlags, ", "))
		}
		for _, problem := range attention {
			fmt.Fprintln(&out, doctorText(problem.severity+" "+problem.component))
			fmt.Fprintln(&out, "  "+doctorText(problem.detail))
			if problem.evidence != "" {
				fmt.Fprintln(&out, "  Evidence: "+doctorText(problem.evidence))
			}
		}
	}

	_, err := io.WriteString(w, out.String())
	return err
}

func doctorText(value string) string {
	// Let the terminal soft-wrap evidence to preserve literal paths and recovery commands.
	return strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return ' '
		}
		return r
	}, value)
}
