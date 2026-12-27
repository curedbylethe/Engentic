package install

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"unicode/utf8"
)

func strPtr(s string) *string { return &s }

func TestManagedBlockMergeAndStripParity(t *testing.T) {
	rules := "# Rule one\n\n# Rule two\n"

	t.Run("empty creates LF block", func(t *testing.T) {
		merged, err := MergeManagedBlock(nil, rules)
		if err != nil {
			t.Fatal(err)
		}
		want := RenderManagedBlock(rules) + "\n"
		if merged != want {
			t.Fatalf("got %q, want %q", merged, want)
		}
		stripped, had, err := StripManagedBlock(merged)
		if err != nil || !had || stripped != "" {
			t.Fatalf("strip = (%q, %v, %v), want (\"\", true, nil)", stripped, had, err)
		}
	})

	t.Run("CRLF preservation and strip", func(t *testing.T) {
		original := "# Personal instructions\r\n\r\nKeep this text.  \r\n\r\n\r\n"
		merged, err := MergeManagedBlock(&original, rules)
		if err != nil {
			t.Fatal(err)
		}
		if !strings.HasPrefix(merged, original) {
			t.Fatalf("merged did not preserve original prefix: %q", merged)
		}
		if strings.Contains(strings.ReplaceAll(merged, "\r\n", ""), "\n") {
			t.Fatalf("bare LF introduced in CRLF file: %q", merged)
		}
		stripped, had, err := StripManagedBlock(merged)
		if err != nil || !had {
			t.Fatalf("strip = (%q, %v, %v)", stripped, had, err)
		}
		want := strings.TrimRight(original, "\r\n") + "\r\n"
		if stripped != want {
			t.Fatalf("stripped = %q, want %q", stripped, want)
		}
	})

	t.Run("middle block preserves surrounding blank lines", func(t *testing.T) {
		before := "# Top\r\n\r\n\r\n"
		after := "\r\n\r\nBottom.  \r\n"
		legacy := before + ManagedStart + "\r\nold\r\n" + ManagedEnd + "\r\n" + after
		merged, err := MergeManagedBlock(&legacy, rules)
		if err != nil {
			t.Fatal(err)
		}
		if !strings.HasPrefix(merged, before+ManagedStart+"\r\n") || !strings.HasSuffix(merged, ManagedEnd+"\r\n"+after) {
			t.Fatalf("unexpected merged middle block: %q", merged)
		}
		stripped, had, err := StripManagedBlock(merged)
		if err != nil || !had || stripped != before+after {
			t.Fatalf("stripped = %q (had=%v, err=%v), want %q", stripped, had, err, before+after)
		}
	})

	t.Run("whitespace-only user file preserves whitespace", func(t *testing.T) {
		original := "\t \r\n\r\n"
		merged, err := MergeManagedBlock(&original, rules)
		if err != nil {
			t.Fatal(err)
		}
		stripped, had, err := StripManagedBlock(merged)
		if err != nil || !had || stripped != original {
			t.Fatalf("stripped = %q (had=%v, err=%v), want %q", stripped, had, err, original)
		}
	})

	t.Run("malformed delimiters rejected", func(t *testing.T) {
		cases := []string{
			"user\n" + ManagedStart + "\nunclosed\n",
			"user\n" + ManagedEnd + "\n" + ManagedStart + "\n",
			ManagedStart + "\na\n" + ManagedEnd + "\n" + ManagedStart + "\nb\n" + ManagedEnd + "\n",
			"prefix " + ManagedStart + "\na\n" + ManagedEnd + "\n",
			ManagedStart + "\na\n" + ManagedEnd + " suffix\n",
		}
		for _, tc := range cases {
			if _, err := MergeManagedBlock(&tc, rules); err == nil {
				t.Errorf("expected error for malformed input %q", tc)
			}
		}
	})
}

