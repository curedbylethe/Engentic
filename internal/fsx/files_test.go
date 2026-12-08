//go:build (darwin || linux) && !android && !ios

package fsx

import (
	"errors"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

func TestPrivateBackupAndRestore(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "source")
	backupDir := filepath.Join(dir, "backup")
	backup := filepath.Join(backupDir, "copy")
	restored := filepath.Join(dir, "restored")
	requested := fs.FileMode(0751) | fs.ModeSetgid | fs.ModeSetuid | fs.ModeSticky
	if err := os.WriteFile(src, []byte("private\x00data"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(src, requested); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(src)
	if err != nil {
		t.Fatal(err)
	}
	mode := info.Mode() & permissionBits
	// Umask is process-wide. Do not run this test in parallel.
	old := syscall.Umask(0)
	defer syscall.Umask(old)
	if err := MkdirPrivate(backupDir); err != nil {
		t.Fatal(err)
	}
	copiedMode, err := BackupFile(src, backup)
	if err != nil {
		t.Fatal(err)
	}
	if copiedMode != mode {
		t.Fatalf("recorded mode = %v, want %v", copiedMode, mode)
	}
	if err := RestoreFile(backup, restored, copiedMode); err != nil {
		t.Fatal(err)
	}
	for path, want := range map[string]fs.FileMode{backupDir: 0700, backup: 0600, restored: mode} {
		info, err := os.Stat(path)
		if err != nil {
			t.Fatal(err)
		}
		if got := info.Mode() & permissionBits; got != want {
			t.Errorf("%s: mode = %v, want %v", path, got, want)
		}
	}
	assertContents(t, restored, "private\x00data")
	if err := MkdirPrivate(backupDir); !errors.Is(err, fs.ErrExist) {
		t.Errorf("creating existing backup directory: %v", err)
	}
	if _, err := BackupFile(src, backup); !errors.Is(err, fs.ErrExist) {
		t.Errorf("creating existing backup file: %v", err)
	}
	assertContents(t, backup, "private\x00data")
}

func TestAtomicWriteDoesNotPublishWrongMode(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "file")
	requested := fs.FileMode(0751) | fs.ModeSetgid | fs.ModeSetuid | fs.ModeSticky
	if err := os.WriteFile(path, []byte("old"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(path, requested); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	err = AtomicWrite(path, []byte("new"), requested)
	if info.Mode()&permissionBits != requested {
		if err == nil {
			t.Fatal("published despite filesystem stripping requested permission bits")
		}
		assertContents(t, path, "old")
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	assertContents(t, path, "new")
	info, err = os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if actual := info.Mode() & permissionBits; actual != requested {
		t.Fatalf("published mode = %v, want %v", actual, requested)
	}
}

func TestMkdirPrivateUnderSetgidParent(t *testing.T) {
	parent := t.TempDir()
	if err := os.Chmod(parent, 0700|fs.ModeSetgid); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(parent, "backup")
	if err := MkdirPrivate(path); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if actual := info.Mode() & permissionBits; actual != 0700 {
		t.Fatalf("backup directory mode = %v, want 0700", actual)
	}
}

func TestRefuseSymlinkEntries(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "source")
	link := filepath.Join(dir, "link")
	missing := filepath.Join(dir, "missing")
	if err := os.WriteFile(src, []byte("original"), 0600); err != nil {
		t.Fatal(err)
	}
	for _, target := range []string{src, missing} {
		if err := os.Symlink(target, link); err != nil {
			t.Fatal(err)
		}
		if _, err := BackupFile(link, missing); err == nil {
			t.Error("backup opened a symlink source")
		}
		if _, err := BackupFile(src, link); err == nil {
			t.Error("backup accepted a symlink destination")
		}
		if err := MkdirPrivate(link + "/"); err == nil {
			t.Error("mkdir accepted a symlink destination")
		}
		if err := AtomicWrite(link, []byte("changed"), 0600); err == nil {
			t.Error("atomic write accepted a symlink target")
		}
		if err := RestoreFile(src, link, 0600); err == nil {
			t.Error("restore accepted a symlink target")
		}
		if err := RestoreFile(link, missing, 0600); err == nil {
			t.Error("restore accepted a symlink source")
		}
		if err := RenameNoReplace(link, missing); err == nil {
			t.Error("rename accepted a symlink source")
		}
		if err := RenameNoReplace(src, link); err == nil {
			t.Error("rename accepted a symlink destination")
		}
		if got, err := os.Readlink(link); err != nil || got != target {
			t.Fatalf("link changed: %q, %v", got, err)
		}
		if _, err := os.Lstat(missing); !errors.Is(err, fs.ErrNotExist) {
			t.Fatalf("unexpected destination: %v", err)
		}
		if err := os.Remove(link); err != nil {
			t.Fatal(err)
		}
	}
	assertContents(t, src, "original")
}

func TestAtomicWriteCleansUpFailures(t *testing.T) {
	dir := t.TempDir()
	target := filepath.Join(dir, "target")
	if err := AtomicWrite(target, []byte("old"), 0640); err != nil {
		t.Fatal(err)
	}
	fail := errors.New("injected read failure")
	err := atomicWrite(target, io.MultiReader(strings.NewReader("partial"), readFunc(func([]byte) (int, error) {
		return 0, fail
	})), 0600)
	if !errors.Is(err, fail) {
		t.Fatalf("write error = %v, want %v", err, fail)
	}
	assertContents(t, target, "old")
	dest := filepath.Join(dir, "new")
	err = atomicWrite(dest, readFunc(func([]byte) (int, error) {
		// Interrupt create-only publication after the temporary file exists.
		if err := os.WriteFile(dest, []byte("other writer"), 0600); err != nil {
			return 0, err
		}
		return 0, io.EOF
	}), 0600)
	if !errors.Is(err, fs.ErrExist) {
		t.Fatalf("publication error = %v, want EEXIST", err)
	}
	assertContents(t, dest, "other writer")
	files, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	if len(files) != 2 {
		t.Fatalf("temporary files remain: %v", files)
	}
	if err := AtomicWrite(target, []byte("new"), 0640); err != nil {
		t.Fatal(err)
	}
	assertContents(t, target, "new")
}

func TestAtomicWriteRechecksExistingTarget(t *testing.T) {
	dir := t.TempDir()
	target := filepath.Join(dir, "target")
	other := filepath.Join(dir, "other")
	for _, path := range []string{target, other} {
		if err := os.WriteFile(path, []byte("original"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	err := atomicWrite(target, readFunc(func([]byte) (int, error) {
		if err := os.Remove(target); err != nil {
			return 0, err
		}
		if err := os.Symlink(other, target); err != nil {
			return 0, err
		}
		return 0, io.EOF
	}), 0600)
	if !errors.Is(err, fs.ErrInvalid) {
		t.Fatalf("replace symlink: %v", err)
	}
	if got, err := os.Readlink(target); err != nil || got != other {
		t.Fatalf("link changed: %q, %v", got, err)
	}
	assertContents(t, other, "original")
}

func TestAtomicWriteStagesInRelativeTargetsParent(t *testing.T) {
	dir := t.TempDir()
	t.Chdir(dir)
	err := atomicWrite("target", readFunc(func([]byte) (int, error) {
		files, err := os.ReadDir(".")
		if err != nil {
			return 0, err
		}
		if len(files) != 1 || !strings.HasPrefix(files[0].Name(), ".agent-kit-") {
			return 0, errors.New("temporary file is not a sibling")
		}
		return 0, io.EOF
	}), 0600)
	if err != nil {
		t.Fatal(err)
	}
}

func TestRenameNoReplaceDirectory(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "source")
	dst := filepath.Join(dir, "destination")
	for _, path := range []string{src, dst} {
		if err := os.Mkdir(path, 0700); err != nil {
			t.Fatal(err)
		}
	}
	marker := filepath.Join(src, "marker")
	if err := os.WriteFile(marker, []byte("kept"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := RenameNoReplace(src, dst); !errors.Is(err, fs.ErrExist) {
		t.Fatalf("rename over empty directory: %v", err)
	}
	assertContents(t, marker, "kept")
	if err := os.Remove(dst); err != nil {
		t.Fatal(err)
	}
	if err := RenameNoReplace(src, dst); err != nil {
		t.Fatal(err)
	}
	assertContents(t, filepath.Join(dst, "marker"), "kept")
}

type readFunc func([]byte) (int, error)

func (f readFunc) Read(p []byte) (int, error) {
	return f(p)
}

func assertContents(t *testing.T, path, want string) {
	t.Helper()
	data, err := os.ReadFile(path)
	if err != nil || string(data) != want {
		t.Fatalf("%s: contents = %q, error = %v, want %q", path, data, err, want)
	}
}
