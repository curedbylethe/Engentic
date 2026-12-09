package initproj

import (
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"testing"
)

func writeDiscoveryFile(t *testing.T, root, rel, content string) {
	t.Helper()
	name := filepath.Join(root, rel)
	if err := os.MkdirAll(filepath.Dir(name), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(name, []byte(content), 0600); err != nil {
		t.Fatal(err)
	}
}

func TestDiscoverProposalCandidates(t *testing.T) {
	root := t.TempDir()
	files := map[string]string{
		".github/workflows/check.yml": "steps:\n- run: 'go test   ./...'\n- run: PRIVATE_INLINE_COMMAND\n",
		"AGENTS.md":                   "Use feat/ branches and Conventional Commits.\n",
		"README.md":                   "Contribute with fix/ branches.\n",
		"go.mod":                      "module example.org/project\n",
		"go.work":                     "go 1.26\nuse (\n .\n)\n",
		"package.json":                `{"workspaces":["packages/*"],"packageManager":"pnpm@9","scripts":{"test":"example","build":"example"}}`,
		"tools/pyproject.toml":        "[tool.ruff]\n[tool.pytest.ini_options]\n",
	}
	for rel, content := range files {
		writeDiscoveryFile(t, root, rel, content)
	}
	proposal, err := BuildProposal(root, nil)
	if err != nil {
		t.Fatal(err)
	}
	wantCommands := []string{"go test ./...", "go test ./...", "pnpm test", "pnpm run build", "pytest", "ruff check ."}
	candidates := proposal["candidates"].(map[string]any)
	var gotCommands []string
	for _, candidate := range candidates["verification"].([]map[string]any) {
		gotCommands = append(gotCommands, candidate["command"].(string))
	}
	if !reflect.DeepEqual(gotCommands, wantCommands) {
		t.Fatalf("verification commands = %v, want %v", gotCommands, wantCommands)
	}
	wantPrefixes := []map[string]any{{"prefix": "feat/", "source": "AGENTS.md"}}
	if !reflect.DeepEqual(candidates["branch_prefixes"], wantPrefixes) {
		t.Fatalf("branch prefixes = %v, want %v", candidates["branch_prefixes"], wantPrefixes)
	}
	conflicts := proposal["conflicts"].([]map[string]any)
	if len(conflicts) != 1 || conflicts[0]["detail"] != "Multiple ecosystems detected (go, javascript, python)." {
		t.Fatalf("unexpected conflicts %v", conflicts)
	}
	if proposal["overlay"] != nil || proposal["status"] != "no-overlay-needed" {
		t.Fatalf("unidentified repo returned overlay %v", proposal["overlay"])
	}
}

func TestDiscoverProposalForgeMismatch(t *testing.T) {
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git missing")
	}
	root := t.TempDir()
	for _, args := range [][]string{{"init", "-q"}, {"remote", "add", "origin", "https://github.com/Team/Example.git"}} {
		cmd := exec.Command("git", args...)
		cmd.Dir = root
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
	writeDiscoveryFile(t, root, ".agents/workflow.md", "## Tracker\n\n- Forge: Gitea\n")
	proposal, err := BuildProposal(filepath.Join(root, ".agents"), io.Discard)
	if err != nil {
		t.Fatal(err)
	}
	identity := proposal["identity"].(map[string]string)
	if identity["forge"] != "github" || identity["canonical_id"] != "github.com/team/example" {
		t.Fatalf("unexpected identity %v", identity)
	}
	conflicts := proposal["conflicts"].([]map[string]any)
	if len(conflicts) != 1 || conflicts[0]["id"] != "forge-mismatch" {
		t.Fatalf("unexpected conflicts %v", conflicts)
	}
	overlay := proposal["overlay"].(map[string]any)
	if got := overlay["text"]; got != "## Tracker\n\n- Forge: GitHub (`team/example`)\n" {
		t.Fatalf("unexpected overlay %q", got)
	}
}

func TestDiscoverProposalTOMLCompatibility(t *testing.T) {
	// The upstream opt-in checks for presence, including an empty value.
	t.Setenv("BURNTSUSHI_TOML_110", "")
	if err := os.Unsetenv("BURNTSUSHI_TOML_110"); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, text string
		malformed  bool
	}{
		{"TOML 1.0 inline table", "[tool.ruff]\noptions = { a = 1 }\n", false},
		{"TOML 1.1 multiline inline table", "[tool.ruff]\noptions = {\n  a = 1,\n}\n", true},
		{"UTF-8 BOM", "\uFEFF[tool.ruff]\n", true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			writeDiscoveryFile(t, root, "pyproject.toml", tc.text)
			proposal, err := BuildProposal(root, nil)
			if err != nil {
				t.Fatal(err)
			}
			malformed := false
			for _, unknown := range proposal["unknowns"].([]map[string]any) {
				if unknown["id"] == "malformed-manifest" && unknown["detail"] == "Malformed TOML in pyproject.toml." {
					malformed = true
				}
			}
			if malformed != tc.malformed {
				t.Fatalf("malformed TOML = %v, want %v", malformed, tc.malformed)
			}
			wantCommands := []map[string]any{}
			if !tc.malformed {
				wantCommands = append(wantCommands, map[string]any{
					"command": "ruff check .", "source": "pyproject.toml:tool.ruff", "confidence": "candidate",
				})
			}
			commands := proposal["candidates"].(map[string]any)["verification"]
			if !reflect.DeepEqual(commands, wantCommands) {
				t.Fatalf("verification commands = %v, want %v", commands, wantCommands)
			}
		})
	}
}
