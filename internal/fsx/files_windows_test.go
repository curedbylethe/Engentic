//go:build windows

package fsx

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"
)

// createJunction converts the empty directory at link into an NTFS junction
// to the absolute target directory, without administrator rights. The buffer
// construction mirrors Go stdlib's createMountPoint test helper: names stay
// NUL-terminated inside PathBuffer while length fields exclude terminators.
func createJunction(t *testing.T, link, target string) {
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

func TestRenameNoReplaceFileAndDir(t *testing.T) {
	root := t.TempDir()
	srcFile := filepath.Join(root, "src.txt")
	if err := os.WriteFile(srcFile, []byte("x"), 0o644); err != nil {
		t.Fatal(err)
	}
	dstFile := filepath.Join(root, "dst.txt")
	if err := RenameNoReplace(srcFile, dstFile); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(srcFile); !errors.Is(err, fs.ErrNotExist) {
		t.Fatalf("src should be moved: %v", err)
	}

	srcDir := filepath.Join(root, "srcdir")
	if err := os.Mkdir(srcDir, 0o755); err != nil {
		t.Fatal(err)
	}
	dstDir := filepath.Join(root, "dstdir")
	if err := RenameNoReplace(srcDir, dstDir); err != nil {
		t.Fatal(err)
	}
	if info, err := os.Stat(dstDir); err != nil || !info.IsDir() {
		t.Fatalf("dst dir = %v, %v", info, err)
	}
}

func TestRenameNoReplaceRefusesExisting(t *testing.T) {
	root := t.TempDir()
	dstFile := filepath.Join(root, "dst.txt")
	if err := os.WriteFile(dstFile, []byte("keep"), 0o644); err != nil {
		t.Fatal(err)
	}
	srcFile := filepath.Join(root, "src.txt")
	if err := os.WriteFile(srcFile, []byte("new"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := RenameNoReplace(srcFile, dstFile); !errors.Is(err, fs.ErrExist) {
		t.Fatalf("onto existing file err = %v, want ErrExist", err)
	}

	// Case-folded destination collides on NTFS.
	if err := RenameNoReplace(srcFile, filepath.Join(root, "DST.TXT")); !errors.Is(err, fs.ErrExist) {
		t.Fatalf("onto case-variant dst err = %v, want ErrExist", err)
	}

	dstDir := filepath.Join(root, "dstdir")
	if err := os.Mkdir(dstDir, 0o755); err != nil {
		t.Fatal(err)
	}
	srcDir := filepath.Join(root, "srcdir")
	if err := os.Mkdir(srcDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := RenameNoReplace(srcDir, dstDir); !errors.Is(err, fs.ErrExist) {
		t.Fatalf("onto existing dir err = %v, want ErrExist", err)
	}
	data, err := os.ReadFile(dstFile)
	if err != nil || string(data) != "keep" {
		t.Fatalf("existing dst must be untouched: %q, %v", data, err)
	}
}

func TestRenameNoReplaceRefusesJunctionSource(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "target")
	if err := os.Mkdir(target, 0o755); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "link")
	createJunction(t, link, target)
	err := RenameNoReplace(link, filepath.Join(root, "moved"))
	if !errors.Is(err, fs.ErrInvalid) {
		t.Fatalf("junction source err = %v, want ErrInvalid", err)
	}
}

func TestAtomicWriteCreateReplaceAndRefuseJunction(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "file.txt")
	if err := AtomicWrite(path, []byte("one"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := AtomicWrite(path, []byte("two"), 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path)
	if err != nil || string(data) != "two" {
		t.Fatalf("replaced content = %q, %v", data, err)
	}

	targetDir := filepath.Join(root, "targetdir")
	if err := os.Mkdir(targetDir, 0o755); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "dirlink")
	createJunction(t, link, targetDir)
	if err := AtomicWrite(link, []byte("nope"), 0o600); !errors.Is(err, fs.ErrInvalid) {
		t.Fatalf("AtomicWrite onto junction err = %v, want ErrInvalid", err)
	}
	if entries, err := os.ReadDir(targetDir); err != nil || len(entries) != 0 {
		t.Fatalf("junction target must stay empty: %v, %v", entries, err)
	}
}

func TestBackupRestoreRoundTrip(t *testing.T) {
	root := t.TempDir()
	src := filepath.Join(root, "src.txt")
	if err := os.WriteFile(src, []byte("payload"), 0o640); err != nil {
		t.Fatal(err)
	}
	backup := filepath.Join(root, "src.txt.bak")
	mode, err := BackupFile(src, backup)
	if err != nil {
		t.Fatal(err)
	}
	_ = mode
	// Exclusive create must refuse a second backup at the same dst.
	if _, err := BackupFile(src, backup); !errors.Is(err, fs.ErrExist) {
		t.Fatalf("second BackupFile err = %v, want ErrExist", err)
	}
	target := filepath.Join(root, "restored.txt")
	if err := RestoreFile(backup, target, 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(target)
	if err != nil || string(data) != "payload" {
		t.Fatalf("restored = %q, %v", data, err)
	}
}

func TestMkdirPrivateCreatesDir(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "private")
	if err := MkdirPrivate(dir); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(dir)
	if err != nil || !info.IsDir() {
		t.Fatalf("private dir = %v, %v", info, err)
	}
	if err := MkdirPrivate(dir); !errors.Is(err, fs.ErrExist) {
		t.Fatalf("second MkdirPrivate err = %v, want ErrExist", err)
	}
}

func TestJunctionRoundTrip(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "target")
	if err := os.Mkdir(target, 0o755); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(target, "marker.txt")
	if err := os.WriteFile(marker, []byte("via junction"), 0o644); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "link")
	createJunction(t, link, target)

	info, err := os.Lstat(link)
	if err != nil {
		t.Fatal(err)
	}
	if !isReparsePoint(info) {
		t.Fatalf("junction must be detected as reparse point, mode=%v", info.Mode())
	}
	got, err := os.Readlink(link)
	if err != nil {
		t.Fatal(err)
	}
	if got != target {
		t.Fatalf("Readlink = %q, want %q", got, target)
	}
	data, err := os.ReadFile(filepath.Join(link, "marker.txt"))
	if err != nil || string(data) != "via junction" {
		t.Fatalf("through junction = %q, %v", data, err)
	}
	if err := os.Remove(link); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(marker); err != nil {
		t.Fatalf("target must survive junction removal: %v", err)
	}
}
