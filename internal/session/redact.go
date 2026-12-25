package session

import (
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"
)

// Python's Unicode whitespace includes four control characters outside White_Space.
const space = `[\t-\r\x1c-\x1f\x85\p{Z}]`
const nonSpace = `\t-\r\x1c-\x1f\x85\p{Z}`

type redaction struct {
	pattern     *regexp.Regexp
	replacement string
	start, end  bool
	// Python can shorten a greedy match when its longest endpoint is not a word boundary.
	backtrack bool
	// An email candidate shares its domain with every shorter local part before the same @.
	skipOnInvalidEnd bool
}

var redactions = []redaction{
	{regexp.MustCompile(`-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|\z)`), "<REDACTED_PEM_KEY>", false, false, false, false},
	{regexp.MustCompile(`(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}`), "<REDACTED_GH_TOKEN>", true, true, false, false},
	{regexp.MustCompile(`xox[baprs]-[A-Za-z0-9-]{10,}`), "<REDACTED_SLACK_TOKEN>", true, true, false, false},
	{regexp.MustCompile(`AIza[A-Za-z0-9_-]{35}`), "<REDACTED_GOOGLE_KEY>", true, true, false, false},
	{regexp.MustCompile(`npm_[A-Za-z0-9]{36}`), "<REDACTED_NPM_TOKEN>", true, true, false, false},
	{regexp.MustCompile(`(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}`), "<REDACTED_STRIPE_KEY>", true, true, false, false},
	{regexp.MustCompile(`glpat-[A-Za-z0-9_-]{20,}`), "<REDACTED_GITLAB_TOKEN>", true, true, false, false},
	{regexp.MustCompile(`AKIA[0-9A-Z]{16}`), "<REDACTED_AWS_KEY>", true, true, false, false},
	{regexp.MustCompile(`sk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}`), "<REDACTED_API_KEY>", true, true, true, false},
	{regexp.MustCompile(`(?i)(?:Bearer|Bas[iİı]c)` + space + `+[A-Za-zİı0-9._~+/=-]{12,}`), "<REDACTED_AUTH_HEADER>", true, false, false, false},
	{regexp.MustCompile(`eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}`), "<REDACTED_JWT>", true, true, true, false},
	{regexp.MustCompile(`(?i)([A-Z0-9_İı]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|AUTH)[A-Z0-9_İı]*["']?` + space + `*[=:]` + space + `*["']?)([^` + nonSpace + `"',;}{]{6,})(["']?)`), "${1}<REDACTED_SECRET>${3}", true, false, false, false},
	{regexp.MustCompile("```[\\s\\S]*?```"), "<REDACTED_CODE_BLOCK>", false, false, false, false},
	{regexp.MustCompile("/(?:Users|home)/[A-Za-z0-9._-]+(?:/[^" + nonSpace + "\"'`,;)]*)?"), "<REDACTED_HOME_PATH>", false, false, false, false},
	{regexp.MustCompile("(?:git@[A-Za-z0-9._-]+:|https?://[A-Za-z0-9._-]+/)[^" + nonSpace + "\"'`,;)]+\\.git(\\W|\\z)"), "<REDACTED_REPO_URL>${1}", false, false, false, false},
	{regexp.MustCompile(`https?://(?:github\.com|gitlab\.com)/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+`), "<REDACTED_REPO_URL>", false, false, false, false},
	{regexp.MustCompile(`[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}`), "<REDACTED_EMAIL>", true, true, true, true},
	{regexp.MustCompile(`(?:\p{Nd}{1,3}\.){3}\p{Nd}{1,3}`), "<REDACTED_IP>", true, true, false, false},
}

func isSpace(r rune) bool {
	return unicode.IsSpace(r) || (r >= 0x1c && r <= 0x1f)
}

func isWord(r rune) bool {
	return r == '_' || unicode.IsLetter(r) || unicode.IsNumber(r)
}

func wordBoundary(text string, offset int) bool {
	before, _ := utf8.DecodeLastRuneInString(text[:offset])
	after, _ := utf8.DecodeRuneInString(text[offset:])
	return isWord(before) != isWord(after)
}

