package pycompat

import (
	"errors"
	"unicode/utf8"
)

// SplitLines splits UTF-8 text like Python's str.splitlines(keepends=True).
// Each returned line keeps its original bytes, including any line ending.
func SplitLines(text string) ([]string, error) {
	if !utf8.ValidString(text) {
		return nil, errors.New("invalid UTF-8 in text")
	}

	var lines []string
	start := 0
	for offset, r := range text {
		if offset < start {
			continue
		}
		switch r {
		case '\n', '\r', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029':
			end := offset + utf8.RuneLen(r)
			if r == '\r' && end < len(text) && text[end] == '\n' {
				end++
			}
			lines = append(lines, text[start:end])
			start = end
		}
	}
	if start < len(text) {
		lines = append(lines, text[start:])
	}
	return lines, nil
}
