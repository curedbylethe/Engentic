package workflow

import (
	"fmt"
	"html"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const recordCSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
const recordBrandURL = "https://github.com/curedbylethe/Engentic"
const recordBrandHeader = `<header><p class="eyebrow"><a href="` + recordBrandURL + `" rel="noreferrer">Engentic</a> / Engineering record</p>`
const recordUncheckedCoverage = "This is a private preview."
const recordCheckedCoverage = "The included text passed the automated privacy checks, which cannot find every private fact."

type recordSection struct {
	id, title, label, content string
}

func (r *engineeringRecord) render(colors, theme string) string {
	var out strings.Builder
	fmt.Fprintf(&out, `<!doctype html>
<html lang="en" data-theme="%s">
<head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="%s">
<meta name="referrer" content="no-referrer">
<title>%s · Engineering record</title><style>%s%s</style></head>
<body><main>
%s<h1>%s</h1>
`, theme, recordCSP, html.EscapeString(recordLabel(r.title)), colors, recordCSS,
		recordBrandHeader, html.EscapeString(recordLabel(r.title)))
	if line := r.headerLine(); line != "" {
		fmt.Fprintf(&out, "<p class=\"meta-line\">%s</p>\n", line)
	}
	out.WriteString(recordNotice + "</header>\n")

	links := make(map[string]string)
	for i, doc := range r.docs {
		links[doc.path] = fmt.Sprintf("document-%d", i+1)
		if doc.group == "Current decisions" {
			links[doc.path] = "decisions"
		}
	}
	var sections []recordSection
	add := func(id, title, label string, body *strings.Builder) {
		if body.Len() != 0 {
			sections = append(sections, recordSection{id, title, label, body.String()})
		}
	}
	main := metadataPath(r.status.Task.Path, r.status.Task.Lane)
	var body strings.Builder
	if strings.TrimSpace(r.summary) != "" {
		recordMarkdown(&body, r.summary, main, links)
		add("summary", "Summary", "Written by the author", &body)
		body.Reset()
	}
	r.renderReadiness(&body, main, links)
	add("readiness", "Review readiness", "From recorded files", &body)
	body.Reset()

	decisions, decisionDoc := r.pageDecisions()
	r.renderResearch(&body, links, decisions)
	add("research", "Research", "", &body)
	body.Reset()
	for _, decision := range decisions {
		startRecordDetails(&body, decision.anchor, decision.Title)
		recordMarkdown(&body, decision.Text, decisionDoc.path, links)
		var related []string
		for _, doc := range r.docs {
			if doc.group == "Research" && strings.Contains(decision.Text, doc.name) {
				related = append(related, recordAnchor(researchTitle(doc), "#overview-"+links[doc.path]))
			}
		}
		if len(related) > 0 {
			fmt.Fprintf(&body, "<p>Related research: %s</p>\n", strings.Join(related, " · "))
		}
		body.WriteString("</div></details>\n")
	}
	add("decisions", "Decisions", "", &body)
	body.Reset()

	r.renderReviews(&body, links)
	add("reviews", "Reviews", "", &body)
	body.Reset()

	for _, doc := range r.docs {
		if title := recordGapTitle(filepath.Base(doc.path)); doc.group == "Plan" && title != "" {
			renderRecordDocument(&body, title, doc, links, "")
		}
	}
	add("gaps", "Gaps and open questions", "", &body)
	body.Reset()

	for _, first := range []bool{true, false} {
		for _, doc := range r.docs {
			name := filepath.Base(doc.path)
			if doc.group == "Plan" && recordGapTitle(name) == "" &&
				(name == "README.md" || r.status.Task.Lane == "fastlane") == first {
				renderRecordDocument(&body, r.planLabel(doc), doc, links, r.stageStates[name])
			}
		}
	}
	add("plan", "Plan", "", &body)

	if len(sections) >= 4 {
		out.WriteString("<nav aria-label=\"Contents\"><ol>\n")
		for _, section := range sections {
			fmt.Fprintf(&out, "<li><a href=\"#%s\">%s</a></li>\n", section.id, section.title)
		}
		out.WriteString("</ol></nav>\n")
	}
	for _, section := range sections {
		fmt.Fprintf(&out, "<section aria-labelledby=\"%s\"><h2 id=\"%s\">%s</h2>\n", section.id, section.id, section.title)
		if section.label != "" {
			fmt.Fprintf(&out, "<p class=\"label\">%s</p>\n", section.label)
		}
		out.WriteString(section.content)
		out.WriteString("</section>\n")
	}
	fmt.Fprintf(&out, "<footer><h2>Record coverage</h2><p>%s included. %s left out during export. %s Recorded evidence does not prove that the implementation is correct.</p></footer>\n</main></body></html>\n",
		recordQuantity(len(r.docs), "source document is", "source documents are"),
		recordQuantity(len(r.excluded), "file was", "files were"), recordUncheckedCoverage)
	return out.String()
}

const recordNotice = "<p class=\"notice\">" + recordPrivateNotice + " " + recordReadNotice + "</p>\n"

func recordQuantity(n int, singular, plural string) string {
	word := plural
	if n == 1 {
		word = singular
	}
	return fmt.Sprintf("%d %s", n, word)
}

func (r *engineeringRecord) latestRecordDoc() *recordDocument {
	if review := r.status.Review; review != nil && review.Latest != nil {
		for i := range r.docs {
			if filepath.Base(r.docs[i].path) == *review.Latest {
				return &r.docs[i]
			}
		}
	}
	return nil
}

func (r *engineeringRecord) sameBranch() bool {
	match := r.status.Task.BranchMatches
	return match != nil && *match
}

func recordShort(head string) string { return head[:min(len(head), 7)] }

func recordDate(value string) string {
	if _, err := time.Parse(time.DateOnly, value); err != nil {
		return ""
	}
	return value
}

func recordAnchor(label, dest string) string {
	label = html.EscapeString(recordLabel(label))
	if dest == "" {
		return label
	}
	return fmt.Sprintf(`<a href="%s" rel="noreferrer">%s</a>`, html.EscapeString(dest), label)
}

func (r *engineeringRecord) headerLine() string {
	var fields []string
	if r.repository != "" {
		fields = append(fields, html.EscapeString(r.repository))
	}
	if r.pr != "" {
		fields = append(fields, recordAnchor(r.pr, r.prURL))
	}
	if r.issue != "" {
		fields = append(fields, recordAnchor("issue "+r.issue, r.issueURL))
	}
	if doc := r.latestRecordDoc(); doc != nil {
		review := r.status.Review
		reviewed := "Reviewed at <code>" + html.EscapeString(recordShort(*review.Head)) + "</code>"
		meta, _ := statusReviewFields(doc.text)
		if date := recordDate(meta["date"]); date != "" {
			reviewed += fmt.Sprintf(` on <time datetime="%s">%s</time>`, date, date)
		}
		fields = append(fields, reviewed)
		if r.sameBranch() && r.status.Checkout.Head != *review.Head {
			fields = append(fields, "Implementation at <code>"+html.EscapeString(recordShort(r.status.Checkout.Head))+"</code>")
		}
	}
	return strings.Join(fields, " · ")
}

var recordLabelCode = regexp.MustCompile("``([^`]|`[^`])+``|`[^`\n]+`")

func recordLabel(label string) string {
	return recordLabelCode.ReplaceAllStringFunc(label, func(code string) string {
		n := 1
		if strings.HasPrefix(code, "``") {
			n = 2
		}
		return code[n : len(code)-n]
	})
}

func startRecordDetails(out *strings.Builder, id, label string) {
	fmt.Fprintf(out, "<details><summary>%s</summary><div id=\"%s\">\n", html.EscapeString(recordLabel(label)), html.EscapeString(id))
}

func renderRecordDocument(out *strings.Builder, label string, doc recordDocument, links map[string]string, state string) {
	startRecordDetails(out, links[doc.path], label)
	fields := []recordField{{"File", doc.name}}
	if state != "" {
		fields = append(fields, recordField{"Stage status", state})
	}
	writeRecordFields(out, fields, renderRecordPlain(out))
	recordMarkdown(out, doc.text, doc.path, links)
	out.WriteString("</div></details>\n")
}

func renderRecordPlain(out *strings.Builder) func(string, bool) {
	return func(text string, _ bool) { out.WriteString(html.EscapeString(text)) }
}

func (r *engineeringRecord) renderReadiness(out *strings.Builder, main string, links map[string]string) {
	doc := r.latestRecordDoc()
	review := r.status.Review
	var neutral, warnings []string
	warn := func(message string) { warnings = append(warnings, message) }
	switch {
	case review == nil || review.Reports == 0:
		warn("No review is recorded.")
	case review.Latest == nil && review.Reports == 1:
		warn("The only review report does not apply to this checkout.")
	case review.Latest == nil:
		warn(fmt.Sprintf("None of the %d review reports applies to this checkout.", review.Reports))
	case doc == nil:
		warn("The latest applicable review is left out of this record.")
	default:
		neutral = append(neutral, recordQuantity(review.Reports, "review report", "review reports"))
	}
	if doc != nil {
		for _, item := range []struct {
			count                           *int
			singular, plural, zero, unknown string
		}{
			{review.Blocking, "blocking finding at the reviewed commit", "blocking findings at the reviewed commit", "no blocking findings at the reviewed commit", "blocking count not recorded"},
			{review.CriteriaNotMet, "criterion not met", "criteria not met", "", "unmet criteria count not recorded"},
			{review.RecordedFixes, "recorded fix awaits a later review", "recorded fixes await a later review", "", ""},
			{review.RecordedNotFixed, "finding recorded as not fixed", "findings recorded as not fixed", "", ""},
		} {
			switch {
			case item.count == nil && item.unknown != "":
				neutral = append(neutral, item.unknown)
			case item.count != nil && *item.count > 0:
				warn(recordQuantity(*item.count, item.singular, item.plural) + ".")
			case item.count != nil && item.zero != "":
				neutral = append(neutral, item.zero)
			}
		}
		if review.CommitsSince != nil && *review.CommitsSince > 0 {
			message := recordQuantity(*review.CommitsSince, "commit follows the latest applicable review", "commits follow the latest applicable review") + "."
			if !r.sameBranch() {
				message += " Later commits on this checkout can belong to other work."
			}
			warn(message)
		}
	}
	stages, complete, untracked := 0, 0, 0
	groups := map[string][]string{}
	for _, doc := range r.docs {
		if stage := planStageFilename.FindStringSubmatch(filepath.Base(doc.path)); stage != nil {
			stages++
			state := r.stageStates[filepath.Base(doc.path)]
			switch state {
			case "recorded complete":
				complete++
			case "untracked":
				untracked++
			default:
				groups[state] = append(groups[state], strconv.Itoa(stageNumber(stage[1])))
			}
		}
	}
	for _, state := range []string{"recorded pending", "recorded in progress", "recorded blocked", "unknown", "outdated (recorded complete)"} {
		numbers := groups[state]
		if len(numbers) == 0 {
			continue
		}
		label := "Stage "
		if len(numbers) > 1 {
			label = "Stages "
		}
		message := ": " + state + "."
		if state == "outdated (recorded complete)" {
			message = ": outdated completion evidence."
		}
		warn(label + strings.Join(numbers, ", ") + message)
	}
	switch len(warnings) {
	case 0:
	case 1:
		fmt.Fprintf(out, "<p class=\"warn\"><strong>Attention:</strong> %s</p>\n", html.EscapeString(warnings[0]))
	default:
		out.WriteString("<div class=\"warn\"><strong>Attention:</strong><ul>\n")
		for _, message := range warnings {
			fmt.Fprintf(out, "<li>%s</li>\n", html.EscapeString(message))
		}
		out.WriteString("</ul></div>\n")
	}
	if doc != nil && review.CommitsSince != nil && *review.CommitsSince > 0 {
		if review.ChangedFiles == nil {
			out.WriteString("<p>Files changed since review: unknown.</p>\n")
		} else if r.changedFiles != "" {
			fmt.Fprintf(out, "<details><summary>%s since review</summary><div>\n", recordQuantity(len(review.ChangedFiles), "file changed", "files changed"))
			recordMarkdown(out, r.changedFiles, main, links)
			out.WriteString("</div></details>\n")
		}
	}
	if untracked > 0 {
		neutral = append(neutral, recordQuantity(untracked, "untracked stage", "untracked stages"))
	}
	if stages > 0 && complete > 0 {
		neutral = append(neutral, fmt.Sprintf("%d of %d stages recorded complete", complete, stages))
	}
	if len(neutral) != 0 {
		fmt.Fprintf(out, "<p>%s.</p>\n", html.EscapeString(strings.Join(neutral, " · ")))
	}
	if doc != nil {
		out.WriteString("<details><summary>Commit IDs</summary><div>\n")
		fields := []recordField{{"Reviewed commit", *r.status.Review.Head}}
		if r.sameBranch() && r.status.Checkout.Head != *r.status.Review.Head {
			fields = append(fields, recordField{"Implementation commit", r.status.Checkout.Head})
		}
		writeRecordFields(out, fields, renderRecordPlain(out))
		out.WriteString("</div></details>\n")
	}
}

type pageDecision struct {
	Decision
	anchor string
}

func (r *engineeringRecord) pageDecisions() ([]pageDecision, recordDocument) {
	for _, doc := range r.docs {
		if doc.group == "Current decisions" {
			entries, _ := ParseDecisions(DecisionsHeader + "\n" + doc.text)
			decisions := make([]pageDecision, 0, len(entries))
			for _, entry := range entries {
				anchor := fmt.Sprintf("decision-%d", entry.ID)
				decisions = append(decisions, pageDecision{entry, anchor})
			}
			return decisions, doc
		}
	}
	return nil, recordDocument{}
}

func (r *engineeringRecord) renderResearch(out *strings.Builder, links map[string]string, decisions []pageDecision) {
	for _, doc := range r.docs {
		if doc.group != "Research" {
			continue
		}
		meta := make(map[string]string)
		lines := strings.Split(strings.TrimSpace(doc.text), "\n")
		start, end, _ := recordHeaderBlock(lines)
		for _, field := range recordFields(lines[start:end], recordHeader) {
			meta[field.key] = field.value
		}
		title := researchTitle(doc)
		fmt.Fprintf(out, "<h3 id=\"overview-%s\">%s</h3>\n", links[doc.path], html.EscapeString(recordLabel(title)))
		if status := meta["Status"]; status != "" && status != "current" {
			fmt.Fprintf(out, "<p class=\"label\">%s</p>\n", html.EscapeString(status))
		}
		if meta["Question"] != "" {
			out.WriteString("<p class=\"label\">Question</p>\n")
			recordMarkdown(out, meta["Question"], doc.path, links)
		}
		if _, rest, ok := strings.Cut(doc.text, "\n# Decision\n"); ok {
			out.WriteString("<p class=\"label\">Conclusion</p>\n")
			recordMarkdown(out, recordParagraph(strings.Split(strings.TrimSpace(rest), "\n")), doc.path, links)
		}
		renderRecordDocument(out, "Read the full report", doc, links, "")
		var related []string
		for _, decision := range decisions {
			if strings.Contains(decision.Text, doc.name) {
				related = append(related, recordAnchor(decision.Title, "#"+decision.anchor))
			}
		}
		if len(related) > 0 {
			fmt.Fprintf(out, "<p>Related decisions: %s</p>\n", strings.Join(related, " · "))
		}
	}
}

func researchTitle(doc recordDocument) string {
	title, _ := recordIntro(doc.text)
	switch strings.ToLower(title) {
	case "", "decision", "findings", "evidence", "sources", "question", "recommendation", "summary", "method":
		slug := strings.TrimSuffix(filepath.Base(doc.name), ".md")
		words := strings.Split(slug, "-")
		for i, word := range words {
			capital := strings.ToUpper(word)
			pattern := `\b` + regexp.QuoteMeta(word) + `\b`
			upper := len(regexp.MustCompile(`\b`+regexp.QuoteMeta(capital)+`\b`).FindAllString(doc.text, -1))
			all := len(regexp.MustCompile(`(?i)`+pattern).FindAllString(doc.text, -1))
			if upper > all-upper {
				words[i] = capital
			}
		}
		title = strings.Join(words, " ")
		if title != "" {
			title = strings.ToUpper(title[:1]) + title[1:]
		}
	}
	return title
}

var recordRound = regexp.MustCompile(`(?i)\bround ([0-9]+)\b`)

func (r *engineeringRecord) renderReviews(out *strings.Builder, links map[string]string) {
	var docs []recordDocument
	var numbers []int
	for _, doc := range r.docs {
		if doc.group == "Reviews" {
			docs = append(docs, doc)
			_, body := statusReviewFields(doc.text)
			title, _ := recordIntro(body)
			number := 0
			if match := recordRound.FindStringSubmatch(title); match != nil {
				number, _ = strconv.Atoi(match[1])
			}
			numbers = append(numbers, number)
		}
	}
	if len(docs) == 0 {
		return
	}
	infer := len(docs) == r.status.Review.Reports && len(docs) == len(r.reviewOrder)
	for i, review := range r.reviewOrder {
		if i > 0 && review.distance == r.reviewOrder[i-1].distance {
			infer = false
		}
	}
	for i, number := range numbers {
		if number != 0 && number != len(docs)-i {
			infer = false
		}
	}
	out.WriteString("<p>Each finding count belongs to the commit in its review report.</p>\n")
	for i, doc := range docs {
		fields, body := statusReviewFields(doc.text)
		label := "Review"
		if numbers[i] > 0 {
			label = fmt.Sprintf("Round %d", numbers[i])
		} else if infer {
			label = fmt.Sprintf("Round %d", len(docs)-i)
		} else if date := recordDate(fields["date"]); date != "" {
			label += " of " + date
		}
		blocking := "blocking count not recorded"
		if count := statusReviewCount(fields["blocking"]); count != nil {
			if *count == 0 {
				blocking = "no blocking findings"
			} else {
				blocking = recordQuantity(*count, "blocking finding", "blocking findings")
			}
		}
		label += " — " + blocking
		if head := fields["head"]; statusCommit.MatchString(head) {
			label += " · " + recordShort(head)
		}
		startRecordDetails(out, links[doc.path], label)
		meta := []recordField{{"File", doc.name}, {"Reviewed commit", fields["head"]}}
		if date := recordDate(fields["date"]); date != "" {
			meta = append(meta, recordField{"Date", date})
		}
		_, fixes, notFixed := statusReviewOutcomes(body)
		later := "None included"
		for _, review := range r.reviewOrder {
			if review.name == filepath.Base(doc.path) {
				newest := r.reviewOrder[0]
				if newest.distance < review.distance || newest.distance == review.distance &&
					!review.date.IsZero() && newest.date.After(review.date) {
					later = "Included above"
				}
				break
			}
		}
		meta = append(meta, recordField{"Recorded fixes", strconv.Itoa(fixes)}, recordField{"Recorded as not fixed", strconv.Itoa(notFixed)}, recordField{"Later review", later})
		writeRecordFields(out, meta, renderRecordPlain(out))
		recordMarkdown(out, body, doc.path, links)
		out.WriteString("</div></details>\n")
	}
}

func recordGapTitle(name string) string {
	switch name {
	case "GAPS.md":
		return "Gaps"
	case "OPEN-QUESTIONS.md":
		return "Open questions"
	}
	return ""
}

var recordStageTitle = regexp.MustCompile(`(?i)^stage[ -]+[0-9]+[ :—–-]*`)

func (r *engineeringRecord) planLabel(doc recordDocument) string {
	name := filepath.Base(doc.path)
	switch name {
	case "DEPENDENCIES.md":
		return "Dependencies"
	case "HANDOFF.md":
		return "Handoff"
	case "README.md":
		return "Implementation plan"
	}
	if r.status.Task.Lane == "fastlane" {
		return "Scope note"
	}
	if stage := planStageFilename.FindStringSubmatch(name); stage != nil {
		title, paragraph := recordIntro(doc.text)
		lines := strings.Split(strings.TrimSpace(doc.text), "\n")
		start, end, _ := recordHeaderBlock(lines)
		goal := paragraph
		for _, field := range recordFields(lines[start:end], recordHeader) {
			if strings.EqualFold(field.key, "Goal") {
				goal = field.value
				break
			}
		}
		title = recordStageTitle.ReplaceAllString(title, "")
		slug := strings.TrimSuffix(strings.TrimPrefix(name, "STAGE-"+stage[1]+"-"), ".md")
		if prefix, phrase, ok := strings.Cut(title, ":"); ok && strings.EqualFold(prefix, slug) {
			title = strings.TrimSpace(phrase)
		}
		if title == "" || len(strings.Fields(title)) > 14 || strings.EqualFold(strings.ReplaceAll(title, " ", "-"), slug) {
			if goal != "" && len(strings.Fields(goal)) <= 14 {
				title = strings.TrimSuffix(goal, ".")
			} else {
				title = strings.ToUpper(slug[:1]) + strings.ReplaceAll(slug[1:], "-", " ")
			}
		}
		return fmt.Sprintf("Stage %d — %s", stageNumber(stage[1]), title)
	}
	return doc.name
}

func stageNumber(raw string) int { n, _ := strconv.Atoi(raw); return n }
