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
	// Invalid UTF-8 bytes pass through unchanged (byte-wise, no U+FFFD).
	in := string([]byte{0xff, '\t', 0xfe})
	want := string([]byte{0xff, ' ', 0xfe})
	if got := Cell(in); got != want {
		t.Errorf("Cell(invalid UTF-8) = %q, want %q", got, want)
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
