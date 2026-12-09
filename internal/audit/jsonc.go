package audit

import (
	"bytes"
	"errors"
)

// stripJSONC removes comments and trailing commas outside strings.
func stripJSONC(input []byte) ([]byte, error) {
	noComments := make([]byte, 0, len(input))
	var quoted jsonString
	for i := 0; i < len(input); i++ {
		value := input[i]
		if !quoted.consume(value) && value == '/' && i+1 < len(input) {
			switch input[i+1] {
			case '/':
				lineEnd := bytes.IndexByte(input[i+2:], '\n')
				if lineEnd < 0 {
					i = len(input)
				} else {
					i += lineEnd + 1
				}
				continue
			case '*':
				commentEnd := bytes.Index(input[i+2:], []byte("*/"))
				if commentEnd < 0 {
					return nil, errors.New("unclosed block comment in JSONC")
				}
				i += commentEnd + 3
				continue
			}
		}
		noComments = append(noComments, value)
	}

	output := noComments[:0]
	quoted = jsonString{}
	for i, value := range noComments {
		if !quoted.consume(value) && value == ',' {
			suffix := bytes.TrimLeft(noComments[i+1:], " \t\r\n")
			if len(suffix) > 0 && (suffix[0] == '}' || suffix[0] == ']') {
				continue
			}
		}
		output = append(output, value)
	}
	return output, nil
}

type jsonString struct {
	open    bool
	escaped bool
}

func (s *jsonString) consume(value byte) bool {
	if s.escaped {
		s.escaped = false
		return true
	}
	switch value {
	case '"':
		s.open = !s.open
		return true
	case '\\':
		s.escaped = s.open
	}
	return s.open
}
