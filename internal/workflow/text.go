package workflow

import (
	"fmt"
	"os"
	"unicode/utf8"

	"github.com/curedbylethe/agent-kit/internal/pycompat"
)

const pythonWhitespace = `\t-\r\x1c-\x20\x{85}\p{Z}`

func pythonSpace(r rune) bool { return pycompat.PythonSpace(r) }

func pythonTrim(text string) string { return pycompat.PythonTrim(text) }

func pythonRepr(text string) string { return pycompat.Repr(text) }

func readWorkflowText(name string) (string, error) {
	data, err := os.ReadFile(name)
	if err != nil {
		return "", err
	}
	if !utf8.Valid(data) {
		return "", fmt.Errorf("%s: invalid UTF-8 in text", name)
	}
	return pycompat.NormalizeNewlines(string(data)), nil
}
