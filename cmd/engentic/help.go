package main

import (
	"flag"
	"fmt"
	"io"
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
func printFlagDefaults(w io.Writer, fs *flag.FlagSet) {
	tw := tabwriter.NewWriter(w, 0, 8, 2, ' ', 0)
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
		if def == "" {
			fmt.Fprintf(tw, "%s\t%s\n", cleanCell(flagCell), cleanCell(usage))
		} else {
			fmt.Fprintf(tw, "%s\t%s\t%s\n", cleanCell(flagCell), cleanCell(usage), cleanCell(def))
		}
	})
	_ = tw.Flush()
}
