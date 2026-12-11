package main

import (
	"flag"
	"strings"
	"testing"
)

func TestPrintFlagDefaultsAligned(t *testing.T) {
	fs := flag.NewFlagSet("test", flag.ContinueOnError)
	fs.String("root", "", "repository root")
	fs.String("name", "demo", "display name")
	fs.Bool("apply", false, "apply changes")
	fs.Bool("verbose", true, "verbose output")
	fs.String("home", "/x", "")
	fs.String("note", "", "first line\nsecond line")

	var out strings.Builder
	printFlagDefaults(&out, fs)

	want := `  FLAG           USAGE                   DEFAULT
  --apply        apply changes
  --home string                          (default "/x")
  --name string  display name            (default "demo")
  --note string  first line second line
  --root string  repository root
  --verbose      verbose output          (default true)
`
	if out.String() != want {
		t.Fatalf("flag defaults =\n%s\nwant:\n%s", out.String(), want)
	}
}