func TestLocateManagedBlockLineEndings(t *testing.T) {
	for _, eol := range []string{"\n", "\r", "\r\n"} {
		prefix := "user\u2028text" + eol
		block := "\t" + ManagedStart + " " + eol + "body" + eol + " " + ManagedEnd + "\t"
		for _, suffix := range []string{"", eol + "after"} {
			text := prefix + block + suffix
			start, end, found, err := LocateManagedBlock(text)
			if err != nil || !found || start != len(prefix) || end != len(prefix)+len(block) {
				t.Errorf("LocateManagedBlock(%q) = (%d, %d, %v, %v), want (%d, %d, true, nil)",
					text, start, end, found, err, len(prefix), len(prefix)+len(block))
			}
		}
	}

	for _, sep := range []string{"\v", "\f", "\x1c", "\x1d", "\x1e", "\u0085", "\u2028", "\u2029"} {
		for _, tc := range []struct{ text, marker string }{
			{"user" + sep + ManagedStart + "\nbody\n" + ManagedEnd + "\n", "start"},
			{sep + ManagedStart + "\nbody\n" + ManagedEnd + "\n", "start"},
			{ManagedStart + "\nbody\n" + ManagedEnd + sep + "\n", "end"},
		} {
			_, _, found, err := LocateManagedBlock(tc.text)
			want := "Malformed engentic " + tc.marker + " delimiter: must occupy its own line"
			if found || err == nil || err.Error() != want {
				t.Errorf("LocateManagedBlock(%q) found = %v, err = %v, want %q", tc.text, found, err, want)
			}
		}
	}

	if _, _, found, err := LocateManagedBlock(ManagedStart + "\n\xff\n" + ManagedEnd); found || err == nil || err.Error() != "invalid UTF-8 in text" {
		t.Errorf("invalid UTF-8: found = %v, err = %v", found, err)
	}
}

func FuzzManagedBlockRoundTrip(f *testing.F) {
	seeds := []string{
		"",
		"hello",
		"hello\n",
		"hello\n\n",
		"hello\r\n\r\n",
		"hello\rworld\r",
		"\t \r\n\r\n",
		"a\u2028b\u2029c\x1cd\n",
		"# top\r\n\r\nkeep  \r\n",
	}
	for _, s := range seeds {
		f.Add(s)
	}
	rules := "# Core\n\nDo good work.\n"
	f.Fuzz(func(t *testing.T, userText string) {
		if !utf8.ValidString(userText) {
			return
		}
		if strings.Contains(userText, ManagedStart) || strings.Contains(userText, ManagedEnd) {
			return
		}
		merged, err := MergeManagedBlock(&userText, rules)
		if err != nil {
			t.Fatalf("MergeManagedBlock(%q): %v", userText, err)
		}
		// Idempotent on second merge.
		merged2, err := MergeManagedBlock(&merged, rules)
		if err != nil {
			t.Fatalf("second MergeManagedBlock: %v", err)
		}
		if merged2 != merged {
			t.Fatalf("merge not idempotent: %q != %q", merged2, merged)
		}
		// User prefix bytes are preserved verbatim.
		if !strings.HasPrefix(merged, userText) {
			t.Fatalf("user bytes lost: %q not prefix of %q", userText, merged)
		}
		// Strip removes the block cleanly and leaves no delimiters.
		stripped, had, err := StripManagedBlock(merged)
		if err != nil || !had {
			t.Fatalf("StripManagedBlock(%q) = (%q, %v, %v)", merged, stripped, had, err)
		}
		if strings.Contains(stripped, ManagedStart) || strings.Contains(stripped, ManagedEnd) {
			t.Fatalf("delimiters remained after strip: %q", stripped)
		}
		if pyTrimSpace(userText) == "" {
			if userText == "" && stripped != "" {
				t.Fatalf("empty input left %q", stripped)
			}
			if userText != "" && !strings.HasPrefix(stripped, userText) {
				t.Fatalf("whitespace input %q became %q", userText, stripped)
			}
		} else {
			wantPrefix := strings.TrimRight(userText, "\r\n")
			if !strings.HasPrefix(stripped, wantPrefix) {
				t.Fatalf("stripped %q lost prefix %q (original %q)", stripped, wantPrefix, userText)
			}
		}
	})
}

