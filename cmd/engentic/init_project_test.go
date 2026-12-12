package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"slices"
	"strings"
	"testing"
)

type initDoc = map[string]any

func initFile(t *testing.T, root, name, content string) string {
	t.Helper()
	path := filepath.Join(root, name)
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func initRoot(t *testing.T, remote string, files map[string]string) string {
	t.Helper()
	root := t.TempDir()
	if remote != "" {
		reviewTestGit(t, root, "init", "-q")
		reviewTestGit(t, root, "remote", "add", "origin", remote)
	}
	for path, contents := range files {
		initFile(t, root, path, contents)
	}
	return root
}

func initAbsent(t *testing.T, root string) {
	t.Helper()
	if _, err := os.Lstat(filepath.Join(root, ".agents")); !os.IsNotExist(err) {
		t.Fatalf("expected no .agents, got %v", err)
	}
}

func initEqual(t *testing.T, label string, got, want any) {
	t.Helper()
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("%s = %#v, want %#v", label, got, want)
	}
}

func initFields(items any, key string) []string {
	var values []string
	for _, item := range items.([]any) {
		values = append(values, item.(initDoc)[key].(string))
	}
	return values
}

func initContains(t *testing.T, values []string, want ...string) {
	t.Helper()
	for _, s := range want {
		if !slices.Contains(values, s) {
			t.Fatalf("missing %q in %v", s, values)
		}
	}
}

func initJSON(t *testing.T, data any) string {
	t.Helper()
	raw, err := json.Marshal(data)
	if err != nil {
		t.Fatal(err)
	}
	return string(raw)
}

func initCommand(t *testing.T, root string, want int, args ...string) (string, string) {
	t.Helper()
	var out, diag strings.Builder
	if code := runInit(append([]string{"--root", root}, args...), &out, &diag); code != want {
		t.Fatalf("init %v exited %d, want %d: %s%s", args, code, want, diag.String(), out.String())
	}
	return out.String(), diag.String()
}

func initResult(t *testing.T, root string, want int, args ...string) initDoc {
	t.Helper()
	raw, diag := initCommand(t, root, want, args...)
	initEqual(t, "stderr", diag, "")
	if strings.Contains(raw, root) {
		t.Fatal("absolute root leaked")
	}
	var doc initDoc
	if err := json.Unmarshal([]byte(raw), &doc); err != nil {
		t.Fatal(err)
	}
	if want == 0 && (len(args) == 0 || args[0] == "--prepare") {
		for _, key := range []string{"status", "identity", "facts", "candidates", "unknowns", "conflicts", "evidence", "overlay", "proposal_digest"} {
			if _, ok := doc[key]; !ok {
				t.Fatalf("missing %s", key)
			}
		}
		initEqual(t, "schema_version", doc["schema_version"], 1.0)
		if doc["overlay"] != nil {
			overlay := doc["overlay"].(initDoc)
			initEqual(t, "overlay.sha256", overlay["sha256"], fmt.Sprintf("%x", sha256.Sum256([]byte(overlay["text"].(string)))))
		}
		// These ASCII fixtures have identical compact sorted encodings in Python and Go.
		digest := doc["proposal_digest"]
		delete(doc, "proposal_digest")
		initEqual(t, "proposal_digest", digest, fmt.Sprintf("%x", sha256.Sum256([]byte(initJSON(t, doc)))))
		doc["proposal_digest"] = digest
	}
	return doc
}

