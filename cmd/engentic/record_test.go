package main

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"testing"
)

func recordCLI(t *testing.T, want int, args ...string) string {
	t.Helper()
	var out, diagnostics bytes.Buffer
	got := run(append([]string{"record"}, args...), &out, &diagnostics)
	if got != want {
		t.Fatalf("record %v exited %d, want %d\n%s\n%s", args, got, want, out.String(), diagnostics.String())
	}
	return out.String() + diagnostics.String()
}

func recordText(t *testing.T, path string) string {
	t.Helper()
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(data)
}

func recordContains(t *testing.T, text string, want ...string) {
	t.Helper()
	for _, word := range want {
		if !strings.Contains(text, word) {
			t.Errorf("missing %q in:\n%s", word, text)
		}
	}
}

func recordExcludes(t *testing.T, text string, unwanted ...string) {
	t.Helper()
	for _, word := range unwanted {
		if strings.Contains(text, word) {
			t.Errorf("found %q in:\n%s", word, text)
		}
	}
}

func TestRecordPlanRendering(t *testing.T) {
	repo, older, root, plans := statusTestRepo(t)
	t.Chdir(repo)
	reviewTestGit(t, repo, "remote", "set-url", "origin", "git@github.com:Example/Repo.git")
	dir := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	index := filepath.Join(dir, "README.md")
	content := "Research: chosen\nResearch: skipped-report\nStage status: tracked\n\n" +
		"# Synthetic project\n\nThe first paragraph explains the result.\n\n" +
		"| Stage | Status |\n| --- | --- |\n| [STAGE-01](STAGE-01-inspect.md) | complete |\n" +
		"| [STAGE-02](STAGE-02-next.md) | mystery |\n\n" +
		"[separate working file](event-log.jsonl) [safe reference](https://github.com/example/repo)\n\n" +
		"<placeholders> and <script>sentinel()</script> </details>\n" +
		"<img src=x onerror=alert(1)> [dangerous](javascript:alert)\n" +
		"| Header | Content |\n| --- | --- |\n| Row | `left|right` |\n" +
		"- parent word\n  - nested phrase\n\n" +
		"::: unknown marker\n\n" +
		"```sh\nprintf 'code example'\n```\n"
	workflowFile(t, index, "Repo-ID: "+root+"\nRepo: "+statusOrigin+"\nIssue: example/repo#1\nPR: up/other#42\n"+content)
	workflowFile(t, filepath.Join(dir, "STAGE-02-next.md"), "# Stage 02 — next\n\nSlug: next\nGoal: Inspect `ready` output\nrequires: stage 1\n\nSecondary body.\n")
	workflowFile(t, filepath.Join(dir, "event-log.jsonl"), "EVENT DATA")
	workflowFile(t, filepath.Join(dir, "DEPENDENCIES.md"), "# Dependencies\n\nFixture dependencies.")
	ns := filepath.Dir(dir)
	research := filepath.Join(ns, "RESEARCH")
	workflowFile(t, filepath.Join(research, "chosen.md"), "Question: What works?\nStatus: current; revised by a later report\n\n# Decision\n\nUse the selected method.\n\nOpen detail.\n")
	workflowFile(t, filepath.Join(research, "skipped-report.md"), "# SKIPPED CONTENT")
	workflowFile(t, filepath.Join(research, "unrelated-report.md"), "# UNRELATED CONTENT")
	workflowFile(t, filepath.Join(ns, "DECISIONS.md"), "# Decisions\n\n"+
		"## D-1 (2026-01-01): Previous choice\nTask: example/repo#1\nDecision: Previous value.\n"+
		"## D-2 (2026-01-02): Current task choice\nSupersedes: D-1\nTask: example/repo#1\nDecision: Chosen value.\nRejected: Rejected option.\nReason continues on a wrapped line.\nEvidence: Synthetic fixture. RESEARCH/chosen.md\n"+
		"## D-3 (2026-01-03): Unrelated decision\nTask: example/repo#2\nDecision: Unrelated value.\n")
	reviewTestGit(t, repo, "commit", "--allow-empty", "-qm", "Second revision")
	latest := reviewTestGit(t, repo, "rev-parse", "HEAD")
	workflowFile(t, filepath.Join(repo, "new.txt"), "A change after review.")
	reviewTestGit(t, repo, "add", "new.txt")
	reviewTestGit(t, repo, "commit", "-qm", "Third revision")
	for _, report := range []struct{ head, text string }{
		{older, "Earlier review only"},
		{latest, "Applicable latest review\n\n## Addressed\n- Status: fixed"},
	} {
		workflowFile(t, filepath.Join(dir, "REVIEW-"+report.head[:7]+".md"), fmt.Sprintf("---\nhead: %s\ndate: 2026-01-03\nblocking: 2\ncriteria_not_met: 1\n---\n\n%s\n", report.head, report.text))
	}
	output := filepath.Join(dir, "issue-1.eng.html")
	local := recordCLI(t, 0, "#1", "--research", "chosen")
	recordContains(t, local, "Included", "event-log.jsonl", "outside the task file allowlist", "skipped-report")
	recordExcludes(t, local, "unrelated-report")
	page := recordText(t, output)
	recordContains(t, page, `<header><p class="eyebrow"><a href="https://github.com/curedbylethe/Engentic" rel="noreferrer">Engentic</a> / Engineering record</p>`,
		"<title>Synthetic project · Engineering record</title>", `aria-label="Contents"`,
		`href="#readiness"`, `id="readiness"`, "Review readiness", "Record coverage",
		"<summary>Current task choice</summary>", "<summary>Read the full report</summary>",
		"<summary>Implementation plan</summary>", "Each finding count belongs to the commit")
	recordContains(t, page,
		"The first paragraph explains the result.", "Example/Repo", `href="https://github.com/up/other/pull/42" rel="noreferrer">PR up/other#42</a>`, `href="https://github.com/example/repo/issues/1"`,
		`<time datetime="2026-01-03">`, "Reviewed at", "Implementation at", latest,
		"Written by the author", "From recorded files", "2 blocking findings at the reviewed commit.",
		"1 criterion not met.", "1 recorded fix awaits a later review.", "<dt>Recorded fixes</dt><dd>1</dd>",
		"Changed after review: new.txt", "outdated (recorded complete)", "Stage 2: unknown.",
		"Decisions", `href="#decision-2"`, `href="#overview-document-`, "<dt>Supersedes</dt><dd>D-1</dd>\n<dt>Task</dt><dd>example/repo#1</dd>\n<dt>Decision</dt><dd>Chosen value.</dd>\n"+
			"<dt>Rejected</dt><dd>Rejected option.\nReason continues on a wrapped line.</dd>\n<dt>Evidence</dt><dd>Synthetic fixture. RESEARCH/chosen.md</dd>",
		"<p>What works?</p>", "<dt>Question</dt><dd>What works?</dd>", "revised by a later report",
		"Use the selected method.", "Open detail.", "Private local record. Not checked for sharing.",
		"Recorded evidence does not prove that the implementation is correct.", "<details><summary>Implementation plan</summary><div id=", "<a href=\"#document-",
		"&lt;placeholders&gt;", "&lt;script&gt;sentinel()", "&lt;/details&gt;", "&lt;img",
		"<code>left|right</code>", "nested phrase", "::: unknown marker", "printf 'code example'",
		"default-src 'none'", "@media print", "::details-content", ":focus-visible", "overflow-wrap:anywhere",
		"data-theme=\"neutral\"", "prefers-color-scheme:dark", "https://github.com/example/repo")
	recordContains(t, page, "<summary>Stage 2 — Inspect ready output</summary>",
		"<dt>Stage status</dt><dd>unknown</dd>", ">Question</p>", ">Conclusion</p>",
		"Reviewed at <code>"+latest[:7]+"</code> on <time", "<div class=\"warn\"><strong>Attention:</strong><ul>")
	if strings.Count(page, "Attention:") != 1 || strings.Contains(page, "at that commit") {
		t.Error("review warnings or commit labels repeat themselves")
	}
	if strings.Index(page, "<summary>Implementation plan</summary>") > strings.Index(page, "<summary>Dependencies</summary>") ||
		strings.Index(page, "Stage 2: unknown.") > strings.Index(page, "<summary>1 file changed since review</summary>") {
		t.Error("plan index or changed-file disclosure is out of order")
	}

	recordExcludes(t, page,
		"EVENT DATA", "SKIPPED CONTENT", "UNRELATED CONTENT", "Previous choice", "Unrelated decision",
		"<script", "<img", "href=\"javascript:", "href=\"event-log", "<details open", "<link", "@font-face")
	if strings.Index(page, "Applicable latest review") >= strings.Index(page, "Earlier review only") {
		t.Error("reviews are not in status order")
	}
	if info, err := os.Stat(output); err != nil || runtime.GOOS != "windows" && info.Mode().Perm() != 0600 {
		t.Fatalf("record file mode: %v, %v", info, err)
	}
	recordCLI(t, 0, "main", "--research", "chosen")
	if got := recordText(t, output); got != page {
		t.Fatal("regeneration changed stable bytes")
	}

	identity := t.TempDir()
	t.Setenv("APORIA_ROOT", identity)
	workflowFile(t, filepath.Join(repo, ".agents", "workflow.md"), "## Design\n\nDesign: Aporia\n")
	recordCLI(t, 0, "#1", "--research", "chosen")
	recordContains(t, recordText(t, output), "data-theme=\"neutral\"")

	workflowFile(t, filepath.Join(identity, "aporia", "tokens.json"), `{"color":{"ref":{
		"bone":{"$value":"#123456"}, "bone-raised":{"$value":"#234567"},
		"onyx":{"$value":"#345678"}, "olive-ink":{"$value":"#456789"},
		"charcoal-rule":{"$value":"#567890"}, "red":{"$value":"#678901"}
	}}}`)
	recordCLI(t, 0, "#1", "--research", "chosen")
	recordContains(t, recordText(t, output), "data-theme=\"aporia\"", "--bg:#123456")
	workflowFile(t, index, strings.Replace(recordText(t, index), "Stage status: tracked\n", "", 1))
	recordCLI(t, 0, "#1")
	recordContains(t, recordText(t, output), "untracked stages")
}

