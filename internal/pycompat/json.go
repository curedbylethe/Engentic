// Package pycompat provides byte-compatible equivalents of Python text helpers.
package pycompat

import (
	"bytes"
	"encoding/json"
	"errors"
	"math"
	"slices"
	"strconv"
	"strings"
	"unicode/utf16"
	"unicode/utf8"
)

// CanonicalJSON encodes a UTF-8 JSON value like Python's json.dumps with
// ensure_ascii=True, sort_keys=True, and separators=(",", ":"). It supports
// arbitrary-size integers, finite binary64 floats, and escaped lone surrogates.
// Duplicate object keys keep the last value, as in Python's json.loads.
func CanonicalJSON(input []byte) ([]byte, error) {
	if !utf8.Valid(input) {
		return nil, errors.New("invalid UTF-8 in JSON")
	}
	if !json.Valid(input) {
		return nil, errors.New("invalid JSON")
	}
	decoder := json.NewDecoder(bytes.NewReader(input))
	decoder.UseNumber()
	value, err := readJSON(input, decoder)
	if err != nil {
		return nil, err
	}
	return appendJSON(nil, value)
}

type rawJSONString []byte

type jsonMember struct {
	key   []rune
	value any
}

// Parse objects before rendering so sorting does not copy values through
// each ancestor of a nested object.
func readJSON(input []byte, decoder *json.Decoder) (any, error) {
	start := decoder.InputOffset()
	token, err := decoder.Token()
	if err != nil {
		return nil, err
	}
	switch token {
	case json.Delim('{'):
		var members []jsonMember
		for decoder.More() {
			start := decoder.InputOffset()
			if _, err := decoder.Token(); err != nil {
				return nil, err
			}
			key := stringRunes(input[start:decoder.InputOffset()])
			value, err := readJSON(input, decoder)
			if err != nil {
				return nil, err
			}
			members = append(members, jsonMember{key: key, value: value})
		}
		slices.SortStableFunc(members, func(a, b jsonMember) int {
			return slices.Compare(a.key, b.key)
		})
		_, err = decoder.Token()
		return members, err
	case json.Delim('['):
		var items []any
		for decoder.More() {
			value, err := readJSON(input, decoder)
			if err != nil {
				return nil, err
			}
			items = append(items, value)
		}
		_, err = decoder.Token()
		return items, err
	}
	if _, isString := token.(string); isString {
		return rawJSONString(input[start:decoder.InputOffset()]), nil
	}
	return token, nil
}

func appendJSON(output []byte, value any) ([]byte, error) {
	var err error
	switch value := value.(type) {
	case []jsonMember:
		start := len(output)
		output = append(output, '{')
		for index, member := range value {
			if index+1 < len(value) && slices.Equal(member.key, value[index+1].key) {
				continue
			}
			if len(output) > start+1 {
				output = append(output, ',')
			}
			output = appendJSONString(output, member.key)
			output = append(output, ':')
			output, err = appendJSON(output, member.value)
			if err != nil {
				return nil, err
			}
		}
		return append(output, '}'), nil
	case []any:
		output = append(output, '[')
		for index, item := range value {
			if index > 0 {
				output = append(output, ',')
			}
			output, err = appendJSON(output, item)
			if err != nil {
				return nil, err
			}
		}
		return append(output, ']'), nil
	case rawJSONString:
		return appendJSONString(output, stringRunes(value)), nil
	case json.Number:
		return appendNumber(output, string(value))
	case bool:
		return strconv.AppendBool(output, value), nil
	default:
		return append(output, "null"...), nil
	}
}

func appendNumber(output []byte, number string) ([]byte, error) {
	if !strings.ContainsAny(number, ".eE") {
		if number == "-0" {
			number = "0"
		}
		return append(output, number...), nil
	}

	value, err := strconv.ParseFloat(number, 64)
	if err != nil {
		return nil, errors.New("JSON float is outside the finite binary64 range")
	}
	absolute := math.Abs(value)
	if absolute != 0 && (absolute < 1e-4 || absolute >= 1e16) {
		return strconv.AppendFloat(output, value, 'e', -1, 64), nil
	}
	start := len(output)
	output = strconv.AppendFloat(output, value, 'f', -1, 64)
	if bytes.IndexByte(output[start:], '.') < 0 {
		output = append(output, ".0"...)
	}
	return output, nil
}

// stringRunes reads a validated raw token because Decoder.Token replaces lone
// surrogates with U+FFFD. The slice may start before a comma or colon.
func stringRunes(raw []byte) []rune {
	raw = bytes.TrimLeft(raw, " \t\r\n,:")
	raw = raw[1 : len(raw)-1]
	var runes []rune
	for len(raw) > 0 {
		if raw[0] != '\\' {
			r, size := utf8.DecodeRune(raw)
			runes = append(runes, r)
			raw = raw[size:]
			continue
		}
		escape := raw[1]
		raw = raw[2:]
		var decoded rune
		switch escape {
		case 'b':
			decoded = '\b'
		case 'f':
			decoded = '\f'
		case 'n':
			decoded = '\n'
		case 'r':
			decoded = '\r'
		case 't':
			decoded = '\t'
		case 'u':
			value, _ := strconv.ParseUint(string(raw[:4]), 16, 16)
			decoded = rune(value)
			raw = raw[4:]
			if decoded >= 0xd800 && decoded <= 0xdbff && bytes.HasPrefix(raw, []byte(`\u`)) {
				low, _ := strconv.ParseUint(string(raw[2:6]), 16, 16)
				if combined := utf16.DecodeRune(decoded, rune(low)); combined != utf8.RuneError {
					decoded = combined
					raw = raw[6:]
				}
			}
		default:
			decoded = rune(escape)
		}
		runes = append(runes, decoded)
	}
	return runes
}

func appendJSONString(output []byte, runes []rune) []byte {
	output = append(output, '"')
	for _, r := range runes {
		switch {
		case r == '"' || r == '\\':
			output = append(output, '\\', byte(r))
		case r == '\b':
			output = append(output, "\\b"...)
		case r == '\f':
			output = append(output, "\\f"...)
		case r == '\n':
			output = append(output, "\\n"...)
		case r == '\r':
			output = append(output, "\\r"...)
		case r == '\t':
			output = append(output, "\\t"...)
		case r >= 0x20 && r < 0x7f:
			output = append(output, byte(r))
		case r < 0x10000:
			output = appendUnicodeEscape(output, r)
		default:
			high, low := utf16.EncodeRune(r)
			output = appendUnicodeEscape(output, high)
			output = appendUnicodeEscape(output, low)
		}
	}
	return append(output, '"')
}

func appendUnicodeEscape(output []byte, r rune) []byte {
	const hex = "0123456789abcdef"
	return append(output, '\\', 'u', hex[r>>12], hex[r>>8&15], hex[r>>4&15], hex[r&15])
}
