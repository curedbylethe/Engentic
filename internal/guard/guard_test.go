package guard

import (
	"encoding/json"
	"os"
	"testing"
)

type corpusCase struct {
	Name     string
	Decision string
	Stdin    string
	Reason   *string
}

// The corpus records the original Python hook's answers. TestHookCorpus in
// cmd/engentic checks the full CLI response against the same cases.
func TestCorpusMatchesPython(t *testing.T) {
	data, err := os.ReadFile("testdata/corpus.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []corpusCase
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	if len(cases) < 100 {
		t.Fatalf("corpus has %d cases; want at least 100", len(cases))
	}
	for _, test := range cases {
		want := ""
		if test.Reason != nil {
			want = *test.Reason
		}
		if got := Check([]byte(test.Stdin)); got != want {
			t.Errorf("%s: reason = %q; want %q", test.Name, got, want)
		}
	}
}

func TestDivergencesFailSafe(t *testing.T) {
	for _, payload := range []string{
		`{"tool_name": "Write", "tool_input": {"file_path": ["/x/.claude/a"]}}`,
		`{"tool_name": "Edit", "tool_input": {"file_path": 5}}`,
		`{"tool_name": "Bash", "tool_input": {"command": NaN}}`,
	} {
		if Check([]byte(payload)) == "" {
			t.Errorf("payload %s was allowed; want fail safe", payload)
		}
	}
}

func TestPowerShellToolMatchesBash(t *testing.T) {
	for payload, want := range map[string]string{
		`{"tool_name": "PowerShell", "tool_input": {"command": "git push --force origin main"}}`: patterns[0].reason,
		`{"tool_name": "PowerShell", "tool_input": {"command": "git status"}}`:                   ``,
		`{"tool_name": "PowerShell", "tool_input": {"command": ""}}`:                             ReasonEmpty,
	} {
		if got := Check([]byte(payload)); got != want {
			t.Errorf("payload %s: reason = %q; want %q", payload, got, want)
		}
	}
}

func TestInvalidUTF8IsNeitherWordNorSpace(t *testing.T) {
	for payload, want := range map[string]string{
		"{\"tool_name\": \"Bash\", \"tool_input\": {\"command\": \"\xff\"}}":                    ``,
		"{\"tool_name\": \"Bash\", \"tool_input\": {\"command\": \"echo x |\xfftee .claude\"}}": patterns[5].reason,
		"{\"tool_name\": \"Bash\", \"tool_input\": {\"command\": \"git\xffpush -f\"}}":          ``,
	} {
		if got := Check([]byte(payload)); got != want {
			t.Errorf("%q: reason = %q; want %q", payload, got, want)
		}
	}
}

func TestOutputMatchesPythonBytes(t *testing.T) {
	want := `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "` + ReasonParse + "\"}}\n"
	if got := string(Output("deny", ReasonParse)); got != want {
		t.Fatalf("output = %q; want %q", got, want)
	}
}