func TestInitManifests(t *testing.T) {
	t.Parallel()
	for _, tc := range []struct {
		language                     string
		files                        map[string]string
		manifests, markers, commands []string
	}{
		{"python", map[string]string{"pyproject.toml": "[project]\nname = \"demo\"\n\n[tool.pytest.ini_options]\naddopts = \"-q\"\n\n[tool.ruff]\nline-length = 100\n"}, []string{"pyproject.toml"}, nil, []string{"pytest", "ruff check ."}},
		{"rust", map[string]string{"Cargo.toml": "[workspace]\nmembers = [\"crates/core\"]\n\n[[bin]]\nname = \"cli\"\n\n[[bench]]\nname = \"perf\"\n"}, []string{"Cargo.toml"}, []string{"workspace", "workspace.members"}, []string{"cargo test"}},
		{"go", map[string]string{"go.mod": "module example.com/demo\n\ngo 1.22\n", "go.work": "go 1.22\n\nuse (\n\t./svc\n)\n"}, []string{"go.mod", "go.work"}, []string{"use"}, []string{"go test ./..."}},
	} {
		t.Run(tc.language, func(t *testing.T) {
			d := initResult(t, initRoot(t, "", tc.files), 0)
			eco := d["facts"].(initDoc)["ecosystems"].([]any)[0].(initDoc)
			initEqual(t, "language", eco["language"], tc.language)
			initEqual(t, "manifests", initJSON(t, eco["manifests"]), initJSON(t, tc.manifests))
			initEqual(t, "evidence", initFields(d["evidence"], "path"), tc.manifests)
			for _, marker := range tc.markers {
				if !slices.Contains(eco["workspace_markers"].([]any), any(marker)) {
					t.Fatalf("missing %q in %v", marker, eco)
				}
			}
			initContains(t, initFields(d["candidates"].(initDoc)["verification"], "command"), tc.commands...)
			if tc.language == "rust" {
				initContains(t, initFields(d["unknowns"], "id"), "monorepo")
			}
		})
	}
}

func TestInitUnknowns(t *testing.T) {
	t.Parallel()
	d := initResult(t, initRoot(t, "", map[string]string{"package.json": `{"scripts": {broken`, "pyproject.toml": "[project\nname = 'unclosed'\n"}), 0)
	count := 0
	for _, id := range initFields(d["unknowns"], "id") {
		if id == "malformed-manifest" {
			count++
		}
	}
	initEqual(t, "malformed manifests", count, 2)

	d = initResult(t, initRoot(t, "", map[string]string{"README.md": "# Notes\n"}), 0)
	facts := d["facts"].(initDoc)
	initEqual(t, "git", facts["is_git"], false)
	initEqual(t, "ecosystems", facts["ecosystems"], []any{})
	initContains(t, initFields(d["unknowns"], "id"), "not-git-repo", "unsupported-project", "labels")
	for _, tc := range []struct {
		manifest  string
		commands  []string
		uncertain bool
	}{
		{`{"name":"pnpm-app","packageManager":"pnpm@9.1.0","scripts":{"test":"vitest run","build":"vite build"}}`, []string{"pnpm test", "pnpm run build"}, false},
		{`{"name":"no-pm","scripts":{"test":"node --test"}}`, []string{"npm test"}, true},
	} {
		d = initResult(t, initRoot(t, "", map[string]string{"package.json": tc.manifest}), 0)
		initEqual(t, "commands", initFields(d["candidates"].(initDoc)["verification"], "command"), tc.commands)
		initEqual(t, "js-package-manager", slices.Contains(initFields(d["unknowns"], "id"), "js-package-manager"), tc.uncertain)
	}
}

func TestInitOmitSecrets(t *testing.T) {
	t.Parallel()
	root := initRoot(t, "", map[string]string{
		"package.json": `{"name":"app"}`, ".env": "API_KEY=supersecret\n", ".env.local": "DB_PASS=secret\n",
		".npmrc": "//registry.npmjs.org/:_authToken=secret\n", ".pypirc": "[pypi]\npassword = secret\n",
		"cert.pem": "PRIVATE KEY\n", "server.key": "PRIVATE KEY\n", "id_ed25519": "SSH KEY\n", "credentials.json": `{"token":"secret"}`,
		".github/workflows/secret-deploy.yml": "steps:\n  - run: deploy\n", ".github/workflows/ci.yml": "steps:\n  - run: npm test\n",
	})
	d := initResult(t, root, 0)
	initEqual(t, "evidence", initFields(d["evidence"], "path"), []string{".github/workflows/ci.yml", "package.json"})
	if strings.Contains(initJSON(t, d), "supersecret") {
		t.Fatal("env secret leaked")
	}
	root = initRoot(t, "https://github.com/acme/ci-redact.git", map[string]string{".github/workflows/ci.yml": "name: CI\njobs:\n  test:\n    steps:\n      - run: curl -H 'Authorization: Bearer literal-token-999' https://example.com\n      - run: API_KEY=secret-abc-123 pytest\n      - run: cargo bench\n"})
	d = initResult(t, root, 0)
	for _, s := range []string{"literal-token-999", "secret-abc-123", "curl", "API_KEY"} {
		if strings.Contains(initJSON(t, d), s) {
			t.Fatalf("leaked %q", s)
		}
	}
	initEqual(t, "commands", initFields(d["candidates"].(initDoc)["verification"], "command"), []string{"cargo bench"})
	initContains(t, initFields(d["unknowns"], "id"), "ci-unrecognized-steps")
}