func TestRecordCheckAndDecisions(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	t.Chdir(repo)
	dir := statusPlan(t, plans, root, "issue-9", "main", "example/repo#9")
	secret := "gh" + "p_" + strings.Repeat("x", 36)
	stripe := "rk" + "_" + "live_" + strings.Repeat("z", 24)
	const email = "author@example.test"
	const ip = "192.0.2.7"
	const privateResearchTitle = "Confidential research heading"
	const otherRepo = "https://github.com/sample/secondary"
	index := filepath.Join(dir, "README.md")
	original := recordText(t, index) + "Research: example-note\n\n# Test\n\n" +
		"[Confidential research heading](../RESEARCH/example-note.md)\n" +
		"Keep review contact " + email + " and author IP " + ip + ".\n" +
		"See " + otherRepo + "/issues/2 and " + otherRepo + "/pull/3.\n" +
		"A table | **" + secret + "** | home /Users/demo/checkout | Linux /home/demo/code |\n" +
		"Windows C:\\Users\\demo\\checkout and /private/tmp/secret-tmp.\n" +
		"```text\n" + stripe + "\nTOKEN=sampleAssignment\n```\n" +
		"Use `git@github.com` and [project](https://github.com/example/repo).\n"
	workflowFile(t, index, original)
	research := filepath.Join(filepath.Dir(dir), "RESEARCH", "example-note.md")
	workflowFile(t, research, "Question: Test question\n\n# "+privateResearchTitle+"\n\nA linked report with /home/demo/private-research.\n")
	workflowFile(t, filepath.Join(dir, "event-log.jsonl"), "Unlisted event")
	output := filepath.Join(dir, "issue-9.eng.html")
	check := recordCLI(t, 1, "#9", "--check", "--research", "example-note")
	recordContains(t, check, "README.md", "RESEARCH/example-note.md", "needs review", "rotate or revoke", "home-path", "local-path", "assignment", "other-repository")
	recordExcludes(t, check, secret, stripe, email, ip, "sampleAssignment", otherRepo, "private-research")
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatalf("--check wrote HTML: %v", err)
	}

	idsFor := func(kind string) []string {
		return regexp.MustCompile(kind+`:[a-f0-9]{64}`).FindAllString(check, -1)
	}
	emailID := idsFor("email")
	repositoryID := idsFor("other-repository")
	if len(emailID) != 1 || len(repositoryID) != 1 {
		t.Fatalf("want one finding per value and repository: %s", check)
	}
	ids := append(idsFor("ip-address"), idsFor("assignment")...)
	ids = append(ids, repositoryID...)
	recordCLI(t, 1, "#9", "--keep", strings.Join(idsFor("gh-token"), ","), "--reason", "Known credential.")
	recordCLI(t, 0, "#9", "--keep", emailID[0], "--reason", "Public contact.")
	recordCLI(t, 0, "#9", "--replace", strings.Join(ids, ","), "--reason", "Private values.")
	recordCLI(t, 0, "#9", "--omit", "RESEARCH/example-note.md", "--reason", "Private evidence.", "--research", "example-note")
	sidecar := filepath.Join(dir, "issue-9.record-decisions.json")
	data := recordText(t, sidecar)
	recordContains(t, data, emailID[0], "Public contact.", "Private evidence.")
	recordExcludes(t, data, email, ip, "sampleAssignment", otherRepo, secret, stripe)
	if info, err := os.Stat(sidecar); err != nil || runtime.GOOS != "windows" && info.Mode().Perm() != 0600 {
		t.Fatalf("decision file mode: %v, %v", info, err)
	}
	check = recordCLI(t, 0, "#9", "--check", "--research", "example-note")
	recordContains(t, check, "Privacy check passed.", "Public contact.", "Private evidence.")
	recordCLI(t, 0, "#9", "--share", "--research", "example-note")
	page := recordText(t, output)
	recordContains(t, page, `<header><p class="eyebrow"><a href="https://github.com/curedbylethe/Engentic" rel="noreferrer">Engentic</a> / Engineering record</p>`)
	recordContains(t, page, "The included text passed the automated privacy checks", "files were left out", email, "git@github.com", "[redacted]", "https://github.com/example/repo")
	recordExcludes(t, page, "Not checked for sharing", "Read the entire file before sharing", "example-note", "Private evidence.", "Public contact.", privateResearchTitle, "event-log", "Unlisted event", ip, secret, stripe, "sampleAssignment", otherRepo, "demo", "record-decisions.json")
	recordCLI(t, 0, "#9", "--share", "--research", "example-note")
	if got := recordText(t, output); got != page {
		t.Fatal("shared bytes changed")
	}
	if got := recordText(t, index); got != original {
		t.Fatal("record changed the source")
	}
	workflowFile(t, index, strings.ReplaceAll(original, email, "new@example.test"))
	failed := recordCLI(t, 1, "#9", "--share")
	recordExcludes(t, failed, emailID[0], "new@example.test")
	recordContains(t, recordText(t, output), "Private local record. Not checked for sharing.")
	recordExcludes(t, recordText(t, output), "Privacy check passed.", "new@example.test")
}

