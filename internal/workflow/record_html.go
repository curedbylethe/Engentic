package workflow

import (
	"fmt"
	"net/url"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
)

const recordCSS = `
:root{color-scheme:light dark;--rule:color-mix(in srgb,var(--fg) 26%,transparent)}
@media(prefers-color-scheme:dark){
 :root[data-theme=neutral]{--bg:#181818;--surface:#262626;--fg:#f4f4f0;--muted:#aaa9a1;--border:#777d76;--accent:#ffa5a5}
 :root[data-theme=aporia]{--bg:#191B1A;--surface:#252826;--fg:#EDE4D3;--muted:#A9A394;--border:#777D76;--accent:#EDE4D3}
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:1rem/1.6 var(--font-body);overflow-wrap:anywhere}
main{max-width:46rem;margin:auto;padding:clamp(1rem,4vw,3rem);counter-reset:sections}
header,.meta-line{margin-block-end:1.5rem}
.eyebrow,.meta-line,nav,.label,dt{font:.8rem/1.6 var(--font-mono);color:var(--muted)}
.eyebrow,.label{text-transform:uppercase;letter-spacing:.08em}
h1,h2{font-family:var(--font-disp)}
h1{font-size:clamp(1.6rem,5vw,2.4rem);line-height:1.1;text-wrap:balance;margin:.5rem 0 1rem}
h1::after{content:"";display:block;width:40px;height:2px;margin-top:1rem;background:var(--accent)}
h2{font-size:1.2rem;border-top:1px solid var(--rule);padding-top:.75rem;margin-top:2rem}
section h2::before{counter-increment:sections;content:counter(sections,decimal-leading-zero) " ";font:.8rem var(--font-mono);color:var(--muted)}
h3,h4,h5,h6{font-family:var(--font-body);font-weight:bold;line-height:1.25}
a{color:inherit;text-decoration:underline;text-underline-offset:.14em}
nav ol{padding-inline-start:1.6rem}
:focus-visible{outline:2px solid var(--fg);outline-offset:3px}
.notice{border:1px solid var(--accent);padding:.65rem;color:var(--fg)}
.warn{border-inline-start:2px solid var(--accent);padding-inline-start:.75rem}
details{border-top:1px solid var(--rule)}
summary{cursor:pointer;padding:.5rem 0;font-weight:600}
summary:hover{text-decoration:underline}
details>div{border-inline-start:1px solid var(--rule);padding-inline-start:1rem;margin-bottom:1rem}
code{font-family:var(--font-mono)}
pre{background:var(--surface);padding:.75rem;white-space:pre-wrap}
.meta{display:grid;grid-template-columns:1fr;gap:0 .8rem}
.meta dd{min-width:0;margin:0 0 .4rem}
.meta dd>:first-child{margin-top:0}
@media(min-width:40rem){.meta{grid-template-columns:max-content 1fr}}
ul,ol{padding-inline-start:1.4rem}
.table-scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse}
th,td{min-width:7rem;border-bottom:1px solid var(--rule);padding:.35rem;text-align:start;vertical-align:top}
th{font-size:.875rem}
th[align=left],td[align=left]{text-align:left}
th[align=center],td[align=center]{text-align:center}
th[align=right],td[align=right]{text-align:right}
blockquote{border-inline-start:2px solid var(--rule);padding-inline-start:.75rem;margin-inline:0}
@media print{
 :root,:root[data-theme]{color-scheme:light;--bg:#fff;--fg:#191b1a;--muted:#524f48;--surface:#f4f1eb;--accent:#191b1a}
 main{max-width:none;padding:0}
 nav{display:none}
 h1,h2,h3,h4,h5,h6{break-after:avoid}
 details::details-content{content-visibility:visible}
 summary{display:block}
 .table-scroll{overflow:visible}
 table{table-layout:fixed}
 th,td{min-width:0}
}
`

const recordLinkSyntax = `\[([^]\n]+)\]\(((?:[^()\n]|\([^()\n]*\))*)\)`