// A non-ASCII neighbor can change word category between Unicode versions.
// Treat that edge as a boundary so an older Python match stays protected.
func redactionBoundary(text string, offset int, leading bool) bool {
	before, _ := utf8.DecodeLastRuneInString(text[:offset])
	after, _ := utf8.DecodeRuneInString(text[offset:])
	neighbor := after
	if leading {
		neighbor = before
	}
	leftWord, rightWord := isWord(before), isWord(after)
	return leftWord != rightWord || (leftWord && neighbor >= utf8.RuneSelf)
}

func (rule redaction) replace(text string) string {
	if !rule.start && !rule.end {
		return rule.pattern.ReplaceAllString(text, rule.replacement)
	}
	var cleaned strings.Builder
	written := 0
	rule.eachMatch(text, func(offset int, match []int) {
		cleaned.WriteString(text[written : offset+match[0]])
		cleaned.Write(rule.pattern.ExpandString(nil, rule.replacement, text[offset:], match))
		written = offset + match[1]
	})
	if written == 0 {
		return text
	}
	cleaned.WriteString(text[written:])
	return cleaned.String()
}

func (rule redaction) eachMatch(text string, visit func(int, []int)) {
	if !rule.start && !rule.end {
		for _, match := range rule.pattern.FindAllStringSubmatchIndex(text, -1) {
			visit(0, match)
		}
		return
	}
	for offset := 0; offset < len(text); {
		match := rule.pattern.FindStringSubmatchIndex(text[offset:])
		if match == nil {
			break
		}
		start, end := offset+match[0], offset+match[1]
		if rule.start && !redactionBoundary(text, start, true) {
			// Skip positions that cannot start a bounded match.
			offset = start
			for {
				_, size := utf8.DecodeRuneInString(text[offset:])
				offset += size
				if offset == len(text) || redactionBoundary(text, offset, true) {
					break
				}
			}
			continue
		}
		if rule.end && !redactionBoundary(text, end, false) && rule.backtrack {
			// Limit the next search to the longest remaining viable endpoint.
			for limit := end; limit > start; {
				_, size := utf8.DecodeLastRuneInString(text[:limit])
				limit -= size
				if !redactionBoundary(text, limit, false) {
					continue
				}
				shorter := rule.pattern.FindStringSubmatchIndex(text[offset:limit])
				if shorter == nil || offset+shorter[0] != start {
					break
				}
				match, end = shorter, offset+shorter[1]
				if redactionBoundary(text, end, false) {
					break
				}
				limit = end
			}
		}

		// The assignment rule's second group is the value. Preserve prior markers.
		alreadyRedacted := len(match) > 4 && strings.HasPrefix(text[offset+match[4]:offset+match[5]], "<REDACTED_")
		if (rule.end && !redactionBoundary(text, end, false)) || alreadyRedacted {
			if rule.skipOnInvalidEnd {
				offset = start + strings.IndexByte(text[start:end], '@') + 1
				continue
			}
			_, size := utf8.DecodeRuneInString(text[start:])
			offset = start + size
			continue
		}
		visit(offset, match)
		offset = end
	}
}

// RecordMatch points to a value found by a rule shared with session redaction.
type RecordMatch struct {
	Start, End int
	Rule       string
}

// RecordMatches preserves code and repository URLs for record-specific review.
func RecordMatches(text string) []RecordMatch {
	var found []RecordMatch
	for _, rule := range redactions {
		label := strings.TrimPrefix(rule.replacement, "<REDACTED_")
		label, _, _ = strings.Cut(label, ">")
		if label == "CODE_BLOCK" || label == "REPO_URL" {
			continue
		}
		rule.eachMatch(text, func(offset int, match []int) {
			if len(match) > 4 {
				found = append(found, RecordMatch{offset + match[4], offset + match[5], "SECRET"})
			} else {
				found = append(found, RecordMatch{offset + match[0], offset + match[1], label})
			}
		})
	}
	return found
}

func redact(text string, limit int) string {
	for _, rule := range redactions {
		text = rule.replace(text)
	}
	text = strings.Join(strings.FieldsFunc(text, isSpace), " ")
	count := 0
	for offset := range text {
		if count == limit-3 && utf8.RuneCountInString(text[offset:]) > 3 {
			return text[:offset] + "..."
		}
		count++
	}
	return text
}
