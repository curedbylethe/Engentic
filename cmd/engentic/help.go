package main

import (
	"flag"
	"fmt"
	"io"

	"github.com/curedbylethe/Engentic/internal/tabtext"
)

// printFlagDefaults renders flags with a double-dash prefix for CLI parity.
func printFlagDefaults(w io.Writer, fs *flag.FlagSet) {
	tw := tabtext.NewWriter(w)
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
			fmt.Fprintf(tw, "%s\t%s\n", tabtext.Cell(flagCell), tabtext.Cell(usage))
		} else {
			fmt.Fprintf(tw, "%s\t%s\t%s\n", tabtext.Cell(flagCell), tabtext.Cell(usage), tabtext.Cell(def))
		}
	})
	_ = tw.Flush()
}
