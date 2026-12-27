package workflow

import (
	"crypto/sha256"
	"fmt"
	"html"
	"net/netip"
	"net/url"
	"regexp"
	"slices"
	"strings"

	"github.com/curedbylethe/Engentic/internal/session"
)

type recordMatch struct {
	start, end  int
	kind, value string
	always, key bool
}

type recordFinding struct {
	file  string
	line  int
	match recordMatch
}

type recordDecision struct {
	Category string `json:"category"`
	Action   string `json:"action"`
	Reason   string `json:"reason"`
}

type recordPrivacy struct {
	origin                                *forgeIdentity
	explained                             map[string]bool
	decisions                             map[string]recordDecision
	findings                              map[string]recordFinding
	order                                 []string
	preview, skipIdentifiers, renderedKey bool
	tracked                               map[string]bool
}

func (m recordMatch) id() string {
	return fmt.Sprintf("%s:%x", m.kind, sha256.Sum256([]byte(m.value)))
}

var recordHomeTemp = regexp.MustCompile(`(?i)(?:[A-Z]:[\\/](?:Users|Documents and Settings|Windows[\\/]Temp)[\\/]|/(?:private/)?(?:tmp|var/tmp|var/folders)/|/root/)[^\s<>"\x60',;)\]|}]+`)
var recordLocalPath = regexp.MustCompile(`(?:~[A-Za-z0-9._-]*/|\.opencode)[^~\s<>"\x60',;)\]|}]*`)
var recordIPv6 = regexp.MustCompile(`(?i)(?:[0-9a-f]{0,4}:){2,}[0-9a-f:.%_-]*`)
var recordRepoURL = regexp.MustCompile(`(?i)(?:https?://|ssh://|git@)[^\s<>"\x60',;)\]|}]+`)
var recordValueEnd = regexp.MustCompile(`[<>\x60|)\]]`)

func (p *recordPrivacy) matches(text string) []recordMatch {
	var matches []recordMatch
	add := func(start, end int, kind, value string, always, key bool) {
		if end > start {
			matches = append(matches, recordMatch{start, end, kind, value, always, key})
		}
	}
	for _, m := range session.RecordMatches(text) {
		value := text[m.Start:m.End]
		switch m.Rule {
		case "HOME_PATH", "SECRET":
			if suffix, redacted := strings.CutPrefix(value, "[redacted]"); redacted &&
				strings.Trim(suffix, ".!?`|)]}>") == "" {
				continue
			}
			if boundary := recordValueEnd.FindStringIndex(value); boundary != nil {
				value = value[:boundary[0]]
			}
			if m.Rule == "SECRET" && len(value) < 6 {
				continue
			}
		}
		switch m.Rule {
		case "SECRET":
			add(m.Start, m.Start+len(value), "assignment", value, false, false)
		case "HOME_PATH":
			add(m.Start, m.Start+len(value), "home-path", value, true, false)
		case "EMAIL":
			if !strings.EqualFold(value, "git@github.com") {
				add(m.Start, m.End, "email", value, false, false)
			}
		case "IP":
			add(m.Start, m.End, "ip-address", value, false, false)
		default:
			add(m.Start, m.End, strings.ToLower(strings.ReplaceAll(m.Rule, "_", "-")), value, true, true)
		}
	}
	for _, at := range recordHomeTemp.FindAllStringIndex(text, -1) {
		add(at[0], at[1], "local-path", text[at[0]:at[1]], true, false)
	}
	for _, at := range recordLocalPath.FindAllStringIndex(text, -1) {
		value := strings.TrimRight(text[at[0]:at[1]], ".!?")
		if strings.HasSuffix(value, "/") && !strings.Contains(strings.TrimSuffix(value, "/"), "/") &&
			strings.HasPrefix(value, "~") {
			continue
		}
		if at[1] < len(text) && text[at[1]] == '~' {
			value = strings.TrimSuffix(value, "/")
		}
		add(at[0], at[0]+len(value), "local-path-review", value, false, false)
	}
	for _, at := range recordIPv6.FindAllStringIndex(text, -1) {
		if isRecordIPv6(text[at[0]:at[1]]) {
			add(at[0], at[1], "ip-address", text[at[0]:at[1]], false, false)
		}
	}
	for _, at := range recordRepoURL.FindAllStringIndex(text, -1) {
		raw := strings.TrimRight(text[at[0]:at[1]], ".!?")
		if repo := p.repository(raw); repo != "" {
			add(at[0], at[0]+len(raw), "other-repository", repo, false, false)
		}
	}
	if !p.skipIdentifiers {
		offset := 0
		for line := range strings.SplitSeq(text, "\n") {
			label := strings.TrimPrefix(strings.TrimSpace(line), "- ")
			path, changed := strings.CutPrefix(label, "Changed after review: ")
			if !changed || !p.tracked[path] {
				for _, at := range recordIdentifiers(line) {
					token := line[at[0]:at[1]]
					if !p.explained[token] && !strings.Contains(token, "/") && token != ".opencode" {
						add(offset+at[0], offset+at[1], "internal-identifier", token, false, false)
					}
				}
			}
			offset += len(line) + 1
		}
	}
	slices.SortStableFunc(matches, compareRecordMatches)
	return matches
}

