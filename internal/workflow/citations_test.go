package workflow

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func citationTestRepo(t *testing.T) (string, string) {
	t.Helper()
	repo := filepath.Join(t.TempDir(), "checkout")
	identityTestGit(t, "init", "-q", repo)
	module := filepath.Join(repo, "src", "mod.py")
	if err := os.MkdirAll(filepath.Dir(module), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(module, []byte("one\ntwo\nthree\n"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(repo, "src", "cr.txt"), []byte("first\rsecond\r"), 0644); err != nil {
		t.Fatal(err)
	}
	identityTestGit(t, "-C", repo, "-c", "user.name=Tester", "-c", "user.email=t@example.invalid",
		"add", ".")
	identityTestGit(t, "-C", repo, "-c", "user.name=Tester", "-c", "user.email=t@example.invalid",
		"commit", "-qm", "fixture")
	out, err := execOutput(t, repo, "rev-parse", "HEAD")
	if err != nil {
		t.Fatal(err)
	}
	return repo, strings.TrimSpace(out)
}

func execOutput(t *testing.T, repo string, args ...string) (string, error) {
	t.Helper()
	command := exec.Command("git", append([]string{"-C", repo}, args...)...)
	output, err := command.Output()
	return string(output), err
}

func citationReport(t *testing.T, body string) string {
	t.Helper()
	report := filepath.Join(t.TempDir(), "report.md")
	if err := os.WriteFile(report, []byte(body), 0644); err != nil {
		t.Fatal(err)
	}
	return report
}

func runVerify(t *testing.T, report string, specs ...string) (int, string) {
	t.Helper()
	checkouts, err := ParseCheckouts(specs)
	if err != nil {
		t.Fatal(err)
	}
	var stdout, stderr bytes.Buffer
	code := VerifyCitations(report, checkouts, &stdout, &stderr)
	return code, stdout.String() + stderr.String()
}

func TestCitationBareHeaderIgnored(t *testing.T) {
	text := "Sources: example/lib@abcdef1234\nSee example/lib@abcdef1234:src/mod.py#L2-L3.\n"
	citations := FindCitations(text)
	if len(citations) != 1 {
		t.Fatalf("expected 1 citation, got %d", len(citations))
	}
	got := citations[0]
	if got.Repo != "example/lib" || got.Path != "src/mod.py" || got.SHA != "abcdef1234" {
		t.Fatalf("unexpected citation %+v", got)
	}
	if got.Start == nil || *got.Start != 2 || got.End == nil || *got.End != 3 {
		t.Fatalf("unexpected range %+v", got)
	}
}

func TestCitationValidRangePasses(t *testing.T) {
	repo, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/mod.py#L2-L3\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 0 {
		t.Fatalf("expected pass, got %d: %s", code, output)
	}
	if !strings.Contains(output, "1 checked (0 failed)") {
		t.Fatalf("unexpected summary: %s", output)
	}
}

func TestCitationNonbreakingSpaceAfterPathPasses(t *testing.T) {
	repo, sha := citationTestRepo(t)
	text := "example/lib@" + sha + ":src/mod.py\u00A0next\n"
	citations := FindCitations(text)
	if len(citations) != 1 {
		t.Fatalf("expected 1 citation, got %d", len(citations))
	}
	if citations[0].Path != "src/mod.py" || citations[0].Label() != "example/lib@"+sha+":src/mod.py" {
		t.Fatalf("unexpected citation %+v label %q", citations[0], citations[0].Label())
	}
	report := citationReport(t, text)
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 0 {
		t.Fatalf("expected pass, got %d: %s", code, output)
	}
	if !strings.Contains(output, "1 checked (0 failed)") {
		t.Fatalf("unexpected summary: %s", output)
	}
}

func TestCitationUnicodeSpaceBetweenCitationsFindsBoth(t *testing.T) {
	sha := "abcdef1234"
	for _, sep := range []string{"\u00A0", "\v", "\u2028"} {
		text := "example/lib@" + sha + ":src/mod.py" + sep + "example/lib@" + sha + ":missing.txt#L1"
		citations := FindCitations(text)
		if len(citations) != 2 {
			t.Fatalf("sep %q: expected 2 citations, got %d: %+v", sep, len(citations), citations)
		}
		if citations[0].Path != "src/mod.py" || citations[0].Start != nil || citations[0].End != nil {
			t.Fatalf("sep %q: unexpected first citation %+v", sep, citations[0])
		}
		if citations[1].Path != "missing.txt" {
			t.Fatalf("sep %q: unexpected second path %+v", sep, citations[1])
		}
		if citations[1].Start == nil || *citations[1].Start != 1 || citations[1].End != nil {
			t.Fatalf("sep %q: unexpected second line range %+v", sep, citations[1])
		}
		if want := "example/lib@" + sha + ":missing.txt#L1"; citations[1].Label() != want {
			t.Fatalf("sep %q: second label %q, want %q", sep, citations[1].Label(), want)
		}
	}
}

func TestCitationUnicodeSpaceSecondMissingCitationFailsVerify(t *testing.T) {
	repo, sha := citationTestRepo(t)
	for _, sep := range []string{"\u00A0", "\v", "\u2028"} {
		text := "example/lib@" + sha + ":src/mod.py" + sep + "example/lib@" + sha + ":missing.txt#L1\n"
		report := citationReport(t, text)
		code, output := runVerify(t, report, "example/lib="+repo)
		if code != 1 {
			t.Fatalf("sep %q: expected failure, got %d: %s", sep, code, output)
		}
		if !strings.Contains(output, "missing.txt") {
			t.Fatalf("sep %q: output does not mention missing.txt: %s", sep, output)
		}
		if !strings.Contains(output, "2 checked (1 failed), 0 unchecked, 2 total") {
			t.Fatalf("sep %q: unexpected summary: %s", sep, output)
		}
	}
}

func TestCitationCROnlyFileLinePasses(t *testing.T) {
	repo, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/cr.txt#L2\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 0 {
		t.Fatalf("expected pass, got %d: %s", code, output)
	}
	if !strings.Contains(output, "1 checked (0 failed)") {
		t.Fatalf("unexpected summary: %s", output)
	}
}

