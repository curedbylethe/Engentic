package initproj

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestPublishOverlay(t *testing.T) {
	for _, scenario := range []struct {
		name      string
		reason    string
		wantBytes string
	}{
		{name: "writes exact bytes", wantBytes: "workflow\n"},
		{name: "preserves concurrent destination", reason: "destination-created", wantBytes: "concurrent\n"},
		{name: "cleans up after directory swap", reason: "unsafe-path"},
		{name: "preserves replacement file after directory swap", reason: "unsafe-path", wantBytes: "replacement\n"},
	} {
		t.Run(scenario.name, func(t *testing.T) {
			base := t.TempDir()
			entry := filepath.Join(base, ".agents")
			moved := filepath.Join(base, "moved")
			outside := t.TempDir()
			if err := os.Mkdir(entry, 0o755); err != nil {
				t.Fatal(err)
			}
			repo, err := os.OpenRoot(base)
			if err != nil {
				t.Fatal(err)
			}
			defer repo.Close()
			agents, err := repo.OpenRoot(".agents")
			if err != nil {
				t.Fatal(err)
			}
			defer agents.Close()

			link := func(source, destination string) error {
				if scenario.reason == "destination-created" {
					if err := agents.WriteFile(destination, []byte("concurrent\n"), 0o644); err != nil {
						t.Fatal(err)
					}
				}
				if err := agents.Link(source, destination); err != nil {
					return err
				}
				if scenario.reason == "unsafe-path" {
					if scenario.wantBytes != "" {
						if err := agents.Remove(destination); err != nil {
							t.Fatal(err)
						}
						if err := agents.WriteFile(destination, []byte(scenario.wantBytes), 0o644); err != nil {
							t.Fatal(err)
						}
					}
					if err := os.Rename(entry, moved); err != nil {
						t.Fatal(err)
					}
					linkTestDirectory(t, entry, outside)
				}
				return nil
			}
			if got := publishOverlay(repo, agents, []byte("workflow\n"), link); got != scenario.reason {
				t.Fatalf("reason = %q, want %q", got, scenario.reason)
			}
			if scenario.reason == "unsafe-path" {
				contents, err := os.ReadDir(outside)
				if err != nil || len(contents) != 0 {
					t.Fatalf("symlink target contents = %v, error = %v", contents, err)
				}
				entry = moved
			}
			contents, err := os.ReadDir(entry)
			if err != nil {
				t.Fatal(err)
			}
			if scenario.wantBytes == "" {
				if len(contents) != 0 {
					t.Fatalf("directory contents = %v, want empty", contents)
				}
				return
			}
			if len(contents) != 1 || contents[0].Name() != "workflow.md" {
				t.Fatalf("directory contents = %v, want only workflow.md", contents)
			}
			got, err := os.ReadFile(filepath.Join(entry, "workflow.md"))
			if err != nil || string(got) != scenario.wantBytes {
				t.Fatalf("workflow bytes = %q, error = %v, want %q", got, err, scenario.wantBytes)
			}
			if scenario.reason == "" {
				info, err := contents[0].Info()
				if err != nil {
					t.Fatal(err)
				}
				want := fs.FileMode(0o644)
				if runtime.GOOS == "windows" {
					want = 0o666
				}
				if got := info.Mode().Perm(); got != want {
					t.Fatalf("workflow mode = %04o, want %04o", got, want)
				}
			}
		})
	}
}