func TestBuildUnifiedDiffHidesUnrelatedLinesByDefault(t *testing.T) {
	before := "# Personal\nSECRET_NOTE=keep-private\n"
	after, err := MergeManagedBlock(&before, "# Core\n")
	if err != nil {
		t.Fatal(err)
	}
	shortDiff := BuildUnifiedDiff("CLAUDE.md", before, after, false)
	if !strings.Contains(shortDiff, ManagedStart) {
		t.Fatalf("diff missing managed start: %q", shortDiff)
	}
	if strings.Contains(shortDiff, "SECRET_NOTE=keep-private") {
		t.Fatalf("default 0-context diff leaked unrelated user line: %q", shortDiff)
	}
	fullDiff := BuildUnifiedDiff("CLAUDE.md", before, after, true)
	if !strings.Contains(fullDiff, "SECRET_NOTE=keep-private") {
		t.Fatalf("full diff missing context line: %q", fullDiff)
	}
}

func TestOwnershipManifestVersionGuard(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "ownership.json")
	for _, raw := range []string{
		`{"version":1,"managed_files":{},"managed_symlinks":{}}`,
		`{"version":2,"managed_files":{},"managed_symlinks":{}}`,
	} {
		if err := os.WriteFile(path, []byte(raw), 0o600); err != nil {
			t.Fatal(err)
		}
		if _, err := LoadOwnershipManifest(path, "", false); err != nil {
			t.Fatalf("expected compatible manifest %s to load, got %v", raw, err)
		}
	}
	if err := os.WriteFile(path, []byte(`{"version":3,"managed_files":{},"managed_symlinks":{}}`), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := LoadOwnershipManifest(path, "/repo", false)
	var newerErr *NewerOwnershipManifestError
	if !errors.As(err, &newerErr) {
		t.Fatalf("expected NewerOwnershipManifestError, got %v", err)
	}
	if !strings.Contains(err.Error(), "version 3") || !strings.Contains(err.Error(), "version 2") {
		t.Fatalf("unexpected error text: %v", err)
	}
	m, err := LoadOwnershipManifest(path, "/repo", true)
	if err != nil {
		t.Fatalf("read-only load failed on newer manifest: %v", err)
	}
	if m.ManagedFiles == nil || m.ManagedSymlinks == nil {
		t.Fatalf("expected initialized maps: %+v", m)
	}
}

func TestNormalizeManifestSymlinksLegacy(t *testing.T) {
	raw := map[string]any{
		"removed_symlinks": []any{
			map[string]any{"path": "/a/link", "link_target": "/old", "removed": true},
		},
		"created_symlinks": []any{
			map[string]any{"path": "/a/link", "link_target": "/new", "created": true},
		},
	}
	recs, err := NormalizeManifestSymlinks(raw)
	if err != nil {
		t.Fatal(err)
	}
	if len(recs) != 1 || recs[0].Path != "/a/link" || *recs[0].BeforeTarget != "/old" || *recs[0].AfterTarget != "/new" || !recs[0].Applied {
		t.Fatalf("unexpected normalized legacy record: %+v", recs)
	}
}

func TestParseBackupTimestampOrdering(t *testing.T) {
	a := ParseBackupTimestamp("20260101T000000_000000Z")
	b := ParseBackupTimestamp("20260101T000000_000000Z_2")
	c := ParseBackupTimestamp("20260101T000000_000000Z_10")
	if !b.GreaterThan(a) || !c.GreaterThan(b) {
		t.Fatalf("ordering broken: a=%+v b=%+v c=%+v", a, b, c)
	}
}
