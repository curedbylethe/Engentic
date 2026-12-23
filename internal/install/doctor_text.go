package install

import (
	"fmt"
	"io"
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
func (r DoctorReport) WriteText(w io.Writer, width int) error {
	if width <= 0 {
		width = 80
	}
	var out strings.Builder
	line := func(indent, value string) {
		writeDoctorLine(&out, width, indent, value)
	}
	title := "Engentic doctor"
	if r.BinaryVersion != "" {
		title += " " + r.BinaryVersion
	}
	line("", title+" | "+strings.ToUpper(r.Status))
	line("", "Static checks only. Runtime availability is unverified.")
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
		fmt.Fprintf(tw, "%s\t%s\n", section, status)
	}
	_ = tw.Flush() // strings.Builder writes cannot fail.
	for _, row := range strings.Split(strings.TrimSuffix(table.String(), "\n"), "\n") {
		// Keep the table's column padding when the row fits.
		if len(row) <= width {
			fmt.Fprintln(&out, row)
		} else {
			line("", row)
		}
	}

	if len(notes) > 0 {
		out.WriteByte('\n')
		for _, note := range notes {
			line("", note.severity+" "+note.detail)
		}
	}
	if len(attention) > 0 {
		out.WriteByte('\n')
		line("", "Attention")
		for _, problem := range attention {
			line("", problem.severity+" "+problem.component)
			line("  ", problem.detail)
			if problem.evidence != "" {
				line("  ", "Config: "+problem.evidence)
			}
		}
	}

	_, err := io.WriteString(w, out.String())
	return err
}

func writeDoctorLine(out *strings.Builder, width int, indent, value string) {
	// Strip terminal control characters from paths and diagnostic details.
	value = strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return ' '
		}
		return r
	}, value)
	if width <= len(indent) {
		indent = ""
	}
	limit := width - len(indent)
	column := 0
	for _, word := range strings.Fields(value) {
		chars := []rune(word)
		if column > 0 && column+1+len(chars) > limit {
			out.WriteByte('\n')
			column = 0
		}
		if column > 0 {
			out.WriteByte(' ')
			column++
		} else {
			out.WriteString(indent)
		}
		for len(chars) > limit-column {
			out.WriteString(string(chars[:limit-column]))
			out.WriteByte('\n')
			out.WriteString(indent)
			chars = chars[limit-column:]
			column = 0
		}
		out.WriteString(string(chars))
		column += len(chars)
	}
	out.WriteByte('\n')
}
