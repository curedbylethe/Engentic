//go:build windows

package initproj

import (
	"os"
	"path/filepath"
	"slices"
	"testing"
	"unsafe"

	"github.com/curedbylethe/agent-kit/internal/workflow"

	"golang.org/x/sys/windows"
)

// linkTestDirectory converts the empty directory at link into an NTFS junction
// to the absolute target directory, without administrator rights. Mirrors
// internal/fsx createJunction (Go stdlib createMountPoint buffer pattern):
// names stay NUL-terminated inside PathBuffer while length fields exclude
// terminators.
func linkTestDirectory(t *testing.T, link, target string) {
	t.Helper()
	if err := os.Mkdir(link, 0o755); err != nil {
		t.Fatal(err)
	}
	namePtr, err := windows.UTF16PtrFromString(link)
	if err != nil {
		t.Fatal(err)
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_WRITE, 0, nil, windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer windows.CloseHandle(h)

	subst, err := windows.UTF16FromString(`\??\` + target)
	if err != nil {
		t.Fatal(err)
	}
	printName, err := windows.UTF16FromString(target)
	if err != nil {
		t.Fatal(err)
	}
	header := 16
	pathBytes := (len(subst) + len(printName)) * 2
	buf := make([]byte, header+pathBytes)
	*(*uint32)(unsafe.Pointer(&buf[0])) = windows.IO_REPARSE_TAG_MOUNT_POINT
	*(*uint16)(unsafe.Pointer(&buf[4])) = uint16(8 + pathBytes)
	off := func(p int) *uint16 { return (*uint16)(unsafe.Pointer(&buf[p])) }
	*off(8) = 0
	*off(10) = uint16((len(subst) - 1) * 2)
	*off(12) = uint16(len(subst) * 2)
	*off(14) = uint16((len(printName) - 1) * 2)
	copy(buf[header:], utf16LE(subst))
	copy(buf[header+len(subst)*2:], utf16LE(printName))

	var returned uint32
	if err := windows.DeviceIoControl(h, windows.FSCTL_SET_REPARSE_POINT,
		&buf[0], uint32(len(buf)), nil, 0, &returned, nil); err != nil {
		t.Fatalf("FSCTL_SET_REPARSE_POINT: %v", err)
	}
}

func utf16LE(s []uint16) []byte {
	b := make([]byte, len(s)*2)
	for i, u := range s {
		b[i*2] = byte(u)
		b[i*2+1] = byte(u >> 8)
	}
	return b
}

func writeScanFixtureWindows(t *testing.T, root, rel string, raw []byte) {
	t.Helper()
	name := filepath.Join(root, rel)
	if err := os.MkdirAll(filepath.Dir(name), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(name, raw, 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestWindowsCheckoutPath(t *testing.T) {
	root := t.TempDir()
	want, err := filepath.EvalSymlinks(root)
	if err != nil {
		t.Fatal(err)
	}
	t.Chdir(root)
	volume := filepath.VolumeName(root)
	inputs := []string{root, filepath.ToSlash(root), "."}
	if len(volume) == 2 && volume[1] == ':' {
		inputs = append(inputs, root[len(volume):], volume+".")
	}
	for _, input := range inputs {
		if got := workflow.ResolvedIdentityPath(input); got != want {
			t.Errorf("ResolvedIdentityPath(%q) = %q, want %q", input, got, want)
		}
	}
}

func TestScanWindowsAllowlist(t *testing.T) {
	root := t.TempDir()
	for _, rel := range []string{
		"README.md", "package.json", "packages/core/tsconfig.json", ".github/workflows/ci.yml",
		"packages/README.md", "packages/core/deeper/go.mod", "vendor/go.mod",
	} {
		writeScanFixtureWindows(t, root, rel, nil)
	}
	want := []string{".github/workflows/ci.yml", "README.md", "package.json", "packages/core/tsconfig.json"}
	paths, unknowns, incomplete := scanFiles(root)
	if !slices.Equal(paths, want) || len(unknowns) != 0 || incomplete {
		t.Fatalf("scan = %v, %v, %v; want %v with no unknowns", paths, unknowns, incomplete, want)
	}
}

func TestScanWindowsJunctionNotFollowed(t *testing.T) {
	root := t.TempDir()
	outside := t.TempDir()
	writeScanFixtureWindows(t, outside, "go.mod", []byte("outside"))
	writeScanFixtureWindows(t, root, "package.json", []byte("{}"))
	linkTestDirectory(t, filepath.Join(root, "linked-dir"), outside)

	// scanFiles must not descend through the junction.
	paths, unknowns, incomplete := scanFiles(root)
	if !slices.Equal(paths, []string{"package.json"}) || len(unknowns) != 0 || incomplete {
		t.Fatalf("scan = %v, %v, %v; want only package.json", paths, unknowns, incomplete)
	}
	// readEvidence through the junction is a silent skip, like ELOOP on POSIX.
	for _, rel := range []string{"linked-dir/go.mod", "linked-dir"} {
		raw, evidence, unknown := readEvidence(root, rel)
		if raw != nil || evidence != nil || unknown != nil {
			t.Fatalf("readEvidence(%q) = %q, %v, %v; want refusal", rel, raw, evidence, unknown)
		}
	}
	// Ordinary file still reads.
	raw, evidence, unknown := readEvidence(root, "package.json")
	if string(raw) != "{}" || evidence == nil || unknown != nil {
		t.Fatalf("readEvidence(package.json) = %q, %v, %v", raw, evidence, unknown)
	}
	// Junction as scan root is refused like a symlinked POSIX root.
	paths, _, _ = scanFiles(filepath.Join(root, "linked-dir"))
	if len(paths) != 0 {
		t.Fatalf("junction-root scan paths = %v; want none", paths)
	}
	raw, evidence, unknown = readEvidence(filepath.Join(root, "linked-dir"), "go.mod")
	if raw != nil || evidence != nil || unknown == nil || unknown["id"] != "unreadable-file" {
		t.Fatalf("junction-root readEvidence = %q, %v, %v; want unreadable-file", raw, evidence, unknown)
	}
}
