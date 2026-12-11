package main

import (
	"flag"
	"fmt"
	"io"
	"strings"

	"github.com/curedbylethe/Engentic/internal/tabtext"
)

// printFlagDefaults renders flags with a double-dash prefix for CLI parity.
// Every row writes all three cells, because tabwriter aligns a column only
// across consecutive rows that have it; padding left by an empty last cell
// is trimmed afterwards.
func printFlagDefaults(w io.Writer, fs *flag.FlagSet) {
	var out strings.Builder
	tw := tabtext.NewWriter(&out)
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
		fmt.Fprintf(tw, "%s\t%s\t%s\n", tabtext.Cell(flagCell), tabtext.Cell(usage), tabtext.Cell(def))
	})
	_ = tw.Flush() // strings.Builder writes cannot fail
	for _, line := range strings.SplitAfter(out.String(), "\n") {
		if line != "" {
			fmt.Fprintln(w, strings.TrimRight(line, " \n"))
		}
	}
}