func TestCitationMissingFileFails(t *testing.T) {
	repo, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/nope.py#L1\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 1 {
		t.Fatalf("expected failure, got %d: %s", code, output)
	}
	if !strings.Contains(output, "cannot read src/nope.py") {
		t.Fatalf("unexpected output: %s", output)
	}
}

func TestCitationOutOfRangeLineFails(t *testing.T) {
	repo, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/mod.py#L2-L99\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 1 {
		t.Fatalf("expected failure, got %d: %s", code, output)
	}
	if !strings.Contains(output, "line 99 is past the end of the file (3 lines)") {
		t.Fatalf("unexpected output: %s", output)
	}
}

func TestCitationMissingCheckoutIsUnchecked(t *testing.T) {
	_, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/mod.py#L1\n")
	code, output := runVerify(t, report)
	if code != 0 {
		t.Fatalf("expected pass, got %d: %s", code, output)
	}
	if !strings.Contains(output, "unchecked") {
		t.Fatalf("unexpected output: %s", output)
	}
}

func TestCitationPathWithPlusIsNotTruncated(t *testing.T) {
	repo, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/mod.py+missing#L99\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 1 {
		t.Fatalf("expected failure, got %d: %s", code, output)
	}
	if !strings.Contains(output, "src/mod.py+missing") {
		t.Fatalf("unexpected output: %s", output)
	}
}

func TestCitationZeroLineFails(t *testing.T) {
	repo, sha := citationTestRepo(t)
	report := citationReport(t, "example/lib@"+sha+":src/mod.py#L0\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 1 {
		t.Fatalf("expected failure, got %d: %s", code, output)
	}
}

func TestCitationMissingRevisionIsUnchecked(t *testing.T) {
	repo, _ := citationTestRepo(t)
	report := citationReport(t, "example/lib@0000000000000000000000000000000000000000:src/mod.py#L1\n")
	code, output := runVerify(t, report, "example/lib="+repo)
	if code != 0 {
		t.Fatalf("expected pass, got %d: %s", code, output)
	}
	if !strings.Contains(output, "unchecked") {
		t.Fatalf("unexpected output: %s", output)
	}
}

func TestCitationOverflowingLineFails(t *testing.T) {
	repo, sha := citationTestRepo(t)
	overflow := "#L99999999999999999999999"
	for _, fragment := range []string{overflow, "#L1-L99999999999999999999999"} {
		report := citationReport(t, "example/lib@"+sha+":src/mod.py"+fragment+"\n")
		code, output := runVerify(t, report, "example/lib="+repo)
		if code != 1 {
			t.Fatalf("%s: expected failure, got %d: %s", fragment, code, output)
		}
		if !strings.Contains(output, "is past the end of the file") {
			t.Fatalf("%s: unexpected output: %s", fragment, output)
		}
	}
}

func TestVerifyCitationsRejectsMissingReportAndCheckout(t *testing.T) {
	var stdout, stderr bytes.Buffer
	if code := VerifyCitations(filepath.Join(t.TempDir(), "absent.md"), nil, &stdout, &stderr); code != 2 {
		t.Fatalf("expected exit 2, got %d", code)
	}
	if _, err := ParseCheckouts([]string{"example/lib"}); err == nil {
		t.Fatal("expected an error for a checkout without a path")
	}
}
