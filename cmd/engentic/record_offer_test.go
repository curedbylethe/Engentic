package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRecordOfferAfterPullRequest(t *testing.T) {
	const anchor = "offer-an-engineering-record-after-opening-a-pull-request"
	files := []struct{ file, entry, next, rule string }{
		{"engentic-implement", "### Step 8 — Open the pull request", "## Outputs", "after the pull request opens"},
		{"engentic-patch", "### Step 4 — Verify and ship", "### Step 5", "only if the user asked for a fast-lane record"},
		{"engentic-engineer", "## Responsibilities", "## Outputs", "when you open the pull request yourself"},
	}
	for _, test := range files {
		t.Run(test.file, func(t *testing.T) {
			data, err := os.ReadFile(filepath.Join("..", "..", "skills", test.file, "SKILL.md"))
			if err != nil {
				t.Fatal(err)
			}
			_, section, ok := strings.Cut(string(data), test.entry)
			if !ok {
				t.Fatal("missing PR workflow section")
			}
			section, _, ok = strings.Cut(section, test.next)
			if !ok || !strings.Contains(section, "WORKFLOW.md#"+anchor) ||
				!strings.Contains(strings.ToLower(section), test.rule) {
				t.Fatal("missing post-PR record route")
			}
			open := strings.Index(section, "open the PR")
			if test.file != "engentic-engineer" &&
				(open < 0 || open > strings.Index(section, "WORKFLOW.md#"+anchor)) {
				t.Fatal("record offer precedes opening the PR")
			}
		})
	}
	data, err := os.ReadFile(filepath.Join("..", "..", "contracts", "WORKFLOW.md"))
	if err != nil {
		t.Fatal(err)
	}
	_, section, ok := strings.Cut(string(data), "### Offer an engineering record after opening a pull request")
	if !ok {
		t.Fatal("missing canonical record workflow")
	}
	section, _, _ = strings.Cut(section, "\n## ")
	recordContains(t, section, "Open the pull request first.", "only if the user asks",
		"what main option was rejected", "what remains unconfirmed", "--check", "--share",
		"Only offer a checked file for attachment.", "decides whether to attach it in the browser",
		"finishes without waiting", "makes the offer once", "outside Git")
}
