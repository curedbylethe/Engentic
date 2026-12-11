package main

import (
	"flag"
	"fmt"
	"io"
	"strings"
	"text/tabwriter"
)

// cleanCell replaces tabwriter structure bytes in a cell value with
// spaces. Byte-wise, not strings.Map: Map would replace invalid UTF-8
// bytes with U+FFFD, mangling values that came from filenames.
func cleanCell(s string) string {
	b := []byte(s)
	for i, c := range b {
		switch c {
		case '\t', '\v', '\n', '\f', '\r':
			b[i] = ' '
		}
	}
	return string(b)
}

// printFlagDefaults renders flags with a double-dash prefix for CLI parity.
// Every row writes all three cells, because tabwriter aligns a column only
// across consecutive rows that have it; padding left by an empty last cell
// is trimmed afterwards.
func printFlagDefaults(w io.Writer, fs *flag.FlagSet) {
	var out strings.Builder
	tw := tabwriter.NewWriter(&out, 0, 8, 2, ' ', 0)
	fmt.Fprintln(tw, "  FLAG\tUSAGE\tDEFAULT")
	fs.VisitAll(func(f *flag.Flag) {
		name, usage := flag.UnquoteUsage(f)
		flagCell := "  --" + f.Name
		if len(name) > 0 {
			flagCell += " " + name
		}
		def := ""
		if f.DefValue != "" && f.DefValue != "false" && f.DefValue != "0" {
			if name == "string" {
				def = fmt.Sprintf("(default %q)", f.DefValue)
			} else {
				def = fmt.Sprintf("(default %s)", f.DefValue)
			}
		}
		fmt.Fprintf(tw, "%s\t%s\t%s\n", cleanCell(flagCell), cleanCell(usage), cleanCell(def))
	})
	_ = tw.Flush() // strings.Builder writes cannot fail
	for _, line := range strings.SplitAfter(out.String(), "\n") {
		if line != "" {
			fmt.Fprintln(w, strings.TrimRight(line, " \n"))
		}
	}
}
