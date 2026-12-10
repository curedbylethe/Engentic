//go:build !windows

package initproj

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func linkTestDirectory(t *testing.T, link, target string) {
	t.Helper()
	if err := os.Symlink(target, link); err != nil {
		t.Fatal(err)
	}
}

func writeScanFixture(t *testing.T, root, rel string, raw []byte) {
	t.Helper()
	name := filepath.Join(root, rel)
	if err := os.MkdirAll(filepath.Dir(name), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(name, raw, 0600); err != nil {
		t.Fatal(err)
	}
}

func TestScanAllowlist(t *testing.T) {
	root := t.TempDir()
	for _, rel := range []string{
		"README.md", "package.json", "packages/core/tsconfig.json", ".github/workflows/ci.yml", ".gitea/workflows/ci.yml",
		"packages/README.md", "packages/core/deeper/go.mod", "vendor/go.mod", ".github/workflows/ignored.yaml",
		"secrets/package.json", ".env.local/go.mod", ".github/workflows/secret-deploy.yml", `invalid\path/go.mod`, "İd_project/go.mod",
	} {
		writeScanFixture(t, root, rel, nil)
	}
	for link, target := range map[string]string{"Cargo.toml": "package.json", "linked-dir": "packages/core"} {
		if err := os.Symlink(target, filepath.Join(root, link)); err != nil {
			t.Fatal(err)
		}
	}
	want := []string{".gitea/workflows/ci.yml", ".github/workflows/ci.yml", "README.md", "package.json", "packages/core/tsconfig.json", "İd_project/go.mod"}
	paths, unknowns, incomplete := scanFiles(root)
	if !slices.Equal(paths, want) || len(unknowns) != 0 || incomplete {
		t.Fatalf("scan = %v, %v, %v; want %v with no unknowns", paths, unknowns, incomplete, want)
	}
}

func TestScanEntryCapOmitsPartialDirectory(t *testing.T) {
	root := t.TempDir()
	writeScanFixture(t, root, "package.json", nil)
	writeScanFixture(t, root, "junk/Cargo.toml", nil)
	for i := 0; i < 1998; i++ {
		writeScanFixture(t, root, fmt.Sprintf("junk/ignored-%04d", i), nil)
	}
	paths, unknowns, incomplete := scanFiles(root)
	if !slices.Equal(paths, []string{"package.json"}) || len(unknowns) != 1 || unknowns[0]["id"] != "scan-cap" || !incomplete {
		t.Fatalf("over-budget scan = %v, %v, %v", paths, unknowns, incomplete)
	}
	if err := os.Remove(filepath.Join(root, "junk/ignored-1997")); err != nil {
		t.Fatal(err)
	}
	paths, unknowns, incomplete = scanFiles(root)
	if !slices.Equal(paths, []string{"junk/Cargo.toml", "package.json"}) || len(unknowns) != 0 || incomplete {
		t.Fatalf("exact-budget scan = %v, %v, %v", paths, unknowns, incomplete)
	}
}

func TestScanManifestCapIsDeterministic(t *testing.T) {
	root := t.TempDir()
	for i := 200; i >= 0; i-- {
		writeScanFixture(t, root, fmt.Sprintf("pkg-%03d/go.mod", i), nil)
	}
	paths, unknowns, incomplete := scanFiles(root)
	if len(paths) != 200 || paths[0] != "pkg-000/go.mod" || paths[199] != "pkg-199/go.mod" || len(unknowns) != 1 || unknowns[0]["id"] != "scan-cap" || !incomplete {
		t.Fatalf("manifest scan = %d paths, %v, %v", len(paths), unknowns, incomplete)
	}
}

func TestReadEvidenceRejectsUnsafePaths(t *testing.T) {
	root := t.TempDir()
	outside := t.TempDir()
	writeScanFixture(t, outside, "go.mod", []byte("outside"))
	writeScanFixture(t, root, ".env/go.mod", []byte("secret"))
	for link, target := range map[string]string{
		"linked-dir": outside,
		"go.mod":     filepath.Join(outside, "go.mod"),
	} {
		if err := os.Symlink(target, filepath.Join(root, link)); err != nil {
			t.Fatal(err)
		}
	}
	for _, rel := range []string{"go.mod", "linked-dir/go.mod", ".env/go.mod", "../go.mod", "./go.mod", ".", "", "/go.mod", `invalid\path`, "x\x00y", "\xff"} {
		t.Run(fmt.Sprintf("%q", rel), func(t *testing.T) {
			raw, evidence, unknown := readEvidence(root, rel)
			if raw != nil || evidence != nil || unknown != nil {
				t.Fatalf("unsafe evidence = %q, %v, %v", raw, evidence, unknown)
			}
		})
	}
	if !safeRelative(".", true) || safeRelative(".", false) || !safeRelative("pkg/go.mod", false) {
		t.Fatal("dot handling or normalized paths rejected incorrectly")
	}
}

func TestReadEvidenceByteLimitAndHash(t *testing.T) {
	root := t.TempDir()
	const limit = 256 * 1024
	for _, size := range []int{limit, limit + 1} {
		content := bytes.Repeat([]byte("a"), size)
		writeScanFixture(t, root, "package.json", content)
		raw, evidence, unknown := readEvidence(root, "package.json")
		if size == limit {
			if !bytes.Equal(raw, content) || unknown != nil || evidence["bytes"] != size || evidence["path"] != "package.json" || evidence["sha256"] != "dd3dde87623d9a6b354c68c943d189c89c63652d945e7bbdf0986cae91a49521" {
				t.Fatalf("exact-limit read = %d bytes, %v, %v", len(raw), evidence, unknown)
			}
		} else if raw != nil || evidence != nil || unknown["id"] != "file-too-large" {
			t.Fatalf("over-limit read = %d bytes, %v, %v", len(raw), evidence, unknown)
		}
	}
}
