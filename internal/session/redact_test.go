package session

import (
	"bytes"
	"encoding/json"
	"math/rand"
	"os/exec"
	"strings"
	"testing"
)

func TestRedactAgainstPython(t *testing.T) {
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Skip("Python reference implementation unavailable")
	}
	corpus := []string{
		"-----BEGIN OPENSSH PRIVATE KEY-----\nfixture\n-----END OPENSSH PRIVATE KEY-----",
		"-----BEGIN PRIVATE KEY-----\nfixture",
		"```\nfixture\n```",
		"VISIBLE_TOKEN=<REDACTED_SECRET> foo_TOKEN='synthetic-value'",
		"AUTH=<REDACTED_X=another-secret'",
		"no whitespace and no matches",
		"/Users/synthetic/project\u0085kept",
		"mailto:person@example.test.invalid.emailx",
		"x@example.test.12x",
		"https://example.test/one.git/two.gitnext",
		"git@example.test:some/repo.git",
		"https://gitlab.com/synthetic/project",
		"\u00b2sk-ABCDEFGHIJKLMNOPQRST \u0301sk-ABCDEFGHIJKLMNOPQRST",
		"sk-ABCDEFGHIJKLMNOPQRST---! sk-ABCDEFGHIJKLMNOPQRSTaé",
		"eyJAAAAAAAAAA.AAAAAAAAAA.AAAAAAAAAA---!",
		strings.Repeat("x", 80<<10) + " PASSWORD=synthetic-tail",
		"PASSWORD=" + strings.Repeat("x", 80<<10),
		strings.Repeat("雪", 239) + "!",
		strings.Repeat("雪", 240) + "!",
	}

	spaces := []string{" ", "\t", "\r\n", "\x1c", "\x1f", "\u0085", "\u00a0", "\u1680", "\u2003", "\u2028", "\u2029", "\u202f", "\u205f", "\u3000"}
	labels := []string{"PASSWORD", "toKen", "paſſword", "Key", "PRİVATE_KEY", "synthıauth", "Bearer", "bAſİC"}
	secrets := []string{
		"synthetic-token", "ghp_0123456789abcdefghijk",
		"github_pat_0123456789abcdefghijk", "AKIA0000000000000000",
		"sk-ant-ABCDEFGHIJKLMNOPQRST---", "eyJAAAAAAAAAA.AAAAAAAAAA.AAAAAAAAAA",
		"user@example.test", "١٢.३.４.9", "abcdefghijkİ", "<REDACTED_TOKEN=abcabc",
		"\"synthetic-token\"", "/home/synthetic/project",
	}
	boundaries := []string{"", "?", "_", "-", "é", "雪", "⁵", "\u0301", "💡", "٠", " ", "\n"}
	rng := rand.New(rand.NewSource(72))
	for range 2500 {
		label := labels[rng.Intn(len(labels))]
		separator := spaces[rng.Intn(len(spaces))]
		if label != "Bearer" && label != "bAſİC" {
			separator += []string{"=", ":"}[rng.Intn(2)] + spaces[rng.Intn(len(spaces))]
		}
		before := boundaries[rng.Intn(len(boundaries))]
		after := boundaries[rng.Intn(len(boundaries))]
		secret := secrets[rng.Intn(len(secrets))]
		corpus = append(corpus, before+label+separator+secret+after+" visible "+before+secret+after)
	}

	input, err := json.Marshal(corpus)
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(python, "-c", `
import json
import runpy
import sys
redact = runpy.run_path("../../scripts/extract-session-signals.py")["redact_text"]
json.dump([redact(text) for text in json.load(sys.stdin)], sys.stdout)
`)
	cmd.Stdin = bytes.NewReader(input)
	output, err := cmd.Output()
	if err != nil {
		t.Fatal(err)
	}
	var expected []string
	if err := json.Unmarshal(output, &expected); err != nil {
		t.Fatal(err)
	}
	if len(expected) != len(corpus) {
		t.Fatalf("Python oracle returned %d results for %d samples", len(expected), len(corpus))
	}
	mismatches := 0
	for i, text := range corpus {
		if got := redact(text, 240); got != expected[i] {
			t.Errorf("case %d: Go %q, Python %q", i, got, expected[i])
			mismatches++
			if mismatches == 10 {
				break
			}
		}
	}
}

func TestRedactLongRejectedEmailCandidate(t *testing.T) {
	localPart := strings.Repeat("x-", 40<<10)
	// The first candidate has no word boundary after its suffix. Searching all
	// shorter local parts would check the same suffix and take quadratic time.
	input := localPart + "@example.testé user@example.test"
	want := localPart + "@example.testé <REDACTED_EMAIL>"
	if got := redact(input, len(want)); got != want {
		t.Error("redaction failed after a long rejected email candidate")
	}
}