func TestRecordFastLaneSummaryAndSafePaths(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	t.Chdir(repo)
	dir := filepath.Join(plans, "repo-"+root[:12], "FASTLANE")
	note := filepath.Join(dir, "small-task.md")
	workflowFile(t, note, fmt.Sprintf("Repo-ID: %s\nRepo: %s\nBranch: main\n\n# Small task\n\nSmall result.\n", root, statusOrigin))
	workflowFile(t, filepath.Join(dir, "sibling.md"), "Unrelated fast-lane note.")
	output := filepath.Join(dir, "small-task.eng.html")
	recordCLI(t, 0, "small-task")
	recordContains(t, recordText(t, output), "<title>Small task · Engineering record</title>", "Small result.")
	recordExcludes(t, recordText(t, output), "Unrelated fast-lane note.")
	summary := filepath.Join(t.TempDir(), "author.md")
	workflowFile(t, summary, strings.Repeat("word ", 201))
	recordContains(t, recordCLI(t, 1, "small-task", "--summary", summary), "exceeds 200 words")
	workflowFile(t, summary, "# Author supplied title\n\n"+strings.Repeat("accepted ", 200))
	recordCLI(t, 0, "small-task", "--summary", summary, "--share")
	recordContains(t, recordText(t, output), "Written by the author", "<title>Author supplied title · Engineering record</title>", strings.Repeat("accepted ", 199))
	_, summarySection, _ := strings.Cut(recordText(t, output), `<h2 id="summary">Summary</h2>`)
	summarySection, _, _ = strings.Cut(summarySection, "</section>")
	recordExcludes(t, summarySection, "Small result.")
	workflowFile(t, summary, "[Engentic](https://github.com/curedbylethe/Engentic)\n")
	recordContains(t, recordCLI(t, 1, "small-task", "--summary", summary, "--check"), "other-repository needs review")
	workflowFile(t, note, "# Small task\nRepo-ID: "+root+"\nRepo: "+statusOrigin+"\nBranch: main\nAssumed scope: Scope note result.\nFiles: Unrelated metadata.\n")
	recordCLI(t, 0, "main")
	recordContains(t, recordText(t, output), "<h2 id=\"summary\">Summary</h2>\n<p class=\"label\">Written by the author</p>\n<p>Scope note result.</p>")

	recordCLI(t, 1, "small-task", "--research", "../unlinked")
	recordCLI(t, 1, "../outside")
	target := filepath.Join(t.TempDir(), "untouched")
	workflowFile(t, target, "Existing unrelated file.")
	if err := os.Remove(output); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(target, output); err != nil {
		t.Skipf("symlinks unavailable: %v", err)
	}
	recordCLI(t, 1, "small-task", "--share")
	if got := recordText(t, target); got != "Existing unrelated file." {
		t.Fatal("symlink target changed")
	}
	if err := os.Remove(note); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(target, note); err != nil {
		t.Fatal(err)
	}
	recordCLI(t, 1, "small-task", "--check")
	if runtime.GOOS != "windows" {
		if err := os.Remove(note); err != nil {
			t.Fatal(err)
		}
		if err := exec.Command("mkfifo", note).Run(); err != nil {
			t.Fatal(err)
		}
		recordCLI(t, 1, "small-task", "--check")
	}
	leftovers, err := filepath.Glob(filepath.Join(dir, ".engentic-*.tmp"))
	if err != nil || len(leftovers) != 0 {
		t.Fatalf("unexpected temporary files: %v, %v", leftovers, err)
	}
}

