package install

import (
	"errors"
	"fmt"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/curedbylethe/Engentic/internal/pycompat"
)

const (
	ManagedStart = "<!-- engentic:managed-rules:start -->"
	ManagedEnd   = "<!-- engentic:managed-rules:end -->"
)

var ruleFileNames = []string{"core.md", "style.md", "tools.md"}

func pyIsSpace(r rune) bool {
	return unicode.IsSpace(r) || (r >= 0x1c && r <= 0x1f)
}

func pyTrimSpace(s string) string {
	return strings.TrimFunc(s, pyIsSpace)
}

// RenderManagedBlock wraps assembled rules in the engentic delimiters.
func RenderManagedBlock(assembledRules string) string {
	body := pyTrimSpace(assembledRules)
	return ManagedStart + "\n" + body + "\n" + ManagedEnd
}

func firstLineEnding(text string) string {
	for i := 0; i < len(text); i++ {
		if text[i] == '\r' {
			if i+1 < len(text) && text[i+1] == '\n' {
				return "\r\n"
			}
			return "\r"
		}
		if text[i] == '\n' {
			return "\n"
		}
	}
	return "\n"
}

// LocateManagedBlock returns byte offsets [start, end) of the managed block,
// excluding the closing marker's CRLF, CR or LF line ending.
func LocateManagedBlock(text string) (start, end int, found bool, err error) {
	startCount := strings.Count(text, ManagedStart)
	endCount := strings.Count(text, ManagedEnd)
	if startCount == 0 && endCount == 0 {
		return 0, 0, false, nil
	}
	if startCount != 1 || endCount != 1 {
		return 0, 0, false, fmt.Errorf(
			"Malformed or duplicate engentic delimiters (start=%d, end=%d)",
			startCount, endCount,
		)
	}

	if !utf8.ValidString(text) {
		return 0, 0, false, errors.New("invalid UTF-8 in text")
	}

	startOff, startLineEnd := markerLineBounds(text, ManagedStart)
	if trimMarkerPadding(text[startOff:startLineEnd]) != ManagedStart {
		return 0, 0, false, errors.New("Malformed engentic start delimiter: must occupy its own line")
	}
	endLineStart, endOff := markerLineBounds(text, ManagedEnd)
	if trimMarkerPadding(text[endLineStart:endOff]) != ManagedEnd {
		return 0, 0, false, errors.New("Malformed engentic end delimiter: must occupy its own line")
	}
	if endLineStart <= startOff {
		return 0, 0, false, errors.New("Malformed engentic delimiters: end delimiter precedes start delimiter")
	}
	return startOff, endOff, true, nil
}

// markerLineBounds requires a marker that occurs exactly once in text.
func markerLineBounds(text, marker string) (start, end int) {
	markerStart := strings.Index(text, marker)
	markerEnd := markerStart + len(marker)
	start = strings.LastIndexAny(text[:markerStart], "\r\n") + 1
	end = len(text)
	if lineBreak := strings.IndexAny(text[markerEnd:], "\r\n"); lineBreak >= 0 {
		end = markerEnd + lineBreak
	}
	return start, end
}

func trimMarkerPadding(line string) string {
	return strings.TrimFunc(line, func(r rune) bool {
		switch r {
		case '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029':
			// These legacy boundaries may be user bytes outside the old block.
			return false
		default:
			return pyIsSpace(r)
		}
	})
}

// MergeManagedBlock inserts or replaces only the delimited engentic block,
// preserving all surrounding bytes and line endings.
func MergeManagedBlock(existing *string, assembledRules string) (string, error) {
	block := RenderManagedBlock(assembledRules)
	if existing == nil || *existing == "" {
		return block + "\n", nil
	}
	text := *existing
	startOff, endOff, found, err := LocateManagedBlock(text)
	if err != nil {
		return "", err
	}
	scanStart, scanEnd := 0, len(text)
	if found {
		scanStart, scanEnd = startOff, endOff
	}
	lineEnding := firstLineEnding(text[scanStart:scanEnd])
	block = strings.ReplaceAll(block, "\n", lineEnding)
	if found {
		return text[:startOff] + block + text[endOff:], nil
	}

	var sep string
	switch {
	case strings.HasSuffix(text, lineEnding+lineEnding):
		sep = ""
	case strings.HasSuffix(text, lineEnding):
		sep = lineEnding
	default:
		sep = lineEnding + lineEnding
	}
	return text + sep + block + lineEnding, nil
}

// StripManagedBlock removes only the delimited engentic block, preserving user bytes outside it.
func StripManagedBlock(existing string) (string, bool, error) {
	startOff, endOff, found, err := LocateManagedBlock(existing)
	if err != nil {
		return "", false, err
	}
	if !found {
		return existing, false, nil
	}
	before := existing[:startOff]
	after := existing[endOff:]
	if strings.HasPrefix(after, "\r\n") {
		after = after[2:]
	} else if strings.HasPrefix(after, "\r") || strings.HasPrefix(after, "\n") {
		after = after[1:]
	}

	if after != "" || pyTrimSpace(before) == "" {
		return before + after, true, nil
	}

	prefix := strings.TrimRight(before, "\r\n")
	return prefix + firstLineEnding(before[len(prefix):]), true, nil
}

