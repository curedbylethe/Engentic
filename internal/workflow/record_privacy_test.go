package workflow

import (
	"fmt"
	"html"
	"math"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"testing"

	"github.com/curedbylethe/Engentic/internal/repomap"
)

func TestRecordFinalCheckDecodesFinishedHTML(t *testing.T) {
	key := "AI" + "za" + strings.Repeat("Z", 35)
	for _, test := range []struct{ name, page, category string }{
		{"title", "<title>&lt;" + key + "&gt;</title>", "google-key"},
		{"summary", "<p>contact person&#64;example.test</p>", "email"},
		{"attribute", `<a href="https://example.test/%2Fhome%2Fuser%2Fdemo">Link</a>`, "home-path"},
		{"inline split", "<p>" + key[:16] + "<strong>" + key[16:] + "</strong></p>", "google-key"},
		{"nested encoding", "<p>person&amp;#64;example.test</p>", "email"},
	} {
		t.Run(test.name, func(t *testing.T) {
			p := recordPrivacy{findings: map[string]recordFinding{}}
			if p.finalCheck(test.page) || len(p.order) != 1 || p.findings[p.order[0]].match.kind != test.category {
				t.Fatalf("want one %s finding, got %v", test.category, p.order)
			}
		})
	}
}

func TestRecordPrivacyKindsAndEncodedRedaction(t *testing.T) {
	github := "gh" + "p_" + strings.Repeat("m", 36)
	aws := "AK" + "IA" + strings.Repeat("M", 16)
	api := "sk" + "-proj-" + strings.Repeat("K", 24)
	jwt := "ey" + "J" + strings.Repeat("j", 12) + "." + strings.Repeat("a", 12) + "." + strings.Repeat("z", 12)
	encodedNPM := "np%6D_" + strings.Repeat("q", 36)
	separator := strings.Repeat("-", 5)
	pem := separator + "BEGIN RSA PRIVATE KEY" + separator + "\nsynthetic\n" + separator + "END RSA PRIVATE KEY" + separator
	origin, err := parseForgeRemote("git@github.com:sample/project.git")
	if err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct {
		text, category string
		always         bool
	}{
		{github, "gh-token", true},
		{aws, "aws-key", true},
		{api, "api-key", true},
		{jwt, "jwt", true},
		{pem, "pem-key", true},
		{"Bearer " + strings.Repeat("E", 24), "auth-header", true},
		{encodedNPM, "npm-token", true},
		{"owner&#64;example.test", "email", false},
		{"192.0.2.1", "ip-address", false},
		{"2001:db8::1", "ip-address", false},
		{"/Users/sample/private", "home-path", true},
		{"/home/sample/private", "home-path", true},
		{`D:\Users\sample\private`, "local-path", true},
		{"/tmp/synthetic", "local-path", true},
		{"~/checkouts/demo", "local-path-review", false},
		{"PASSWD=synthetic", "assignment", false},
		{"G-19", "internal-identifier", false},
		{"https://gitlab.com/example/team/project/-/issues/1", "other-repository", false},
	} {
		p := recordPrivacy{origin: origin, findings: map[string]recordFinding{}}
		cleaned := p.clean("fixture.md", "\n"+test.text)
		if len(p.order) != 1 || !strings.Contains(cleaned, "[redacted]") || strings.Contains(cleaned, test.text) {
			t.Fatalf("expected one replacement for %s, got %v", test.category, p.order)
		}
		finding := p.findings[p.order[0]]
		if finding.line != 2 || finding.file != "fixture.md" || finding.match.always != test.always || finding.match.kind != test.category {
			t.Fatalf("unexpected %s finding: %+v", test.category, finding)
		}
		if !p.finalCheck("<p>" + html.EscapeString(cleaned) + "</p>") {
			t.Fatalf("redaction left a finding in category %s", test.category)
		}
	}
	p := recordPrivacy{origin: origin, findings: map[string]recordFinding{}, explained: map[string]bool{"Q-12": true, "STAGE-02": true}}
	keep := "```\ncode\n``` https://github.com/sample/project/issues/1 git@github.com Q-12 STAGE-02 SHA-256"
	if got := p.clean("fixture.md", keep); got != keep || len(p.order) != 0 {
		t.Fatalf("ordinary code, own repository, or known identifiers changed: %q, %v", got, p.order)
	}
}

func TestRecordReportsKeyInsideAReplacedPath(t *testing.T) {
	key := "gh" + "p_" + strings.Repeat("x", 36)
	p := recordPrivacy{findings: map[string]recordFinding{}}
	cleaned := p.clean("fixture.md", "/home/user/"+key)
	if cleaned != "[redacted]" || len(p.order) != 2 ||
		!slices.ContainsFunc(p.order, func(id string) bool { return p.findings[id].match.key }) {
		t.Fatalf("want one replacement and a credential finding, got %q and %v", cleaned, p.order)
	}
}

