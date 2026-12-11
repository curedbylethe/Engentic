// Package tabtext provides the shared plain aligned-table rendering
// for human-readable CLI output: one cell sanitizer and one
// text/tabwriter configuration, so every table site aligns cells the
// same way. Output stays plain ASCII with no color codes.
package tabtext

import (
	"io"
	"text/tabwriter"
)

// Cell replaces tabwriter structure bytes in a cell value with spaces,
// and the tabwriter escape byte 0xff with '?': tabwriter passes text after
// an 0xff through unaligned, whatever the flags. Byte-wise, not
// strings.Map: Map would replace other invalid UTF-8 bytes with U+FFFD,
// mangling values that came from filenames.
func Cell(s string) string {
	b := []byte(s)
	for i, c := range b {
		switch c {
		case '\t', '\v', '\n', '\f', '\r':
			b[i] = ' '
		case tabwriter.Escape:
			b[i] = '?'
		}
	}
	return string(b)
}

// NewWriter returns the shared aligned-table writer: minimum width 0,
// tab width 8, padding 2, space padding, no flags.
func NewWriter(w io.Writer) *tabwriter.Writer {
	return tabwriter.NewWriter(w, 0, 8, 2, ' ', 0)
}