func TestInitForge(t *testing.T) {
	t.Parallel()
	root := initRoot(t, "https://github.com/acme/polyglot.git", map[string]string{
		"package.json": `{"scripts":{"test":"jest"}}`, "Cargo.toml": "[package]\nname = \"poly\"\nversion = \"0.1.0\"\n",
		".agents/workflow.md": "# Overlay\n\n## Tracker\n\n- Forge: Gitea (acme/polyglot)\n",
	})
	d := initResult(t, root, 0)
	initEqual(t, "has_overlay", d["facts"].(initDoc)["has_overlay"], true)
	initContains(t, initFields(d["conflicts"], "id"), "multiple-ecosystems", "forge-mismatch")

	root = initRoot(t, "https://git.internal.example/team/svc.git", nil)
	d = initResult(t, root, 0)
	initEqual(t, "forge", d["identity"].(initDoc)["forge"], "unknown")
	count := 0
	for _, item := range d["unknowns"].([]any) {
		u := item.(initDoc)
		if u["id"] == "unknown-forge" {
			count++
			if !strings.Contains(u["detail"].(string), "git.internal.example") {
				t.Fatal(u)
			}
		}
	}
	initEqual(t, "unknown-forge", count, 1)
	initFile(t, root, ".agents/workflow.md", "# Overlay\n\n## Tracker\n\n- Forge: Gitea (team/svc)\n")
	d = initResult(t, root, 0)
	initEqual(t, "forge", d["identity"].(initDoc)["forge"], "gitea")

	initFile(t, root, ".agents/workflow.md", "## Tracker\n\n- Forge: Gitea (team/svc)\n")
	initFile(t, root, "Cargo.toml", "[package]\nname = \"svc\"\nversion = \"0.1.0\"\n\n[[bench]]\nname = \"perf\"\n")
	initFile(t, root, ".gitea/workflows/bench.yml", "steps:\n  - run: cargo bench\n")
	d = initResult(t, root, 0)
	initContains(t, initFields(d["candidates"].(initDoc)["verification"], "command"), "cargo test", "cargo bench")
	initEqual(t, "overlay", d["overlay"].(initDoc)["text"], "## Tracker\n\n- Forge: Gitea (`https://git.internal.example/team/svc`)\n")
}

func TestInitCandidatesStayOutOfTracker(t *testing.T) {
	t.Parallel()
	for _, tc := range []struct {
		name   string
		files  map[string]string
		field  string
		values []string
	}{
		{"js-only", map[string]string{"package.json": `{"name":"js-only","scripts":{"test":"node --test"}}`, ".github/workflows/ci.yml": "steps:\n  - run: make check\n"}, "command", []string{"make check", "npm test"}},
		{"negated-rules", map[string]string{"AGENTS.md": "Never use feat/ or Conventional Commits in this repository.\n"}, "command", nil},
		{"py-bare", map[string]string{"pyproject.toml": "[project]\nname = \"py-bare\"\n"}, "command", nil},
		{"multi-cmd", map[string]string{"package.json": `{"name":"multi-cmd","scripts":{"test":"vitest run","lint":"eslint ."}}`}, "command", []string{"npm test", "npm run lint"}},
		{"nested-only", map[string]string{"packages/web/package.json": `{"name":"web","scripts":{"test":"vitest run"}}`}, "source", []string{"packages/web/package.json:scripts.test"}},
		{"colon-dir", map[string]string{"package:v2/package.json": `{"name":"v2","scripts":{"test":"vitest run"}}`}, "source", []string{"package:v2/package.json:scripts.test"}},
		{"ci-only", map[string]string{".github/workflows/ci.yml": "name: CI\njobs:\n  test:\n    steps:\n      - run: make test\n      - run: |\n          pytest -q\n"}, "command", []string{"make test"}},
		{"ci-bench", map[string]string{".github/workflows/bench.yml": "name: Bench\njobs:\n  bench:\n    defaults:\n      run:\n        working-directory: crates/bench\n    steps:\n      - run: cargo bench\n"}, "command", []string{"cargo bench"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if runtime.GOOS == "windows" && tc.name == "colon-dir" {
				t.Skip("Windows disallows colons in directory names")
			}
			root := initRoot(t, "https://github.com/acme/"+tc.name+".git", tc.files)
			d := initResult(t, root, 0)
			initEqual(t, "status", d["status"], "proposed")
			initEqual(t, "overlay", d["overlay"].(initDoc)["text"], "## Tracker\n\n- Forge: GitHub (`acme/"+tc.name+"`)\n")
			c := d["candidates"].(initDoc)
			initEqual(t, tc.field, initFields(c["verification"], tc.field), tc.values)
			if tc.name == "negated-rules" {
				initEqual(t, "prefixes", initFields(c["branch_prefixes"], "prefix"), []string{"feat/"})
				initEqual(t, "commit_style", c["commit_style"].(initDoc)["value"], "Conventional Commits")
			}
			initAbsent(t, root)
		})
	}
}