type diffOpKind byte

const (
	diffEqual  diffOpKind = ' '
	diffDelete diffOpKind = '-'
	diffInsert diffOpKind = '+'
)

type diffOp struct {
	kind diffOpKind
	line string
	aIdx int
	bIdx int
}

// myersDiff computes a shortest edit script between line slices a and b.
func myersDiff(a, b []string) []diffOp {
	n, m := len(a), len(b)
	maxD := n + m
	if maxD == 0 {
		return nil
	}
	offset := maxD
	v := make([]int, 2*maxD+1)
	var trace [][]int
	foundD := -1
	for d := 0; d <= maxD; d++ {
		snap := make([]int, len(v))
		copy(snap, v)
		trace = append(trace, snap)
		for k := -d; k <= d; k += 2 {
			var x int
			if k == -d || (k != d && v[k-1+offset] < v[k+1+offset]) {
				x = v[k+1+offset]
			} else {
				x = v[k-1+offset] + 1
			}
			y := x - k
			for x < n && y < m && a[x] == b[y] {
				x++
				y++
			}
			v[k+offset] = x
			if x >= n && y >= m {
				foundD = d
				break
			}
		}
		if foundD >= 0 {
			break
		}
	}

	var rev []diffOp
	x, y := n, m
	for d := foundD; d > 0; d-- {
		prev := trace[d]
		k := x - y
		var prevK int
		if k == -d || (k != d && prev[k-1+offset] < prev[k+1+offset]) {
			prevK = k + 1
		} else {
			prevK = k - 1
		}
		prevX := prev[prevK+offset]
		prevY := prevX - prevK
		for x > prevX && y > prevY {
			x--
			y--
			rev = append(rev, diffOp{kind: diffEqual, line: a[x], aIdx: x, bIdx: y})
		}
		if x == prevX {
			y--
			rev = append(rev, diffOp{kind: diffInsert, line: b[y], aIdx: x, bIdx: y})
		} else {
			x--
			rev = append(rev, diffOp{kind: diffDelete, line: a[x], aIdx: x, bIdx: y})
		}
	}
	for x > 0 && y > 0 {
		x--
		y--
		rev = append(rev, diffOp{kind: diffEqual, line: a[x], aIdx: x, bIdx: y})
	}
	for i, j := 0, len(rev)-1; i < j; i, j = i+1, j-1 {
		rev[i], rev[j] = rev[j], rev[i]
	}
	return rev
}

func formatUnifiedRange(start, stop int) string {
	length := stop - start
	beginning := start + 1
	if length == 0 {
		beginning--
	}
	if length == 1 {
		return fmt.Sprintf("%d", beginning)
	}
	return fmt.Sprintf("%d,%d", beginning, length)
}

// BuildUnifiedDiff formats a unified diff with 0 context lines by default
// (3 lines when fullDiff is true) so unrelated user lines stay hidden.
func BuildUnifiedDiff(targetName, before, after string, fullDiff bool) string {
	aLines, errA := pycompat.SplitLines(before)
	bLines, errB := pycompat.SplitLines(after)
	if errA != nil || errB != nil {
		return ""
	}
	ops := myersDiff(aLines, bLines)
	if len(ops) == 0 {
		return ""
	}

	context := 0
	if fullDiff {
		context = 3
	}

	type opRange struct{ lo, hi int }
	var changes []opRange
	for i := 0; i < len(ops); {
		if ops[i].kind == diffEqual {
			i++
			continue
		}
		start := i
		for i < len(ops) && ops[i].kind != diffEqual {
			i++
		}
		changes = append(changes, opRange{lo: start, hi: i})
	}
	if len(changes) == 0 {
		return ""
	}

	var groups []opRange
	for _, ch := range changes {
		lo := max(0, ch.lo-context)
		hi := min(len(ops), ch.hi+context)
		if len(groups) > 0 && lo <= groups[len(groups)-1].hi {
			groups[len(groups)-1].hi = max(groups[len(groups)-1].hi, hi)
		} else {
			groups = append(groups, opRange{lo: lo, hi: hi})
		}
	}

	var out strings.Builder
	fmt.Fprintf(&out, "--- a/%s\n+++ b/%s\n", targetName, targetName)
	for _, g := range groups {
		first := ops[g.lo]
		aStart, bStart := first.aIdx, first.bIdx
		aCount, bCount := 0, 0
		for _, op := range ops[g.lo:g.hi] {
			switch op.kind {
			case diffEqual:
				aCount++
				bCount++
			case diffDelete:
				aCount++
			case diffInsert:
				bCount++
			}
		}
		fmt.Fprintf(&out, "@@ -%s +%s @@\n",
			formatUnifiedRange(aStart, aStart+aCount),
			formatUnifiedRange(bStart, bStart+bCount),
		)
		for _, op := range ops[g.lo:g.hi] {
			out.WriteByte(byte(op.kind))
			out.WriteString(op.line)
		}
	}
	return out.String()
}
