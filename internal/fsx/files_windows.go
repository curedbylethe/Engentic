//go:build windows

package fsx

import (
	"bytes"
	"errors"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"syscall"

	"golang.org/x/sys/windows"
)

const permissionBits = fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky

// Windows mode mapping: Go only honors the read-only bit, so requested
// 0600/0700 modes are observable only as "not read-only". Exact-mode
// verification (POSIX chmodExact) is impossible here; the relaxation is
// deliberate (see plan DECISIONS D5). Files inherit the creating
// directory's ACLs; no DACL is set programmatically.

// AtomicWrite replaces a regular file or creates it with the requested mode.
// The caller must control the parent directory.
func AtomicWrite(path string, data []byte, mode fs.FileMode) error {
	return atomicWrite(path, bytes.NewReader(data), mode)
}

func atomicWrite(path string, data io.Reader, mode fs.FileMode) (err error) {
	path = trimPath(path)
	existed, err := regularTarget(path)
	if err != nil {
		return err
	}
	dir, _ := filepath.Split(path)
	if dir == "" {
		dir = "."
	}
	tmp, err := os.CreateTemp(dir, ".agent-kit-*.tmp")
	if err != nil {
		return err
	}
	defer func() {
		if err != nil {
			err = errors.Join(err, os.Remove(tmp.Name()))
		}
	}()
	if err := writeSynced(tmp, data, mode); err != nil {
		return err
	}
	if !existed {
		return RenameNoReplace(tmp.Name(), path)
	}
	stillExists, err := regularTarget(path)
	if err != nil {
		return err
	}
	if !stillExists {
		return RenameNoReplace(tmp.Name(), path)
	}
	return os.Rename(tmp.Name(), path)
}

// BackupFile creates a private, exclusive copy of a regular file and returns
// its original permission bits.
func BackupFile(src, dst string) (mode fs.FileMode, err error) {
	source, mode, err := openRegular(src)
	if err != nil {
		return 0, err
	}
	defer source.Close()

	dst = trimPath(dst)
	namePtr, err := windows.UTF16PtrFromString(dst)
	if err != nil {
		return 0, err
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_WRITE, 0, nil,
		windows.CREATE_NEW, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return 0, err
	}
	backup := os.NewFile(uintptr(h), dst)
	if err := writeSynced(backup, source, 0600); err != nil {
		return 0, errors.Join(err, os.Remove(dst))
	}
	return mode, nil
}

// MkdirPrivate creates one private directory. It requires a trusted parent.
// On Windows "private" is best-effort: the directory inherits the parent
// ACL and the 0700 mode maps to no observable restriction.
func MkdirPrivate(path string) (err error) {
	path = trimPath(path)
	if err := os.Mkdir(path, 0700); err != nil {
		return err
	}
	defer func() {
		if err != nil {
			err = errors.Join(err, os.Remove(path))
		}
	}()
	info, err := os.Lstat(path)
	if err != nil {
		return err
	}
	if !info.IsDir() || isReparsePoint(info) {
		return &os.PathError{Op: "create private directory", Path: path, Err: fs.ErrInvalid}
	}
	if err := os.Chmod(path, 0700); err != nil {
		return &os.PathError{Op: "chmod private directory", Path: path, Err: err}
	}
	return nil
}

// RestoreFile atomically restores a regular backup using its recorded mode.
func RestoreFile(backup, target string, mode fs.FileMode) error {
	source, _, err := openRegular(backup)
	if err != nil {
		return err
	}
	defer source.Close()
	return atomicWrite(target, source, mode)
}

// trimPath removes trailing separators (both `/` and `\` are accepted by
// Windows APIs) without cutting a bare volume root such as `C:\`.
func trimPath(path string) string {
	for len(path) > 1 && (path[len(path)-1] == '/' || path[len(path)-1] == '\\') {
		if len(path) == 3 && path[1] == ':' {
			break
		}
		path = path[:len(path)-1]
	}
	return path
}

func regularTarget(path string) (bool, error) {
	info, err := os.Lstat(path)
	if errors.Is(err, fs.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if isReparsePoint(info) || !info.Mode().IsRegular() {
		return false, &os.PathError{Op: "replace non-regular file", Path: path, Err: fs.ErrInvalid}
	}
	return true, nil
}

func isReparsePoint(info fs.FileInfo) bool {
	// os.Lstat/os.File.Stat on Windows return *syscall.Win32FileAttributeData
	// (stdlib), not the x/sys/windows type; assert the stdlib one.
	attrs, ok := info.Sys().(*syscall.Win32FileAttributeData)
	return ok && attrs.FileAttributes&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0
}

func openRegular(path string) (*os.File, fs.FileMode, error) {
	path = trimPath(path)
	namePtr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil, 0, err
	}
	// FILE_FLAG_OPEN_REPARSE_POINT returns a handle to the link itself, so a
	// symlink or junction at the leaf is refused below instead of followed.
	h, err := windows.CreateFile(namePtr, windows.GENERIC_READ, windows.FILE_SHARE_READ, nil,
		windows.OPEN_EXISTING, windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		return nil, 0, err
	}
	file := os.NewFile(uintptr(h), path)
	info, err := file.Stat()
	if err == nil && (!info.Mode().IsRegular() || isReparsePoint(info)) {
		err = &os.PathError{Op: "open non-regular file", Path: path, Err: fs.ErrInvalid}
	}
	if err != nil {
		return nil, 0, errors.Join(err, file.Close())
	}
	return file, info.Mode() & permissionBits, nil
}

func writeSynced(file *os.File, data io.Reader, mode fs.FileMode) (err error) {
	defer func() {
		err = errors.Join(err, file.Close())
	}()
	if _, err := io.Copy(file, data); err != nil {
		return err
	}
	// Windows Chmod only honors the read-only bit; no exactness check.
	if err := file.Chmod(mode & permissionBits); err != nil {
		return err
	}
	return file.Sync()
}