func TestInitNoOverlay(t *testing.T) {
	t.Parallel()
	for _, files := range []map[string]string{nil, {"pyproject.toml": "[project]\nname = \"py-bare\"\n"}, {"Makefile": "test:\n\t@true\nlint:\n\t@true\n"}} {
		root := initRoot(t, "", files)
		d := initResult(t, root, 0)
		initEqual(t, "status", d["status"], "no-overlay-needed")
		initEqual(t, "overlay", d["overlay"], nil)
		file := initFile(t, t.TempDir(), "proposal.json", initJSON(t, d))
		res := initRefusal(t, root, file, "no-overlay")
		if hash, ok := res["overlay_sha256"]; !ok || hash != nil {
			t.Fatal(res)
		}
		initAbsent(t, root)
	}
}

func initProposed(t *testing.T) (string, string, initDoc) {
	t.Helper()
	root := initRoot(t, "https://github.com/acme/demo-app.git", map[string]string{"package.json": `{"name":"demo-app","scripts":{"test":"node --test"}}`})
	d := initResult(t, root, 0)
	initEqual(t, "status", d["status"], "proposed")
	return root, initFile(t, t.TempDir(), "proposal.json", initJSON(t, d)), d
}

func initRefusal(t *testing.T, root, file, reason string) initDoc {
	t.Helper()
	d := initResult(t, root, 1, "--apply", file)
	initEqual(t, "status", d["status"], "refused")
	initEqual(t, "reason", d["reason"], reason)
	return d
}

func TestInitPrepareFlags(t *testing.T) {
	t.Parallel()
	for _, args := range [][]string{{"--prepare", "proposal.json"}, {"--overlay-file", "overlay.md"}, {"--apply", "proposal.json", "--prepare", "proposal.json", "--overlay-file", "overlay.md"}} {
		initCommand(t, t.TempDir(), 2, args...)
	}
}

func TestInitPrepareInvalid(t *testing.T) {
	t.Parallel()
	root := t.TempDir()
	base := t.TempDir()
	original := initResult(t, root, 0)
	facts := original["facts"].(initDoc)
	facts["has_overlay"] = !facts["has_overlay"].(bool)
	reject := func(proposal initDoc, content, problem string) {
		t.Helper()
		file := initFile(t, base, "original.json", initJSON(t, proposal))
		overlay := initFile(t, base, "overlay.md", content)
		_, diag := initCommand(t, root, 1, "--prepare", file, "--overlay-file", overlay)
		if !strings.Contains(diag, problem) {
			t.Fatalf("missing %q in %s", problem, diag)
		}
		initAbsent(t, root)
	}
	reject(original, "## Verification\n\n- Gate: make check\n", "proposal_digest")
	root = initRoot(t, "https://github.com/acme/demo.git", nil)
	original = initResult(t, root, 0)
	original["overlay"].(initDoc)["sha256"] = strings.Repeat("0", 64)
	reject(original, "## Verification\n", "overlay.sha256")
	original = initResult(t, root, 0)
	for _, s := range []string{"", "no newline", "\xff"} {
		reject(original, s, "ERROR:")
	}
}