func TestRecordReviewRemediation(t *testing.T) {
	repo, head, root, plans := statusTestRepo(t)
	t.Chdir(repo)
	dir := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	index := filepath.Join(dir, "README.md")
	workflowFile(t, index, "Repo-ID: "+root+"\nRepo: "+statusOrigin+"\nIssue: example/repo#1\n\n"+
		"The release notes and the BRANCH file. See notes.md.\n\n"+
		"Email author@example.test and TOKEN=syntheticAssignment.\n")
	workflowFile(t, filepath.Join(dir, "notes.md"), "Omitted")
	workflowFile(t, filepath.Join(dir, "REVIEW-"+head[:7]+".md"), "---\nhead: "+head+"\n---\n\nReview.\n")
	workflowFile(t, filepath.Join(dir, "REVIEW-deadbeef.md"), "Inapplicable review.")
	workflowFile(t, filepath.Join(repo, "ABC-12.txt"), "A tracked file.")
	reviewTestGit(t, repo, "add", "ABC-12.txt")
	reviewTestGit(t, repo, "commit", "-qm", "Change after review")
	log := "# Decisions\n\n## D-1 (2026-01-01): Unrelated\nTask: example/repo#2\nDecision: Skip.\n\n" +
		"## D-2 (2026-01-02): Relevant\nTask: example/repo#1\n## Malformed heading\nDecision: Use contact@example.test.\n"
	workflowFile(t, filepath.Join(filepath.Dir(dir), "DECISIONS.md"), log)
	out := recordCLI(t, 0, "#1")
	page := recordText(t, filepath.Join(dir, "issue-1.eng.html"))
	recordContains(t, out, `Excluded "REVIEW-deadbeef.md"`, `"DECISIONS.md":10 email`)
	recordExcludes(t, out, "author@example.test", "syntheticAssignment", "internal-identifier")
	recordContains(t, page, "Task example/repo#1", "author@example.test",
		"<summary>1 file changed since review</summary>", "ABC-12.txt")
	recordExcludes(t, page, "syntheticAssignment", "<details id=")
	recordCLI(t, 1, "#1", "--share")
	page = recordText(t, filepath.Join(dir, "issue-1.eng.html"))
	recordContains(t, page, "The release notes and the BRANCH file. See [file left out].", "Private local record")
	recordExcludes(t, page, "author@example.test", "contact@example.test")
	key := "gh" + "p_" + strings.Repeat("x", 36)
	workflowFile(t, index, "Repo-ID: "+root+"\nRepo: "+statusOrigin+"\nIssue: example/repo#1\n\n"+key[:4]+"**"+key[4:]+"**\n")
	recordExcludes(t, recordCLI(t, 1, "#1", "--share"), key, key[4:])
	page = recordText(t, filepath.Join(dir, "issue-1.eng.html"))
	recordContains(t, page, "Private local record")
	recordExcludes(t, page, key, key[4:])
	diagnostics := recordCLI(t, 1, "#1")
	recordContains(t, diagnostics, `"Rendered record":`, "gh-token")
	recordExcludes(t, diagnostics, key, key[4:])

}

