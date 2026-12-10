//go:build windows

package initproj

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"syscall"

	"golang.org/x/sys/windows"
)

// Windows has no dirfd/openat: walk by path, Lstat-ing each entry and
// refusing reparse points before opening. The race window vs the fd-pinned
// POSIX walk is wider (a component can swap between Lstat and open); the
// open uses FILE_FLAG_OPEN_REPARSE_POINT and re-checks the attribute on the
// handle, so a swapped-in link at the leaf is still refused, not followed.
func isReparsePoint(info fs.FileInfo) bool {
	// os.Lstat/os.File.Stat on Windows return *syscall.Win32FileAttributeData
	// (stdlib), not the x/sys/windows type; assert the stdlib one.
	attrs, ok := info.Sys().(*syscall.Win32FileAttributeData)
	return ok && attrs.FileAttributes&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0
}

func openScanRoot(root string) (*os.File, error) {
	return openScanPath(root, true)
}

func openScanChild(parent *os.File, name string, isDir bool) (*os.File, error) {
	return openScanPath(filepath.Join(parent.Name(), name), isDir)
}

func openScanPath(path string, isDir bool) (*os.File, error) {
	info, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if isReparsePoint(info) || info.Mode()&fs.ModeSymlink != 0 {
		return nil, fmt.Errorf("%w: %s", errScanRefused, path)
	}
	if isDir && !info.IsDir() {
		return nil, fmt.Errorf("%w: %s", errScanRefused, path)
	}
	namePtr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_READ,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE|windows.FILE_SHARE_DELETE, nil,
		windows.OPEN_EXISTING, windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		if errors.Is(err, windows.ERROR_DIRECTORY) {
			return nil, fmt.Errorf("%w: %w", errScanRefused, err)
		}
		return nil, err
	}
	file := os.NewFile(uintptr(h), path)
	if st, err := file.Stat(); err != nil {
		return nil, errors.Join(err, file.Close())
	} else if isReparsePoint(st) || st.Mode()&fs.ModeSymlink != 0 {
		return nil, errors.Join(fmt.Errorf("%w: %s", errScanRefused, path), file.Close())
	}
	return file, nil
}
