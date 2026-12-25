package workflow

import (
	"fmt"
	"html"
	"net/url"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
)

const recordCSS = `
:root{color-scheme:light dark}
@media(prefers-color-scheme:dark){
 :root[data-theme=neutral]{--bg:#181818;--surface:#262626;--fg:#f4f4f0;--accent:#ffa5a5}
 :root[data-theme=aporia]{--bg:#191b1a;--surface:#292c2a;--fg:#ede4d3;--accent:#ffa9aa}
}
*{box-sizing:border-box}
body{margin:0 auto;padding:1rem;max-width:48rem;background:var(--bg);color:var(--fg);font:1rem/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
h1,h2,h3,h4,h5,h6{line-height:1.25}
a{color:var(--accent)}
:focus-visible{outline:2px solid currentColor;outline-offset:3px}
.notice,details,pre{background:var(--surface);padding:.75rem}
details{margin:.65rem 0}
summary{cursor:pointer;font-weight:600}
pre{white-space:pre-wrap}
code{font-family:ui-monospace,monospace}
ul,ol{padding-inline-start:1.4rem}
li ul,li ol{padding-inline-start:min(1em,3vw)}
.table-scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse}
th,td{min-width:6rem;border:1px solid currentColor;padding:.25rem;text-align:start;vertical-align:top}
blockquote{border-inline-start:2px solid currentColor;padding-inline-start:.75rem;margin-inline:0}
@media print{
 :root{color-scheme:light}
 body,a{color:#000;background:#fff}
 details,pre,.notice{background:#fff}
 details::details-content{content-visibility:visible}
 summary{display:block}
 .table-scroll{overflow:visible}
 table{table-layout:fixed}
 th,td{min-width:0}
}
`

const recordLinkSyntax = `\[([^]\n]+)\]\(((?:[^()\n]|\([^()\n]*\))*)\)`

var recordLinkPattern = regexp.MustCompile(recordLinkSyntax)
var recordHeader = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9 -]*:[ \t]+\S`)
var recordHeaderStart = regexp.MustCompile(`^(?:Repo-ID|Repo|Issue|PR|Branch|Lane|Source|Stage status|Research|Gaps|Open questions):`)
var recordDecisionField = regexp.MustCompile(`^(?:Task|Decision|Rejected|Evidence|Supersedes):`)
var recordList = regexp.MustCompile(`^([ \t]*)([-+*]|[0-9]+[.)])[ \t]+(.*)$`)
var recordStageState = regexp.MustCompile(`(?i)\b(pending|in progress|complete|blocked)\b`)

func recordIntro(text string) (title, paragraph string) {
	lines := strings.Split(text, "\n")
	for i, line := range lines {
		if heading, ok := strings.CutPrefix(strings.TrimSpace(line), "# "); ok {
			title, lines = heading, lines[i+1:]
			break
		}
	}
	for _, line := range lines {
		if scope, ok := strings.CutPrefix(line, "Assumed scope:"); ok {
			return title, recordParagraph([]string{strings.TrimSpace(scope)})
		}
	}
	return title, recordParagraph(lines)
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
		if key, _, ok := strings.Cut(line, ":"); ok && len(parts) == 0 &&
			slices.Contains([]string{"Repo", "Repo-ID", "Issue", "PR", "Branch", "Lane", "Source", "Stage status", "Research", "Files", "Acceptance"}, key) {
			continue
		}
		parts = append(parts, line)
	}
	summary := strings.Join(parts, " ")
	if words := strings.Fields(summary); len(words) > 200 {
		summary = strings.Join(words[:200], " ") + " …"
	}
	return summary
}

var recordFileToken = regexp.MustCompile(`[\pL\pN_./-]+`)
var recordResearchHeader = regexp.MustCompile(`(?m)^Research:[ \t]*([^\s]+)`)

func (r *engineeringRecord) prepare(shared bool) {
	r.facts = r.recordedFacts()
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
		r.facts = removeReferences(r.facts)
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
	r.facts = r.privacy.clean("Recorded facts", r.facts)
	r.changedFiles = r.privacy.clean("Files changed since review", r.changedFiles)
}

func (r *engineeringRecord) recordedFacts() string {
	var out strings.Builder
	review := r.status.Review
	if review != nil && review.Latest != nil &&
		slices.ContainsFunc(r.docs, func(doc recordDocument) bool { return doc.name == *review.Latest }) {
		count := func(label string, value *int) {
			if value == nil {
				fmt.Fprintf(&out, "- %s: unknown\n", label)
			} else {
				fmt.Fprintf(&out, "- %s: %d\n", label, *value)
			}
		}
		if review.CommitsSince != nil && *review.CommitsSince > 0 {
			fmt.Fprintf(&out, "- Review evidence is outdated by %d commit(s).\n", *review.CommitsSince)
		}
		count("Blocking findings at the reviewed commit", review.Blocking)
		count("Unmet criteria at the reviewed commit", review.CriteriaNotMet)
		count("Recorded fixes", review.RecordedFixes)
		out.WriteString("- Confirmation of recorded fixes: requires applicable review evidence.\n")
		if review.ChangedFiles == nil {
			out.WriteString("- Files changed since review: unknown\n")
		} else {
			fmt.Fprintf(&out, "- Files changed since review: %d\n", len(review.ChangedFiles))
			r.privacy.tracked = make(map[string]bool, len(review.ChangedFiles))
			var changed strings.Builder
			for _, path := range review.ChangedFiles {
				r.privacy.tracked[path] = true
				fmt.Fprintf(&changed, "- Changed after review: %s\n", path)
			}
			r.changedFiles = changed.String()
		}
	}
	task := r.status.Task
	if task.Lane == "plan" {
		index := ""
		for _, doc := range r.docs {
			if doc.path == filepath.Join(task.Path, "README.md") {
				index = doc.text
				break
			}
		}
		for _, doc := range r.docs {
			if !planStageFilename.MatchString(doc.name) {
				continue
			}
			state := "unknown"
			if index != "" && !slices.Contains(strings.Split(index, "\n"), "Stage status: tracked") {
				state = "untracked"
			} else if index != "" {
				for line := range strings.SplitSeq(index, "\n") {
					_, suffix, contains := strings.Cut(line, doc.name)
					if !contains {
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
					if task.BranchMatches != nil && !*task.BranchMatches ||
						review != nil && review.CommitsSince != nil && *review.CommitsSince > 0 {
						state = "outdated (recorded complete)"
					} else {
						state = "recorded complete"
					}
				case "pending", "in progress", "blocked":
					state = "recorded " + state
				default:
					state = "unknown"
				}
			}
			fmt.Fprintf(&out, "- %s: %s\n", doc.name, state)
		}
	}
	return out.String()
}

func (r *engineeringRecord) render(colors, theme string) string {
	var out strings.Builder
	escape := html.EscapeString
	fmt.Fprintf(&out, `<!doctype html>
