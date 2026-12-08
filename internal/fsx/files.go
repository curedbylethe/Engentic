//go:build (darwin || linux) && !android && !ios

package fsx

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"golang.org/x/sys/unix"
)

const permissionBits = fs.ModePerm | fs.ModeSetuid | fs.ModeSetgid | fs.ModeSticky

// AtomicWrite replaces a regular file or creates it with the requested mode.
// The caller must control the parent directory. Rename cannot make replacement
// conditional on the type of the destination observed before publication.
func AtomicWrite(path string, data []byte, mode fs.FileMode) error {
	return atomicWrite(path, bytes.NewReader(data), mode)
}

func atomicWrite(path string, data io.Reader, mode fs.FileMode) (err error) {
	path = strings.TrimRight(path, "/")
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
// its original permission bits, including setuid, setgid, and sticky bits.
func BackupFile(src, dst string) (mode fs.FileMode, err error) {
	source, mode, err := openRegular(src)
	if err != nil {
		return 0, err
	}
	defer source.Close()

	dst = strings.TrimRight(dst, "/")
	backup, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL|unix.O_NOFOLLOW, 0600)
	if err != nil {
		return 0, err
	}
	if err := writeSynced(backup, source, 0600); err != nil {
		return 0, errors.Join(err, os.Remove(dst))
	}
	return mode, nil
}

// MkdirPrivate creates one private directory. It requires a trusted parent.
func MkdirPrivate(path string) (err error) {
	path = strings.TrimRight(path, "/")
	if err := os.Mkdir(path, 0700); err != nil {
		return err
	}
	defer func() {
		if err != nil {
			err = errors.Join(err, os.Remove(path))
		}
	}()

	flags := os.O_RDONLY | unix.O_DIRECTORY | unix.O_NOFOLLOW
	dir, err := os.OpenFile(path, flags, 0)
	if errors.Is(err, fs.ErrPermission) {
		// A restrictive umask can prevent opening the newly created directory.
		if err := unix.Fchmodat(unix.AT_FDCWD, path, 0700, unix.AT_SYMLINK_NOFOLLOW); err != nil {
			return &os.PathError{Op: "chmod private directory", Path: path, Err: err}
		}
		dir, err = os.OpenFile(path, flags, 0)
	}
	if err != nil {
		return err
	}
	defer func() {
		err = errors.Join(err, dir.Close())
	}()
	return chmodExact(dir, 0700)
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

func regularTarget(path string) (bool, error) {
	info, err := os.Lstat(path)
	if errors.Is(err, fs.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if !info.Mode().IsRegular() {
		return false, &os.PathError{Op: "replace non-regular file", Path: path, Err: fs.ErrInvalid}
	}
	return true, nil
}

func openRegular(path string) (*os.File, fs.FileMode, error) {
	path = strings.TrimRight(path, "/")
	// Avoid blocking if a FIFO appears at the leaf before open.
	file, err := os.OpenFile(path, os.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
	if err != nil {
		return nil, 0, err
	}
	info, err := file.Stat()
	if err == nil && !info.Mode().IsRegular() {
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
	if err := chmodExact(file, mode); err != nil {
		return err
	}
	return file.Sync()
}

func chmodExact(file *os.File, mode fs.FileMode) error {
	mode &= permissionBits
	if err := file.Chmod(mode); err != nil {
		return err
	}
	info, err := file.Stat()
	if err != nil {
		return err
	}
	if actual := info.Mode() & permissionBits; actual != mode {
		return fmt.Errorf("%s: permission mode is %v, want %v", file.Name(), actual, mode)
	}
	return nil
}