func TestRecordPaletteContrast(t *testing.T) {
	value := regexp.MustCompile(`--(bg|surface|fg|accent):#([0-9a-fA-F]{6})`)
	contrast := func(a, b float64) float64 {
		return (max(a, b) + 0.05) / (min(a, b) + 0.05)
	}
	for _, theme := range []string{"neutral", "aporia"} {
		light, _, err := repomap.Theme("", theme)
		if err != nil {
			t.Fatal(err)
		}
		prefix := fmt.Sprintf(":root[data-theme=%s]{", theme)
		_, dark, ok := strings.Cut(recordCSS, prefix)
		if !ok {
			t.Fatal("missing dark palette")
		}
		dark, _, _ = strings.Cut(dark, "}")
		for _, css := range []string{light, dark} {
			palette := map[string]float64{}
			for _, pair := range value.FindAllStringSubmatch(css, -1) {
				luminance := 0.0
				for i, weight := range []float64{0.2126, 0.7152, 0.0722} {
					channel, err := strconv.ParseUint(pair[2][2*i:2*i+2], 16, 8)
					if err != nil {
						t.Fatal(err)
					}
					c := float64(channel) / 255
					if c <= 0.04045 {
						c /= 12.92
					} else {
						c = math.Pow((c+0.055)/1.055, 2.4)
					}
					luminance += weight * c
				}
				palette[pair[1]] = luminance
			}
			if len(palette) != 4 {
				t.Fatalf("missing palette roles in %s", css)
			}
			for _, ink := range []string{"fg", "accent"} {
				for _, bg := range []string{"bg", "surface"} {
					if ratio := contrast(palette[ink], palette[bg]); ratio < 4.5 {
						t.Errorf("%s %s on %s has contrast %.2f", theme, ink, bg, ratio)
					}
				}
			}
		}
	}
}

func TestRecordPathFindingStableAcrossMarkup(t *testing.T) {
	p := recordPrivacy{findings: map[string]recordFinding{}}
	p.clean("README.md", "`~/.config/demo`.")
	p.clean("README.md", "~/.")
	p.finalCheck("<p><code>~/.config/demo</code>.</p>")
	if len(p.order) != 1 {
		t.Fatalf("want one finding across source and HTML, got %v", p.order)
	}
}

func TestRecordMarkdownRegression(t *testing.T) {
	var out strings.Builder
	recordMarkdown(&out, "**wrapped\nbold with `code` and [link](https://example.com/a_(b))**\n\n"+
		"*.go and *.md, 2 * 3 * 4, and ``a ` b``.\n\n"+
		"1. First\n   continuation\n\n   ```go\n   body\n   ```\n2. Second\n3. Third\n\n"+
		"> One\n> Two\n\n| key | value |\n| --- | --- |\n| x | a\\|b |\n", "", nil)
	page := out.String()
	for _, want := range []string{
		"<strong>wrapped\nbold with <code>code</code> and <a href=\"https://example.com/a_(b)\"",
		"*.go and *.md, 2 * 3 * 4, and <code>a ` b</code>",
		"<pre><code class=\"language-go\">body\n</code></pre>", "<td>a|b</td>", "<blockquote>\n<p>One\nTwo</p>",
		"<div class=\"table-scroll\" tabindex=\"0\" role=\"region\" aria-label=\"Table\">",
	} {
		if !strings.Contains(page, want) {
			t.Errorf("missing %q in %s", want, page)
		}
	}
	if strings.Count(page, "<ol") != 1 || strings.Count(page, "<li>") != 3 {
		t.Errorf("list restarted: %s", page)
	}
}

func TestRecordReviewListNumbersAndHeaders(t *testing.T) {
	var out strings.Builder
	recordMarkdown(&out, "Repo-ID: abc\nRepo: example\nIssue: #14\nStage status: tracked\n\n"+
		"A wrapped\nparagraph.\n\n1. First\n\nUnindented prose.\n\n3. Third\n\nMore prose.\n\n5. Fifth\n\n"+
		"| A | B |\n| --- | --- |\n| a | b |\n", "", nil)
	page := out.String()
	for _, want := range []string{
		"<dt>Repo-ID</dt><dd>abc</dd>\n<dt>Repo</dt><dd>example</dd>\n<dt>Issue</dt><dd>#14</dd>\n<dt>Stage status</dt><dd>tracked</dd>",
		"<p>A wrapped\nparagraph.</p>", `<ol start="3">`, `<ol start="5">`,
		`<div class="table-scroll" tabindex="0" role="region" aria-label="Table">`,
	} {
		if !strings.Contains(page, want) {
			t.Errorf("missing %q in %s", want, page)
		}
	}
}

