package audit

import (
	"bytes"
	"encoding/json"
	"testing"
)

func TestStripJSONC(t *testing.T) {
	input := []byte("{// leading comment\r\n" +
		`"url":"https://example.com/a//b/*literal*/", "escaped":"\"//", "items":[1,/* comment */],/* tail */}`)
	want := []byte("{\n" +
		`"url":"https://example.com/a//b/*literal*/", "escaped":"\"//", "items":[1]}`)
	got, err := stripJSONC(input)
	if err != nil || !bytes.Equal(got, want) {
		t.Fatalf("stripJSONC = %q, %v; want %q", got, err, want)
	}
	if _, err := stripJSONC([]byte(`{"a":1/* unclosed`)); err == nil {
		t.Fatal("expected an error for an unclosed block comment")
	}
}

func FuzzStripJSONC(f *testing.F) {
	f.Add([]byte(`https://example.com\\"/*literal*/,]`))
	f.Add([]byte(`{"a":1/* unclosed`))
	f.Add([]byte{})
	f.Fuzz(func(t *testing.T, input []byte) {
		stripped, err := stripJSONC(input)
		if err == nil && len(stripped) > len(input) {
			t.Fatal("stripJSONC grew input")
		}

		value, err := json.Marshal(string(input))
		if err != nil {
			t.Fatal(err)
		}
		want := append([]byte{'['}, value...)
		want = append(want, ']')
		withComments := append([]byte("/* outer */[// before string\n"), value...)
		withComments = append(withComments, ",/* trailing comment */]"...)
		got, err := stripJSONC(withComments)
		want = append([]byte("[\n"), want[1:]...)
		if err != nil || !bytes.Equal(got, want) || !json.Valid(got) {
			t.Fatalf("stripJSONC = %q, %v; want %q", got, err, want)
		}
	})
}
