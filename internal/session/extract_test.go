package session

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"testing"
)

func extractLogs(t *testing.T, excerpts bool, logs ...string) map[string]any {
	t.Helper()
	root := t.TempDir()
	var paths []string
	for i, log := range logs {
		path := filepath.Join(root, "secret-client-"+strconv.Itoa(i)+".jsonl")
		if err := os.WriteFile(path, []byte(log+"\n"), 0600); err != nil {
			t.Fatal(err)
		}
		paths = append(paths, path)
	}
	digest, err := Extract(paths, excerpts, 40)
	if err != nil {
		t.Fatal(err)
	}
	if digest["include_excerpts"] != excerpts {
		t.Fatalf("include_excerpts = %v", digest["include_excerpts"])
	}
	checkNoLeaks(t, digest, "secret-client", ".jsonl")
	return digest
}

func checkNoLeaks(t *testing.T, digest map[string]any, forbidden ...string) {
	t.Helper()
	data, err := json.Marshal(digest)
	if err != nil {
		t.Fatal(err)
	}
	for _, value := range forbidden {
		if strings.Contains(string(data), value) {
			t.Errorf("digest leaked %q", value)
		}
	}
}

func TestExtractRedactsExcerpts(t *testing.T) {
	log := `{"role":"user","text":"Run /review-plan with gho_1234567890abcdefghijklmno and sk-proj-abcdefghijklmnopqrstuvwxyz1234 Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk1234567890 API_KEY=supersecretvalue999 from /Users/alice/private/repo https://github.com/acme/secret-repo alice@example.com 192.168.1.42 ` + "```python\\nsecret_logic = 42\\n```" + `"}
{"role":"user","text":"-----BEGIN PRIVATE KEY-----\nMIIEvgIBADANBgkqhkiG9w0BAQEFAASCBKgwggSk\n-----END PRIVATE KEY-----\n{\"api_key\": \"my_live_secret_value_123\", \"token\": \"another_secret_987654\"} github_pat_11ABCDEF1234567890_secretpart1234567890 AKIAIOSFODNN7EXAMPLE Authorization: Basic dXNlcjpzZWNyZXRwYXNzd29yZA=="}
{"role":"user","text":"before -----BEGIN EC PRIVATE KEY-----\nMHcCAQEEIPartialKeyTruncated"}`
	digest := extractLogs(t, true, log)
	checkNoLeaks(t, digest, "gho_1234", "sk-proj-", "eyJhbGci", "supersecretvalue999", "/Users/alice",
		"acme/secret-repo", "alice@example.com", "192.168.1.42", "secret_logic", "MIIEvgIBADAN",
		"my_live_secret_value_123", "another_secret_987654", "github_pat_11ABCDEF", "AKIAIOSFODNN7EXAMPLE",
		"dXNlcjpzZWNyZXRwYXNzd29yZA", "MHcCAQEEIPartial")
	rows := digest["redacted_user_excerpts"].([]map[string]any)
	for i, markers := range [][]string{
		{"GH_TOKEN", "HOME_PATH", "CODE_BLOCK"},
		{"PEM_KEY", "SECRET", "GH_TOKEN", "AWS_KEY", "AUTH_HEADER"},
		{"PEM_KEY"},
	} {
		for _, marker := range markers {
			if !strings.Contains(rows[i]["excerpt"].(string), "<REDACTED_"+marker+">") {
				t.Errorf("excerpt %d missing %s", i, marker)
			}
		}
	}
}

func TestExtractStructuralOnly(t *testing.T) {
	digest := extractLogs(t, false, `{"role":"user","text":"Proprietary prose about /plan-from-issue on /Users/bob/app"}
{"tool":"Bash","exit_code":1,"stderr":"token=mysecretvalue12345 failed on customer payroll table"}
{"tool":"/Users/bob/bin/custom-secret-tool","exit_code":2,"stderr":"boom"}`)
	checkNoLeaks(t, digest, "Proprietary prose", "customer payroll table", "/Users/bob", "custom-secret-tool", "mysecretvalue12345")
	for _, key := range []string{"user_approved_for_hosted_model", "redacted_user_excerpts", "tool_error_excerpts"} {
		if _, ok := digest[key]; ok {
			t.Errorf("unexpected field %s", key)
		}
	}
	if !strings.Contains(digest["disclosure_warning"].(string), "NOT a guarantee") {
		t.Error("missing warning")
	}
	counts := digest["tool_error_counts"].([]map[string]any)
	if len(counts) != 2 || counts[0]["tool"] != "Bash" || counts[1]["tool"] != "unknown" {
		t.Errorf("tool errors = %v", counts)
	}
	checkSkill(t, digest, "plan-from-issue", 1, "session-001")
}

func checkSkill(t *testing.T, digest map[string]any, skill string, mentions int, ids ...string) {
	t.Helper()
	want := map[string]any{skill: map[string]any{"mentions": mentions, "sessions": len(ids), "session_ids": ids}}
	if !reflect.DeepEqual(digest["skill_invocations"], want) {
		t.Errorf("skill_invocations = %v, want %v", digest["skill_invocations"], want)
	}
}

func TestExtractIgnoresPathsAndAssistantTurns(t *testing.T) {
	digest := extractLogs(t, false, `{"role":"user","text":"Inspect /Users/alice/acme-secret-client/payroll-engine and run /review-plan"}
{"role":"assistant","text":"Assistant mentioned /fake-assistant-skill and /etc/secret-path"}`)
	checkSkill(t, digest, "review-plan", 1, "session-001")
	checkNoLeaks(t, digest, "acme-secret-client", "payroll-engine", "fake-assistant-skill", "secret-path")
}

func TestExtractRecurrence(t *testing.T) {
	const first = `{"role":"user","text":"Run /review-plan"}`
	const second = `{"role":"user","text":"Run /review-plan again"}`
	single := extractLogs(t, false, first+"\n"+second)
	checkSkill(t, single, "review-plan", 2, "session-001")
	if !reflect.DeepEqual(single["recurring_skills"], []string{}) {
		t.Errorf("single session recurrence = %v", single["recurring_skills"])
	}
	multi := extractLogs(t, false, first, first)
	checkSkill(t, multi, "review-plan", 2, "session-001", "session-002")
	if !reflect.DeepEqual(multi["recurring_skills"], []string{"review-plan"}) {
		t.Errorf("multi-session recurrence = %v", multi["recurring_skills"])
	}

	optIn := extractLogs(t, true, `{"role":"user","text":"Run /review-plan on /Users/alice/app"}`, second)
	rows := optIn["redacted_user_excerpts"].([]map[string]any)
	if len(rows) != 2 || rows[0]["session_id"] != "session-001" {
		t.Errorf("excerpts = %v", rows)
	}
	checkNoLeaks(t, optIn, "/Users/alice")
}