func TestRecordAdjacentTildePaths(t *testing.T) {
	p := recordPrivacy{findings: map[string]recordFinding{}}
	p.clean("README.md", "`~/.claude/settings.json`/`~/.codex/hooks.json`")
	p.finalCheck("<p><code>~/.claude/settings.json</code>/<code>~/.codex/hooks.json</code></p>")
	if len(p.order) != 2 {
		t.Fatalf("want two paths across source and HTML, got %v", p.order)
	}
}

func TestRecordGoldmarkStructures(t *testing.T) {
	var out strings.Builder
	recordMarkdown(&out, "---\nstatus: current\n---\n\n# Source\n\n"+
		"| Item | Evidence | Center | Other |\n| :-- | --: | :-: | :- |\n| [**label**](https://example.test/) | `left|right` | centered | last | surplus words |\n"+
		"| a\\|b | *emphasis* |\n\n> Quoted\n\n---\n\n"+
		"1. Parent\n   - child\n\nOther block\n\n4. Restart\n\n"+
		"```html\n<script>literal</script>\n```\n\n<name>\n\n<div onclick=\"run()\">raw</div>\n\n"+
		"![alt text](https://example.test/image.png) <https://example.test/very/long/address/with/a/long/path>\n", "", nil)
	page := out.String()
	for _, want := range []string{"<dl class=\"meta\">", "<dt>status</dt>", "<h3>Source</h3>",
		`align="left"`, `align="right"`, `align="center"`, "<strong>label</strong>", "<code>left|right</code>", "surplus words",
		"a|b", "<em>emphasis</em>", "<blockquote>", "<hr", `<ol start="4">`, "child",
		`class="language-html"`, "&lt;script&gt;literal&lt;/script&gt;", "&lt;name&gt;", "&lt;div",
		"alt text</a>", `href="https://example.test/very/long/address/with/a/long/path"`} {
		if !strings.Contains(page, want) {
			t.Errorf("missing %q", want)
		}
	}
	for _, bad := range []string{"<script", "<img", "<div onclick", "style=\"text-align"} {
		if strings.Contains(page, bad) {
			t.Errorf("unsafe or unexpected %q", bad)
		}
	}
}

func TestRecordGoldmarkFinalPrivacy(t *testing.T) {
	key := "ghp" + "_" + strings.Repeat("x", 36)
	for _, markdown := range []string{
		"ghp\\_" + key[4:],
		"ghp&#95;" + key[4:],
		"ghp_**" + key[4:] + "**",
		"ghp_  \n" + key[4:],
	} {
		var out strings.Builder
		recordMarkdown(&out, markdown, "", nil)
		privacy := recordPrivacy{findings: map[string]recordFinding{}}
		if privacy.finalCheck(out.String()) || !privacy.renderedKey {
			t.Fatal("final scan missed a credential exposed by Markdown")
		}
	}
	for _, test := range []struct {
		markdown, want string
	}{
		{"## Addressed\n\nDate: today\nChange: `valid`\nHead: abc", "Date: today<br>\nChange: <code>valid</code><br>\nHead: abc"},
		{"## Notes\n\nGaps: none\nOpen questions: none", "Gaps: none<br>\nOpen questions: none"},
		{"## Notes\n\nResult: ordinary prose\ncontinues here.", "Result: ordinary prose\ncontinues here."},
		{"## Notes\n\nOrdinary prose\nResult: unchanged", "Ordinary prose\nResult: unchanged"},
	} {
		var out strings.Builder
		recordMarkdown(&out, test.markdown, "", nil)
		if !strings.Contains(out.String(), test.want) {
			t.Errorf("want %q in %s", test.want, out.String())
		}
	}
	for _, markdown := range []string{
		"Status: " + key[:4] + "\n" + key[4:] + ": sample",
		"Status: " + key[:4] + "**" + key[4:] + "**\nHead: abc",
	} {
		var out strings.Builder
		recordMarkdown(&out, "## Addressed\n\n"+markdown, "", nil)
		privacy := recordPrivacy{findings: map[string]recordFinding{}}
		if privacy.finalCheck(out.String()) || !privacy.renderedKey {
			t.Error("final scan missed a credential near a metadata line break")
		}
	}
}