func TestInitPrepare(t *testing.T) {
	t.Parallel()
	for _, stale := range []bool{false, true} {
		t.Run(fmt.Sprintf("stale=%v", stale), func(t *testing.T) {
			root := t.TempDir()
			reviewTestGit(t, root, "init", "-q")
			if !stale {
				reviewTestGit(t, root, "remote", "add", "origin", "https://github.com/acme/demo.git")
			}
			initFile(t, root, "package.json", `{"name":"before"}`)
			original := initResult(t, root, 0)
			base := t.TempDir()
			file := initFile(t, base, "original.json", initJSON(t, original))
			const text = "## Verification\n\n- Gate: make check\n"
			overlay := initFile(t, base, "overlay.md", text)
			if stale {
				initEqual(t, "original status", original["status"], "no-overlay-needed")
				initFile(t, root, "package.json", `{"name":"after"}`)
			}
			prepared := initResult(t, root, 0, "--prepare", file, "--overlay-file", overlay)
			initEqual(t, "status", prepared["status"], "proposed")
			initEqual(t, "identity", prepared["identity"], original["identity"])
			initEqual(t, "evidence", prepared["evidence"], original["evidence"])
			initEqual(t, "text", prepared["overlay"].(initDoc)["text"], text)
			initAbsent(t, root)
			file = initFile(t, base, "prepared.json", initJSON(t, prepared))
			if stale {
				initRefusal(t, root, file, "evidence-stale")
				initAbsent(t, root)
				return
			}
			initApplyTwice(t, root, file, text)
		})
	}
}

func initApplyTwice(t *testing.T, root, file, text string) {
	t.Helper()
	initResult(t, root, 0, "--apply", file)
	for i := range 2 {
		if i == 1 {
			res := initRefusal(t, root, file, "overlay-exists")
			initEqual(t, "mode", res["mode"], "apply")
			initEqual(t, "path", res["path"], ".agents/workflow.md")
		}
		got, err := os.ReadFile(filepath.Join(root, ".agents", "workflow.md"))
		if err != nil {
			t.Fatal(err)
		}
		initEqual(t, "bytes", string(got), text)
		entries, err := os.ReadDir(filepath.Join(root, ".agents"))
		if err != nil || len(entries) != 1 || entries[0].Name() != "workflow.md" {
			t.Fatalf("unexpected files %v: %v", entries, err)
		}
	}
}

func TestInitApplyTwice(t *testing.T) {
	t.Parallel()
	root, file, d := initProposed(t)
	initApplyTwice(t, root, file, d["overlay"].(initDoc)["text"].(string))
}

func TestInitApplyInvalid(t *testing.T) {
	t.Parallel()
	root, file, d := initProposed(t)
	refuse := func(raw, reason string) {
		t.Helper()
		initFile(t, filepath.Dir(file), "proposal.json", raw)
		initRefusal(t, root, file, reason)
		initAbsent(t, root)
	}
	initRefusal(t, root, filepath.Join(filepath.Dir(file), "nope.json"), "parse-error")
	for _, raw := range []string{"\xff", "{not-json", "[1,2,3]"} {
		refuse(raw, "parse-error")
	}
	mutate := func(obj initDoc, key string, value any, reason string) {
		t.Helper()
		old := obj[key]
		obj[key] = value
		refuse(initJSON(t, d), reason)
		obj[key] = old
	}
	mutate(d, "schema_version", 2, "schema-mismatch")
	eco := d["facts"].(initDoc)["ecosystems"].([]any)[0].(initDoc)
	for _, tc := range []struct {
		obj initDoc
		key string
		bad initDoc
	}{
		{d, "status", initDoc{"nested": true}},
		{d["identity"].(initDoc), "forge", initDoc{"kind": "github"}},
		{eco, "language", initDoc{"lang": "javascript"}},
	} {
		mutate(tc.obj, tc.key, []any{}, "schema-mismatch")
		mutate(tc.obj, tc.key, tc.bad, "schema-mismatch")
	}
	overlay := d["overlay"].(initDoc)
	content := overlay["text"].(string)
	refuse(strings.Replace(initJSON(t, d), initJSON(t, content), `"## Tracker\n\n- Forge: \ud800\n"`, 1), "schema-mismatch")
	mutate(overlay, "text", strings.Replace(content, "GitHub", "GitHuB", 1), "digest-mismatch")
	digest := d["proposal_digest"].(string)
	first := "0"
	if digest[0] == '0' {
		first = "1"
	}
	mutate(d, "proposal_digest", first+digest[1:], "digest-mismatch")
}