func compareRecordMatches(a, b recordMatch) int {
	if a.always != b.always {
		if a.always {
			return -1
		}
		return 1
	}
	if a.start != b.start {
		return a.start - b.start
	}
	return b.end - a.end
}

var recordIdentifierTail = regexp.MustCompile(`^[A-Za-z0-9._-]*`)

func recordIdentifiers(line string) [][]int {
	tokens := upstreamTokens(line)
	for _, token := range tokens {
		switch {
		case strings.HasPrefix(line[token[0]:], "STAGE-"):
			if token[1] < len(line) && line[token[1]] >= '0' && line[token[1]] <= '9' {
				token[1]++
			}
		case strings.HasPrefix(line[token[0]:], "REVIEW-"):
			token[1] += len(recordIdentifierTail.FindString(line[token[1]:]))
		}
	}
	return tokens
}

func (p *recordPrivacy) repository(raw string) string {
	address := raw
	if strings.HasPrefix(address, "git@") && !strings.Contains(address, "://") {
		address = "ssh://" + strings.Replace(address, ":", "/", 1)
	}
	u, err := url.Parse(address)
	if err != nil || u.Host == "" {
		return ""
	}
	host := strings.ToLower(u.Hostname())
	parts := strings.Split(strings.Trim(u.Path, "/"), "/")
	if len(parts) < 2 {
		return ""
	}
	// The host and the repository root identify one finding across its links.
	if host == "gitlab.com" {
		for i, part := range parts {
			if part == "-" {
				parts = parts[:i]
				break
			}
		}
	} else if host == "github.com" || (p.origin != nil && host == p.origin.host) {
		parts = parts[:2]
	} else if !strings.HasSuffix(u.Path, ".git") && u.Scheme != "ssh" {
		return ""
	}
	repo := host + "/" + strings.ToLower(strings.TrimSuffix(strings.Join(parts, "/"), ".git"))
	if p.origin != nil && repo == p.origin.host+"/"+strings.Join(p.origin.parts, "/") {
		return ""
	}
	return repo
}

func (p *recordPrivacy) note(file, text string, match recordMatch) string {
	id := match.id()
	if _, ok := p.findings[id]; !ok {
		p.findings[id] = recordFinding{file, 1 + strings.Count(text[:match.start], "\n"), match}
		p.order = append(p.order, id)
	}
	return id
}

func (p *recordPrivacy) clean(file, text string) string {
	matches := p.matches(text)
	if decoded, spans := recordDecodedSpans(text); spans != nil {
		for _, match := range p.matches(decoded) {
			start, end := spans[match.start][0], spans[match.end-1][1]
			if text[start:end] != decoded[match.start:match.end] {
				match.start, match.end = start, end
				matches = append(matches, match)
			}
		}
		slices.SortStableFunc(matches, compareRecordMatches)
	}
	var replacements []recordMatch
	for _, match := range matches {
		covered := slices.ContainsFunc(replacements, func(other recordMatch) bool {
			return other.start <= match.start && other.end >= match.end
		})
		if covered && !match.always {
			continue
		}
		id := p.note(file, text, match)
		replace := p.decisions[id].Action != "keep"
		if p.preview {
			replace = replace && match.kind == "assignment"
		}
		if !covered && (match.always || replace) {
			replacements = append(replacements, match)
		}
	}
	slices.SortFunc(replacements, func(a, b recordMatch) int { return a.start - b.start })
	var out strings.Builder
	end := 0
	for i, match := range replacements {
		if i == 0 || match.start >= end {
			out.WriteString(text[end:match.start])
			out.WriteString("[redacted]")
		}
		end = max(end, match.end)
	}
	out.WriteString(text[end:])
	return out.String()
}