func TestApplyRefusalOrder(t *testing.T) {
	root := t.TempDir()
	proposal, err := BuildProposal(root, nil)
	if err != nil {
		t.Fatal(err)
	}
	proposalBytes, err := json.Marshal(proposal)
	if err != nil {
		t.Fatal(err)
	}
	proposalPath := filepath.Join(t.TempDir(), "proposal.json")
	writeProposal := func(raw []byte) {
		t.Helper()
		if err := os.WriteFile(proposalPath, raw, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	assertRefused := func(want string, wantSHA any) {
		t.Helper()
		result, created := ApplyProposal(proposalPath, root)
		if created || result["status"] != "refused" || result["reason"] != want || result["overlay_sha256"] != wantSHA {
			t.Fatalf("result = %v, created = %v, want refusal %q", result, created, want)
		}
	}

	for _, raw := range []string{"{", "[]"} {
		writeProposal([]byte(raw))
		assertRefused("parse-error", nil)
	}
	writeProposal(proposalBytes)
	agents := filepath.Join(root, ".agents")
	assertRefused("no-overlay", nil)
	if _, err := os.Lstat(agents); !errors.Is(err, fs.ErrNotExist) {
		t.Fatalf(".agents exists after refusal: %v", err)
	}

	if err := os.WriteFile(agents, []byte("existing file"), 0o600); err != nil {
		t.Fatal(err)
	}
	assertRefused("unsafe-path", nil)
	if err := os.Remove(agents); err != nil {
		t.Fatal(err)
	}

	sibling := filepath.Join(root, "sibling")
	if err := os.Mkdir(sibling, 0o755); err != nil {
		t.Fatal(err)
	}
	linkTestDirectory(t, agents, sibling)
	manifest := filepath.Join(root, "go.mod")
	if err := os.WriteFile(manifest, []byte("module example.org/project\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	assertRefused("evidence-stale", nil)
	if err := os.Remove(manifest); err != nil {
		t.Fatal(err)
	}
	assertRefused("unsafe-path", nil)
	if err := os.Remove(agents); err != nil {
		t.Fatal(err)
	}

	if err := os.Mkdir(agents, 0o755); err != nil {
		t.Fatal(err)
	}
	workflow := filepath.Join(agents, "workflow.md")
	if runtime.GOOS == "windows" {
		linkTestDirectory(t, workflow, sibling)
	} else if err := os.Symlink("missing", workflow); err != nil {
		t.Fatal(err)
	}
	wantTarget, err := os.Readlink(workflow)
	if err != nil {
		t.Fatal(err)
	}
	assertRefused("overlay-exists", nil)
	if got, err := os.Readlink(workflow); err != nil || got != wantTarget {
		t.Fatalf("workflow link = %q, error = %v, want %q", got, err, wantTarget)
	}

	overlayPath := filepath.Join(t.TempDir(), "reviewed.md")
	if err := os.WriteFile(overlayPath, []byte("# Reviewed\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	prepared, problems := PrepareProposal(proposalPath, overlayPath)
	if len(problems) != 0 {
		t.Fatal(problems)
	}
	overlay := prepared["overlay"].(map[string]any)
	assertDigestMismatch := func() {
		t.Helper()
		raw, err := json.Marshal(prepared)
		if err != nil {
			t.Fatal(err)
		}
		writeProposal(raw)
		assertRefused("digest-mismatch", overlay["sha256"])
	}
	reviewed := overlay["text"]
	overlay["text"] = "# Changed\n"
	assertDigestMismatch()
	overlay["text"] = reviewed
	prepared["proposal_digest"] = strings.Repeat("0", 64)
	assertDigestMismatch()
}

func TestApplyProposalWithReplacementCharacterAndExtension(t *testing.T) {
	root := t.TempDir()
	proposal, err := BuildProposal(root, nil)
	if err != nil {
		t.Fatal(err)
	}
	const reviewed = "# Review \uFFFD\n"
	overlay := map[string]any{"text": reviewed}
	proposal["status"] = "proposed"
	proposal["overlay"] = overlay
	proposal["Overlay"] = 123
	overlaySHA, digest, err := computeDigests(proposal)
	if err != nil {
		t.Fatal(err)
	}
	overlay["sha256"] = overlaySHA
	proposal["proposal_digest"] = digest
	raw, err := json.Marshal(proposal)
	if err != nil {
		t.Fatal(err)
	}
	proposalPath := filepath.Join(t.TempDir(), "proposal.json")
	if err := os.WriteFile(proposalPath, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	if result, created := ApplyProposal(proposalPath, root); !created {
		t.Fatalf("valid proposal refused: %v", result)
	}
	got, err := os.ReadFile(filepath.Join(root, ".agents", "workflow.md"))
	if err != nil || string(got) != reviewed {
		t.Fatalf("workflow bytes = %q, error = %v", got, err)
	}
}