func TestRecordPreviewAssignmentReview(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	t.Chdir(repo)
	dir := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	index := filepath.Join(dir, "README.md")
	workflowFile(t, index, "Repo-ID: "+root+"\nRepo: "+statusOrigin+"\nIssue: example/repo#1\n\n"+
		"The author: `someone-long-name`.\n\nSet `TOKEN`: `abcdef123456` now.\n\nACTUAL_TOKEN=another-example\n")
	out := recordCLI(t, 0, "#1")
	recordContains(t, out, "assignment")
	recordExcludes(t, out, "someone-long-name", "abcdef123456", "another-example")
	page := recordText(t, filepath.Join(dir, "issue-1.eng.html"))
	recordContains(t, page, "someone-long-name", "abcdef123456", "ACTUAL_TOKEN=[redacted]")
	id := regexp.MustCompile(`assignment:[a-f0-9]{64}`).FindString(out)
	if id == "" {
		t.Fatal(out)
	}
	recordCLI(t, 0, "#1", "--keep", id, "--reason", "Synthetic example")
	recordCLI(t, 0, "#1")
	recordContains(t, recordText(t, filepath.Join(dir, "issue-1.eng.html")), "ACTUAL_TOKEN=another-example")
}

func TestRecordLookupRejectsDanglingPlanBeforeFallback(t *testing.T) {
	repo, _, root, plans := statusTestRepo(t)
	t.Chdir(repo)
	plan := statusPlan(t, plans, root, "issue-1", "main", "example/repo#1")
	task := filepath.Join(filepath.Dir(plan), "FASTLANE", "issue-2.md")
	workflowFile(t, task, "Repo-ID: "+root+"\nRepo: "+statusOrigin+"\nIssue: example/repo#2\nBranch: main\n\nSynthetic fallback.\n")
	path := filepath.Join(filepath.Dir(plan), "issue-2")
	if err := os.Symlink(filepath.Join(t.TempDir(), "missing"), path); err != nil {
		t.Skipf("symlinks unavailable: %v", err)
	}
	recordContains(t, recordCLI(t, 1, "#2"), "refusing symlink")
	output := strings.TrimSuffix(task, ".md") + ".eng.html"
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatalf("unexpected fast-lane output: %v", err)
	}
	for _, name := range []string{"README.md", "BRANCH"} {
		t.Run(name, func(t *testing.T) {
			file := filepath.Join(plan, name)
			target := filepath.Join(t.TempDir(), name)
			if err := os.Rename(file, target); err != nil {
				t.Fatal(err)
			}
			if err := os.Symlink(target, file); err != nil {
				t.Fatal(err)
			}
			recordContains(t, recordCLI(t, 1, "#1"), "refusing symlink")
			if err := os.Remove(file); err != nil {
				t.Fatal(err)
			}
			if err := os.Rename(target, file); err != nil {
				t.Fatal(err)
			}

		})
	}

}
