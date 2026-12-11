package tabtext

import (
	"bytes"
	"strings"
	"testing"
	"text/tabwriter"
)

func TestCell(t *testing.T) {
	for _, tc := range []struct{ in, want string }{
		{"", ""},
		{"plain text", "plain text"},
		{"a\tb\nc\vd\fe\rf", "a b c d e f"},
	} {
		if got := Cell(tc.in); got != tc.want {
			t.Errorf("Cell(%q) = %q, want %q", tc.in, got, tc.want)
		}
	}
	// Invalid UTF-8 bytes pass through unchanged (byte-wise, no U+FFFD),
	// except 0xff, which tabwriter reads as its escape delimiter.
	in := string([]byte{0xfe, '\t', 0xc0, 0xff})
	want := string([]byte{0xfe, ' ', 0xc0, '?'})
	if got := Cell(in); got != want {
		t.Errorf("Cell(invalid UTF-8) = %q, want %q", got, want)
	}
}

func TestEscapeByteKeepsTableAligned(t *testing.T) {
	var buf bytes.Buffer
	w := NewWriter(&buf)
	for _, row := range [][2]string{{"a\xffb", "1"}, {"longer", "2"}} {
		if _, err := w.Write([]byte(Cell(row[0]) + "\t" + Cell(row[1]) + "\n")); err != nil {
			t.Fatal(err)
		}
	}
	if err := w.Flush(); err != nil {
		t.Fatal(err)
	}
	if want := "a?b     1\nlonger  2\n"; buf.String() != want {
		t.Errorf("table with 0xff cell = %q, want %q", buf.String(), want)
	}
}

func TestNewWriterMatchesSharedParameters(t *testing.T) {
	var gotBuf, wantBuf bytes.Buffer
	got := NewWriter(&gotBuf)
	for _, row := range [][2]string{{"A", "1"}, {"longer", "22"}} {
		if _, err := got.Write([]byte(row[0] + "\t" + row[1] + "\n")); err != nil {
			t.Fatal(err)
		}
	}
	if err := got.Flush(); err != nil {
		t.Fatal(err)
	}
	want := tabwriter.NewWriter(&wantBuf, 0, 8, 2, ' ', 0)
	for _, row := range [][2]string{{"A", "1"}, {"longer", "22"}} {
		if _, err := want.Write([]byte(row[0] + "\t" + row[1] + "\n")); err != nil {
			t.Fatal(err)
		}
	}
	if err := want.Flush(); err != nil {
		t.Fatal(err)
	}
	if gotBuf.String() != wantBuf.String() {
		t.Errorf("NewWriter output = %q, want %q", gotBuf.String(), wantBuf.String())
	}
	if !strings.Contains(gotBuf.String(), "longer  22\n") {
		t.Errorf("expected aligned rows, got %q", gotBuf.String())
	}
}