var recordLinkPattern = regexp.MustCompile(recordLinkSyntax)
var recordHeader = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9 _-]*:[ \t]+\S`)
var recordDecisionField = regexp.MustCompile(`^(?:Task|Decision|Rejected|Evidence|Supersedes):`)
var recordList = regexp.MustCompile(`^([ \t]*)([-+*]|[0-9]+[.)])[ \t]+(.*)$`)
var recordStageState = regexp.MustCompile(`(?i)\b(pending|in progress|complete|blocked)\b`)

// recordHeaderBlock identifies document metadata, with or without YAML delimiters.
func recordHeaderBlock(lines []string) (start, end, after int) {
	start = 0
	if len(lines) > 0 && strings.HasPrefix(lines[0], "# ") {
		start++
	}
	for start < len(lines) && strings.TrimSpace(lines[start]) == "" {
		start++
	}
	if start == len(lines) {
		return 0, 0, 0
	}
	if lines[start] == "---" {
		for end := start + 1; end < len(lines); end++ {
			if lines[end] == "---" {
				if end > start+1 && recordHeader.MatchString(lines[start+1]) {
					return start + 1, end, end + 1
				}
				break
			}
		}
		return 0, 0, 0
	}
	end = start
	for end < len(lines) && recordHeader.MatchString(lines[end]) {
		end++
	}
	if end-start >= 2 {
		return start, end, end
	}
	return 0, 0, 0
}

func recordIntro(text string) (title, paragraph string) {
	lines := strings.Split(strings.TrimSpace(text), "\n")
	start, end, after := recordHeaderBlock(lines)
	fields := recordFields(lines[start:end], recordHeader)
	for i, line := range lines {
		if i >= start && i < after {
			continue
		}
		if heading, ok := strings.CutPrefix(strings.TrimSpace(line), "# "); ok {
			title = heading
			after = max(after, i+1)
			break
		}
	}
	for _, key := range []string{"Assumed scope", "Goal"} {
		for _, field := range fields {
			if strings.EqualFold(field.key, key) {
				return title, strings.TrimSpace(field.value)
			}
		}
	}
	// Older plans put Goal on its own after the header block.
	for i, line := range lines[after:] {
		if strings.TrimSpace(line) == "" {
			continue
		}
		if value, ok := strings.CutPrefix(line, "Goal:"); ok {
			return title, recordParagraph(append([]string{value}, lines[after+i+1:]...))
		}
		break
	}
	return title, recordParagraph(lines[after:])
}

func recordParagraph(lines []string) string {
	var parts []string
	for _, line := range lines {
		line = strings.TrimSpace(line)
		if line == "" && len(parts) != 0 {
			break
		}
		if line == "" || strings.HasPrefix(line, "#") || strings.HasPrefix(line, "|") ||
			strings.HasPrefix(line, "---") || recordList.MatchString(line) {
			continue
		}
		parts = append(parts, line)
	}
	return strings.Join(parts, " ")
}

var recordFileToken = regexp.MustCompile(`[\pL\pN_./-]+`)
var recordResearchHeader = regexp.MustCompile(`(?im)^Research:[ \t]+([^\s]+)`)

func (r *engineeringRecord) prepare(shared bool) {
	r.collectRecordFacts()
	if shared {
		omitted := map[string]bool{}
		for _, file := range r.excluded {
			omitted[file.name] = true
		}
		removeReferences := func(text string) string {
			text = recordResearchHeader.ReplaceAllStringFunc(text, func(header string) string {
				slug := recordResearchHeader.FindStringSubmatch(header)[1]
				if omitted["RESEARCH/"+slug+".md"] {
					return "Research: [file left out]"
				}
				return header
			})
			text = recordLinkPattern.ReplaceAllStringFunc(text, func(link string) string {
				target := recordLinkPattern.FindStringSubmatch(link)[2]
				url, err := url.Parse(decodeRecordValue(target))
				if err == nil && url.Scheme == "" && url.Host == "" &&
					(omitted[filepath.Base(url.Path)] || omitted[strings.TrimPrefix(url.Path, "../")]) {
					return "[file left out]"
				}
				return link
			})
			return recordFileToken.ReplaceAllStringFunc(text, func(token string) string {
				name := strings.TrimRight(token, ".")
				base := filepath.Base(name)
				if base != "BRANCH" && (strings.ContainsAny(base, ".-") && omitted[base] ||
					strings.Contains(base, "-") && (omitted[base+".md"] || omitted["RESEARCH/"+base+".md"]) ||
					strings.Contains(name, "/") && omitted[strings.TrimPrefix(name, "../")+".md"]) {
					return "[file left out]" + token[len(name):]
				}
				return token
			})
		}
		for i := range r.docs {
			r.docs[i].text = removeReferences(r.docs[i].text)
		}
		r.title, r.summary, r.pr = removeReferences(r.title), removeReferences(r.summary), removeReferences(r.pr)
		r.changedFiles = removeReferences(r.changedFiles)
	}

	explain := func(line string) {
		for _, at := range recordIdentifiers(line) {
			r.privacy.explained[line[at[0]:at[1]]] = true
		}
	}
	for _, doc := range r.docs {
		explain(doc.name)
		if planStageFilename.MatchString(doc.name) {
			explain("STAGE-" + planStageFilename.FindStringSubmatch(doc.name)[1])
		}
		for line := range strings.SplitSeq(doc.text, "\n") {
			line = strings.TrimSpace(line)
			if strings.HasPrefix(line, "#") {
				// Only the leading label names the heading.
				fields := strings.Fields(strings.TrimLeft(line, "# "))
				if len(fields) > 0 {
					explain(strings.Trim(fields[0], "`*:.,()[]"))
				}
			}
			if strings.HasPrefix(line, "|") {
				cells := recordCells(line)
				if len(cells) > 0 {
					explain(strings.TrimSpace(cells[0]))
				}
			}
		}
	}
	for i := range r.docs {
		doc := &r.docs[i]
		doc.text = r.privacy.clean(doc.name, doc.text)
		doc.name = r.privacy.clean(doc.name, doc.name)
	}
	main := filepath.Base(metadataPath(r.status.Task.Path, r.status.Task.Lane))
	r.title = r.privacy.clean(main, r.title)
	summarySource := main
	if r.summaryFile != "" {
		summarySource = r.summaryFile
	}
	r.summary = r.privacy.clean(summarySource, r.summary)
	r.pr = r.privacy.clean(main, r.pr)
	r.issue = r.privacy.clean(main, r.issue)
	r.repository = r.privacy.clean(main, r.repository)
	if r.privacy.clean(main, r.prURL) != r.prURL {
		r.prURL = ""
	}
	if r.privacy.clean(main, r.issueURL) != r.issueURL {
		r.issueURL = ""
	}
	r.changedFiles = r.privacy.clean("Files changed since review", r.changedFiles)
}