func TestInitApplyIdentity(t *testing.T) {
	t.Parallel()
	root, file, d := initProposed(t)
	moved := filepath.Join(t.TempDir(), "moved")
	if err := os.Rename(root, moved); err != nil {
		t.Fatal(err)
	}
	other := initResult(t, moved, 0)
	initEqual(t, "evidence", other["evidence"], d["evidence"])
	if other["identity"].(initDoc)["checkout_id"] == d["identity"].(initDoc)["checkout_id"] {
		t.Fatal("checkout_id unchanged")
	}
	initRefusal(t, moved, file, "identity-mismatch")
	initAbsent(t, moved)

	root, file, _ = initProposed(t)
	reviewTestGit(t, root, "remote", "set-url", "origin", "https://github.com/acme/other-repo.git")
	initRefusal(t, root, file, "identity-mismatch")
	initAbsent(t, root)
}

func TestInitApplyStale(t *testing.T) {
	t.Parallel()
	root, file, _ := initProposed(t)
	stale := func() {
		t.Helper()
		initRefusal(t, root, file, "evidence-stale")
		initAbsent(t, root)
	}
	added := initFile(t, root, "Makefile", "test:\n\t@true\n")
	stale()
	if err := os.Remove(added); err != nil {
		t.Fatal(err)
	}
	manifest := filepath.Join(root, "package.json")
	if err := os.Truncate(manifest, 256*1024+1); err != nil {
		t.Fatal(err)
	}
	stale()
	initFile(t, root, "package.json", `{"name":"changed"}`)
	stale()
	if err := os.Remove(manifest); err != nil {
		t.Fatal(err)
	}
	stale()
}

func TestInitScanBudget(t *testing.T) {
	t.Parallel()
	root := initRoot(t, "https://github.com/acme/big-flat.git", map[string]string{"package.json": `{"name":"big-flat"}`})
	file := initFile(t, t.TempDir(), "proposal.json", initJSON(t, initResult(t, root, 0)))
	for i := range 2010 {
		initFile(t, root, fmt.Sprintf("junk/irrelevant-%04d.txt", i), "x")
	}
	initFile(t, root, "junk/Cargo.toml", "[package]\nname = \"late\"\n")
	d := initResult(t, root, 0)
	initContains(t, initFields(d["unknowns"], "id"), "scan-cap")
	initEqual(t, "evidence", initFields(d["evidence"], "path"), []string{"package.json"})
	initRefusal(t, root, file, "evidence-stale")
	initAbsent(t, root)
}

func TestInitMonorepo(t *testing.T) {
	t.Parallel()
	root := initRoot(t, "", map[string]string{
		"package.json":                  `{"name":"root","workspaces":["packages/*"]}`,
		"packages/web/package.json":     `{"name":"web","scripts":{"test":"jest"}}`,
		"packages/web/sub/package.json": `{"name":"too-deep"}`,
		"node_modules/dep/package.json": `{"name":"dep"}`,
	})
	if err := os.Symlink(filepath.Join(root, "packages/web/package.json"), filepath.Join(root, "Cargo.toml")); err != nil {
		if runtime.GOOS == "windows" {
			t.Skipf("symlinks unavailable: %v", err)
		}
		t.Fatal(err)
	}
	d := initResult(t, root, 0)
	initEqual(t, "ecosystem roots", initFields(d["facts"].(initDoc)["ecosystems"], "root"), []string{".", "packages/web"})
	initContains(t, initFields(d["unknowns"], "id"), "monorepo")
	initEqual(t, "evidence", initFields(d["evidence"], "path"), []string{"package.json", "packages/web/package.json"})
}
