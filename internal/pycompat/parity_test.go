package pycompat

import (
	"bytes"
	"encoding/json"
	"os"
	"regexp"
	"slices"
	"strconv"
	"testing"
	"unicode/utf8"
)

type fixtures struct {
	JSON  [][2]string
	Lines []struct {
		Source string
		Want   []string
	}
}

func loadFixtures(t testing.TB) fixtures {
	t.Helper()
	data, err := os.ReadFile("testdata/parity.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases fixtures
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	return cases
}

func TestCanonicalJSON(t *testing.T) {
	for index, test := range loadFixtures(t).JSON {
		t.Run(strconv.Itoa(index), func(t *testing.T) {
			got, err := CanonicalJSON([]byte(test[0]))
			if err != nil || string(got) != test[1] {
				t.Fatalf("canonical JSON = %q, %v; want %q", got, err, test[1])
			}
		})
	}
}

func TestCanonicalJSONRejectsInvalidInput(t *testing.T) {
	for _, input := range []string{"", "{} []", "[1,]", "01", "NaN", "1e400", "{\"x\":\"\xff\"}"} {
		if got, err := CanonicalJSON([]byte(input)); err == nil {
			t.Errorf("canonical JSON for %q = %q; want error", input, got)
		}
	}
}

func TestSplitLines(t *testing.T) {
	for _, test := range loadFixtures(t).Lines {
		got, err := SplitLines(test.Source)
		if err != nil || !slices.Equal(got, test.Want) {
			t.Errorf("split lines for %q = %q, %v; want %q", test.Source, got, err, test.Want)
		}
	}
	if got, err := SplitLines("valid\n\xff"); err == nil {
		t.Errorf("split lines for invalid UTF-8 = %q; want error", got)
	}
}

func FuzzCanonicalJSON(f *testing.F) {
	for _, test := range loadFixtures(f).JSON {
		f.Add(test[0])
	}
	f.Fuzz(func(t *testing.T, input string) {
		got, err := CanonicalJSON([]byte(input))
		if err != nil {
			return
		}
		if !json.Valid(got) || bytes.IndexFunc(got, func(r rune) bool { return r > 127 }) >= 0 {
			t.Fatalf("invalid ASCII JSON output %q", got)
		}
		again, err := CanonicalJSON(got)
		if err != nil || !bytes.Equal(again, got) {
			t.Fatalf("canonical JSON changed from %q to %q, %v", got, again, err)
		}
	})
}

func FuzzSplitLines(f *testing.F) {
	for _, test := range loadFixtures(f).Lines {
		f.Add(test.Source)
	}
	boundaries := regexp.MustCompile("\r\n|[\n\v\f\r\x1c-\x1e\u0085\u2028\u2029]")
	f.Fuzz(func(t *testing.T, input string) {
		lines, err := SplitLines(input)
		if !utf8.ValidString(input) {
			if err == nil {
				t.Fatalf("split lines accepted invalid UTF-8 %q", input)
			}
			return
		}

		var want []string
		start := 0
		for _, match := range boundaries.FindAllStringIndex(input, -1) {
			want = append(want, input[start:match[1]])
			start = match[1]
		}
		if start < len(input) {
			want = append(want, input[start:])
		}
		if err != nil || !slices.Equal(lines, want) {
			t.Fatalf("split lines for %q = %q, %v; want %q", input, lines, err, want)
		}
	})
}