func (r *engineeringRecord) collectRecordFacts() {
	review := r.status.Review
	if r.latestRecordDoc() != nil && len(review.ChangedFiles) != 0 {
		r.privacy.tracked = make(map[string]bool, len(review.ChangedFiles))
		var changed strings.Builder
		for _, path := range review.ChangedFiles {
			r.privacy.tracked[path] = true
			fmt.Fprintf(&changed, "- Changed after review: %s\n", path)
		}
		r.changedFiles = changed.String()
	}
	index := ""
	for _, doc := range r.docs {
		if doc.path == filepath.Join(r.status.Task.Path, "README.md") {
			index = doc.text
			break
		}
	}
	r.stageStates = make(map[string]string)
	tracked := slices.Contains(strings.Split(index, "\n"), "Stage status: tracked")
	for _, doc := range r.docs {
		name := filepath.Base(doc.path)
		if doc.group != "Plan" || !planStageFilename.MatchString(name) {
			continue
		}
		state := "unknown"
		if index != "" && !tracked {
			state = "untracked"
		} else if tracked {
			for line := range strings.SplitSeq(index, "\n") {
				_, suffix, found := strings.Cut(line, strings.TrimSuffix(name, ".md"))
				if !found {
					continue
				}
				cells := recordCells(line)
				if len(cells) > 1 {
					state = strings.ToLower(strings.Trim(strings.TrimSpace(cells[1]), "`*"))
				} else if match := recordStageState.FindString(suffix); match != "" {
					state = strings.ToLower(match)
				}
			}
			switch state {
			case "complete":
				state = "recorded complete"
				if (r.status.Task.BranchMatches != nil && !r.sameBranch()) ||
					(review != nil && review.CommitsSince != nil && *review.CommitsSince > 0) {
					state = "outdated (recorded complete)"
				}
			case "pending", "in progress", "blocked":
				state = "recorded " + state
			default:
				state = "unknown"
			}
		}
		r.stageStates[name] = state
	}
}

func recordLink(source, target string, links map[string]string) string {
	target = strings.TrimSpace(target)
	parsed, err := url.Parse(target)
	if err != nil {
		return ""
	}
	if (parsed.Scheme == "https" || parsed.Scheme == "http") && parsed.Host != "" && parsed.User == nil {
		return target
	}
	if parsed.Scheme == "" && parsed.Host == "" && !filepath.IsAbs(filepath.FromSlash(parsed.Path)) {
		path := source
		if parsed.Path != "" {
			path = filepath.Join(filepath.Dir(source), filepath.FromSlash(parsed.Path))
		}
		if anchor := links[path]; anchor != "" {
			return "#" + anchor
		}
	}
	return ""
}

func recordFence(line string) string {
	return statusFence.FindString(line)
}

func recordCells(line string) []string {
	line = strings.Trim(strings.TrimSpace(line), "|")
	var cells []string
	start, code := 0, 0
	for i := 0; i < len(line); i++ {
		char := line[i]
		switch {
		case char == '`':
			width := len(line[i:]) - len(strings.TrimLeft(line[i:], "`"))
			if code == 0 {
				code = width
			} else if code == width {
				code = 0
			}
			i += width - 1
		case char == '|' && code == 0 && (i == 0 || line[i-1] != '\\'):
			cells = append(cells, strings.TrimSpace(line[start:i]))
			start = i + 1
		}
	}
	return append(cells, strings.TrimSpace(line[start:]))
}
