package pycompat

import (
	"fmt"
	"strings"
	"unicode"
)

// PythonSpace reports whether r is whitespace in Python.
func PythonSpace(r rune) bool {
	return unicode.IsSpace(r) || '\x1c' <= r && r <= '\x1f'
}

// PythonTrim strips leading and trailing Python whitespace.
func PythonTrim(text string) string {
	return strings.TrimFunc(text, PythonSpace)
}

// NormalizeNewlines converts CRLF and CR to LF, as Python text-mode reads do.
func NormalizeNewlines(text string) string {
	return strings.ReplaceAll(strings.ReplaceAll(text, "\r\n", "\n"), "\r", "\n")
}

// Repr returns Python's string representation, including quotes.
func Repr(text string) string {
	quote := '\''
	if strings.ContainsRune(text, quote) && !strings.ContainsRune(text, '"') {
		quote = '"'
	}
	var out strings.Builder
	out.WriteRune(quote)
	for _, r := range text {
		switch {
		case r == quote || r == '\\':
			out.WriteRune('\\')
			out.WriteRune(r)
		case r == '\n':
			out.WriteString(`\n`)
		case r == '\r':
			out.WriteString(`\r`)
		case r == '\t':
			out.WriteString(`\t`)
		case unicode.IsPrint(r):
			out.WriteRune(r)
		case r <= 0xff:
			fmt.Fprintf(&out, `\x%02x`, r)
		case r <= 0xffff:
			fmt.Fprintf(&out, `\u%04x`, r)
		default:
			fmt.Fprintf(&out, `\U%08x`, r)
		}
	}
	out.WriteRune(quote)
	return out.String()
}
