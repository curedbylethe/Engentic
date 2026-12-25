package session

import (
	"encoding/json"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRedactAgainstPython(t *testing.T) {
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
		"address: ١٢.३.４.9",
		"https://gitlab.com/synthetic/project",
		"sk-ABCDEFGHIJKLMNOPQRST---! sk-ABCDEFGHIJKLMNOPQRSTa.",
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
		"user@example.test", "192.0.2.10", "abcdefghijkİ", "<REDACTED_TOKEN=abcabc",
		"\"synthetic-token\"", "/home/synthetic/project",
	}
	boundaries := []string{"", "?", "_", "-", "\u0301", "💡", " ", "\n"}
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

	exactCases := len(corpus)
	var probes []string
	for _, neighbor := range []string{"é", "雪", "⁵", "٠", "\u1c89", "\U00010940", "\U00011f04"} {
		for _, secret := range []string{"synthetic-token", "ghp_0123456789abcdefghijk", "sk-ABCDEFGHIJKLMNOPQRST", "user@example.test"} {
			probe := secret
			if secret == "synthetic-token" {
				probe = "PASSWORD=" + secret
			}
			corpus = append(corpus, neighbor+probe, probe+neighbor)
			probes = append(probes, secret, secret)
		}
	}

	output, err := os.ReadFile(filepath.Join("testdata", "python_redact_goldens.json"))
	if err != nil {
		t.Fatal(err)
	}
	var expected []string
	if err := json.Unmarshal(output, &expected); err != nil {
		t.Fatal(err)
	}
	if len(expected) != len(corpus) {
		t.Fatalf("Python golden fixture has %d results for %d samples", len(expected), len(corpus))
	}
	mismatches := 0
	for i, text := range corpus {
		got := redact(text, 240)
		if i >= exactCases {
			probe := probes[i-exactCases]
			if !strings.Contains(expected[i], probe) && strings.Contains(got, probe) {
				t.Errorf("case %d retained a probe that Python redacted: %q", i, got)
			}
			continue
		}
		if got != expected[i] {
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
	input := localPart + "@example.test9 user@example.test"
	want := localPart + "@example.test9 <REDACTED_EMAIL>"
	if got := redact(input, len(want)); got != want {
		t.Error("redaction failed after a long rejected email candidate")
	}
}

func TestRedactUnicodeBoundaryAcrossVersions(t *testing.T) {
	// U+10940 is a letter in Go's Unicode 17 tables. Older Python tables
	// classify it as unassigned, so their word boundary matches this token.
	const token = "sk-ABCDEFGHIJKLMNOPQRST"
	if got := redact("\U00010940"+token+" "+token+"\U00010940", 240); strings.Contains(got, token) {
		t.Errorf("Unicode version change prevented redaction: %q", got)
	}
}

func TestRedactLongRejectedRepoCandidates(t *testing.T) {
	input := strings.Repeat("https://example.test/"+strings.Repeat(".gitx", 100), 25)
	input += " https://example.test/synthetic.git!"
	got := redact(input, len(input))
	if !strings.HasSuffix(got, " <REDACTED_REPO_URL>!") || strings.Count(got, "<REDACTED_REPO_URL>") != 1 {
		t.Error("redaction failed after repeated non-matching repository suffixes")
	}
}

func TestRedactAdditionalKeyFormats(t *testing.T) {
	keys := []struct{ prefix, tail, label string }{
		{"xoxb", "-" + strings.Repeat("12", 8), "SLACK_TOKEN"},
		{"AI", "za" + strings.Repeat("A", 35), "GOOGLE_KEY"},
		{"npm", "_" + strings.Repeat("n", 36), "NPM_TOKEN"},
		{"sk_live", "_" + strings.Repeat("s", 24), "STRIPE_KEY"},
		{"glpat", "-" + strings.Repeat("g", 20), "GITLAB_TOKEN"},
	}
	for _, key := range keys {
		t.Run(key.label, func(t *testing.T) {
			for _, context := range []string{"%s", "`%s`", "**%s**", "(%s)", "|%s|", "%s,", "%s.", "'%s'", "key %s value"} {
				input := fmt.Sprintf(context, key.prefix+key.tail)
				want := fmt.Sprintf(context, "<REDACTED_"+key.label+">")
				if got := redact(input, 1000); got != want {
					t.Errorf("context %q: got %q, want %q", context, got, want)
				}
			}
		})
	}
}