func TestRecordCSSBudget(t *testing.T) {
	r := engineeringRecord{status: StatusReport{Task: &StatusTask{Lane: "plan", Path: "/synthetic"}}}
	for _, theme := range []string{"neutral", "aporia"} {
		palette, _, err := repomap.Theme("", theme)
		if err != nil {
			t.Fatal(err)
		}
		page := r.render(palette, theme)
		total := 0
		for _, match := range regexp.MustCompile(`(?s)<style>(.*?)</style>| style="([^"]*)"`).FindAllStringSubmatch(page, -1) {
			total += len(match[1]) + len(match[2])
		}
		if total == 0 || total >= 4000 {
			t.Errorf("%s emitted %d bytes of CSS", theme, total)
		}
		if strings.Contains(page, "<nav") || strings.Contains(page, "Written by the author") {
			t.Errorf("%s emits navigation or a summary for empty content", theme)
		}
	}
}

func TestRecordMetadataAndDefaultLabels(t *testing.T) {
	for _, raw := range []string{
		"repo: sample\nbranch: main\nhead_sha: synthetic",
		"---\nrepo: sample\nhead_sha: synthetic\n---",
	} {
		var out strings.Builder
		recordMarkdown(&out, raw, "", nil)
		if !strings.Contains(out.String(), "<dt>head_sha</dt><dd>synthetic</dd>") {
			t.Errorf("missing metadata fields: %s", out.String())
		}
	}
	for _, raw := range []string{"Result: x", "- repo: sample\n- branch: main"} {
		var out strings.Builder
		recordMarkdown(&out, raw, "", nil)
		if strings.Contains(out.String(), "<dl") {
			t.Errorf("ordinary Markdown became metadata: %s", out.String())
		}
	}
	_, summary := recordIntro("Slug: sample\nrequires: none\n\nGoal: Inspect output\n")
	if summary != "Inspect output" {
		t.Errorf("summary = %q", summary)
	}
	r := engineeringRecord{status: StatusReport{Task: &StatusTask{Lane: "plan"}}}
	for _, test := range []struct{ text, want string }{
		{"# Stage 01 — key formats\n\nExtend session key coverage.", "Stage 1 — Extend session key coverage"},
		{"# Stage 01 — Key formats\n\nGoal: Recognize more key formats.", "Stage 1 — Recognize more key formats"},
		{"# Stage 01 — Extend key coverage\n\nUse this paragraph only as a fallback.", "Stage 1 — Extend key coverage"},
		{"# Stage 01 — Key formats\n\nThis paragraph has far too many words to serve as a short label for this stage.", "Stage 1 — Key formats"},
	} {
		doc := recordDocument{path: "STAGE-01-key-formats.md", text: test.text}
		if label := r.planLabel(doc); label != test.want {
			t.Errorf("stage label = %q, want %q", label, test.want)
		}
	}
	topic := recordDocument{name: "workflow-api.md", text: "Question: What works?\n\n# Decision\n\nWORKFLOW.md describes the workflow. That workflow uses the API."}
	if title := researchTitle(topic); title != "Workflow API" {
		t.Errorf("research title = %q", title)
	}
}

func TestRecordReadinessReviewAvailability(t *testing.T) {
	r := engineeringRecord{status: StatusReport{Task: &StatusTask{Lane: "plan"}}}
	for _, test := range []struct {
		review *StatusReview
		want   string
	}{
		{nil, "No review is recorded."},
		{&StatusReview{}, "No review is recorded."},
		{&StatusReview{Reports: 1}, "The only review report does not apply to this checkout."},
		{&StatusReview{Reports: 2}, "None of the 2 review reports applies to this checkout."},
		{&StatusReview{Reports: 2, Latest: statusString("REVIEW-1234.md")}, "The latest applicable review is left out of this record."},
	} {
		r.status.Review = test.review
		var out strings.Builder
		r.renderReadiness(&out, "", nil)
		if !strings.Contains(out.String(), `<p class="warn"><strong>Attention:</strong> `+test.want+`</p>`) {
			t.Errorf("want warning %q in %s", test.want, out.String())
		}
	}
}

func TestRecordMetadataFinalScanJoinsField(t *testing.T) {
	var out strings.Builder
	recordMarkdown(&out, "author_key: `placeholder-value`\nhead_sha: abc", "", nil)
	p := recordPrivacy{findings: map[string]recordFinding{}}
	if p.finalCheck(out.String()) || len(p.order) != 1 || p.findings[p.order[0]].match.kind != "assignment" {
		t.Errorf("rendered metadata did not preserve the assignment for review")
	}
}

func TestRecordLabelsStayEscaped(t *testing.T) {
	var out strings.Builder
	startRecordDetails(&out, "stage", "Use `<script>` and [link](https://example.test)")
	if !strings.Contains(out.String(), "Use &lt;script&gt;") || strings.Contains(out.String(), "<a ") ||
		strings.Contains(out.String(), "<script>") || strings.Contains(out.String(), "`") {
		t.Fatalf("unsafe or unformatted label: %s", out.String())
	}
}