<html lang="en" data-theme="%s">
<head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>%s</title><style>%s%s</style></head>
<body><main><h1>%s</h1>
`, theme, escape(r.title), colors, recordCSS, escape(r.title))
	if r.pr != "" {
		fmt.Fprintf(&out, "<p>Pull request %s</p>\n", escape(r.pr))
	}
	if review := r.status.Review; review != nil && review.Latest != nil &&
		slices.ContainsFunc(r.docs, func(doc recordDocument) bool { return filepath.Base(doc.path) == *review.Latest }) {
		fmt.Fprintf(&out, "<p>Reviewed commit <code>%s</code></p>\n", escape(*review.Head))
	}
	fmt.Fprintf(&out, "<p class=\"notice\">%s %d files left out. %s A record does not prove that the work is correct.</p>\n",
		recordPrivateNotice, len(r.excluded), recordReadNotice)
	links := make(map[string]string)
	for i, doc := range r.docs {
		links[doc.path] = fmt.Sprintf("document-%d", i+1)
	}
	main := metadataPath(r.status.Task.Path, r.status.Task.Lane)
	if strings.TrimSpace(r.summary) != "" {
		out.WriteString("<h2>Written by the author</h2>\n")
		recordMarkdown(&out, r.summary, main, links)
	}
	if r.facts != "" {
		out.WriteString("<h2>From recorded files</h2>\n")
		recordMarkdown(&out, r.facts, main, links)
		if r.changedFiles != "" {
			out.WriteString("<details><summary>Files changed since review</summary>\n")
			recordMarkdown(&out, r.changedFiles, main, links)
			out.WriteString("</details>\n")
		}
	}
	for _, doc := range r.docs {
		if doc.group == "Current decisions" {
			out.WriteString("<h2 id=\"" + links[doc.path] + "\">Current decisions</h2>\n")
			recordMarkdown(&out, doc.text, doc.path, links)
		}
	}
	hasResearch := false
	for _, doc := range r.docs {
		if doc.group != "Research" {
			continue
		}
		if !hasResearch {
			out.WriteString("<h2>Research overview</h2>\n")
			hasResearch = true
		}
		fmt.Fprintf(&out, "<p><a href=\"#%s\">%s</a></p>\n", links[doc.path], escape(doc.name))
		for line := range strings.SplitSeq(doc.text, "\n") {
			if strings.HasPrefix(line, "# ") {
				break
			}
			if strings.HasPrefix(line, "Question:") || strings.HasPrefix(line, "Status:") {
				recordMarkdown(&out, line, doc.path, links)
			}
		}
		if _, rest, ok := strings.Cut(doc.text, "\n# Decision\n"); ok {
			decision := recordParagraph(strings.Split(strings.TrimSpace(rest), "\n"))
			recordMarkdown(&out, decision, doc.path, links)
		}
	}
	for _, group := range []string{"Research", "Plan", "Reviews"} {
		hasGroup := false
		for _, doc := range r.docs {
			if doc.group != group {
				continue
			}
			if !hasGroup {
				fmt.Fprintf(&out, "<h2>%s source documents</h2>\n", group)
				hasGroup = true
			}
			fmt.Fprintf(&out, "<details><summary>%s</summary><div id=\"%s\">\n", escape(doc.name), links[doc.path])
			recordMarkdown(&out, doc.text, doc.path, links)
			out.WriteString("</div></details>\n")
		}
	}
	out.WriteString("</main></body></html>\n")
	return out.String()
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