func (p *recordPrivacy) unresolved() bool {
	for id, finding := range p.findings {
		if !finding.match.always && p.decisions[id].Action == "" {
			return true
		}
	}
	return false
}

// Only the generated markup has literal angle brackets. Scan decoded text
// nodes and every quoted attribute. Also join inline text to catch values
// split by formatting, without joining separate paragraphs or table cells.
var recordHTML = regexp.MustCompile(`(?s)<[^>]*>|[^<]+`)
var recordAttr = regexp.MustCompile(`"([^"]*)"|'([^']*)'`)

func (p *recordPrivacy) finalCheck(page string) bool {
	// The compiled header destination contains no task data.
	page = strings.Replace(page, recordBrandHeader, strings.Replace(recordBrandHeader, recordBrandURL, "", 1), 1)
	ok := true
	scan := func(text string) {
		text = decodeRecordValue(text)
		for _, match := range p.matches(text) {
			p.renderedKey = p.renderedKey || match.key
			if match.always || p.decisions[match.id()].Action != "keep" {
				p.note("Rendered record", text, match)
				ok = false
			}
		}
	}
	var text strings.Builder
	inStyle, afterBreak := false, false
	for _, part := range recordHTML.FindAllString(page, -1) {
		if part == "<style>" || part == "</style>" {
			inStyle = part == "<style>"
			continue
		}
		if inStyle {
			continue // the stylesheet is compiled in and contains no task data
		}
		if !strings.HasPrefix(part, "<") {
			if afterBreak {
				part = strings.TrimPrefix(part, "\n")
			}
			afterBreak = false
			text.WriteString(part)
			scan(part)
			continue
		}
		for _, attr := range recordAttr.FindAllStringSubmatch(part, -1) {
			scan(attr[1] + attr[2])
		}
		switch part {
		case "<br>", "<br />":
			afterBreak = true
		case "</dt>":
			text.WriteString(": ")
		case "<dd>":
		case "<code>", "</code>", "<strong>", "</strong>", "<em>", "</em>", "</a>":
		default:
			if !strings.HasPrefix(part, "<a ") {
				text.WriteByte('\n')
			}
		}
	}
	scan(text.String())
	return ok
}

func decodeRecordValue(text string) string {
	for {
		next := html.UnescapeString(text)
		// Decode valid escapes even if a separate percent sign is literal.
		next = recordPercent.ReplaceAllStringFunc(next, func(value string) string {
			decoded, _ := url.PathUnescape(value)
			return decoded
		})
		if len(next) >= len(text) {
			return next
		}
		text = next
	}
}

var recordPercent = regexp.MustCompile(`%[0-9a-fA-F]{2}`)

func isRecordIPv6(value string) bool {
	address, err := netip.ParseAddr(value)
	return err == nil && address.Is6()
}

// Keep the byte spans of decoded entities and URL escapes so a source finding
// can be replaced without decoding unrelated content.
var recordEncoding = regexp.MustCompile(`%[0-9a-fA-F]{2}|&(?:#[xX][0-9a-fA-F]+|#[0-9]+|[a-zA-Z][a-zA-Z0-9]+);`)

func recordDecodedSpans(text string) (string, [][2]int) {
	var spans [][2]int
	for {
		matches := recordEncoding.FindAllStringIndex(text, -1)
		if len(matches) == 0 {
			return text, spans
		}
		var decoded strings.Builder
		var next [][2]int
		appendSpan := func(value string, start, end int) {
			decoded.WriteString(value)
			if spans != nil {
				start, end = spans[start][0], spans[end-1][1]
			}
			for range len(value) {
				next = append(next, [2]int{start, end})
			}
		}
		end := 0
		for _, match := range matches {
			for i := end; i < match[0]; i++ {
				appendSpan(text[i:i+1], i, i+1)
			}
			value := decodeRecordValue(text[match[0]:match[1]])
			appendSpan(value, match[0], match[1])
			end = match[1]
		}
		for i := end; i < len(text); i++ {
			appendSpan(text[i:i+1], i, i+1)
		}
		if decoded.Len() >= len(text) {
			return text, spans
		}
		text, spans = decoded.String(), next
	}
}
