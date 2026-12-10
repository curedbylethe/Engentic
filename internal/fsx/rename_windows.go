//go:build windows

package fsx

import (
	"errors"
	"fmt"
	"io/fs"
	"os"

	"golang.org/x/sys/windows"
)

// RenameNoReplace moves an entry without replacing an existing destination.
// The caller must control the source parent to prevent leaf changes before
// the move. Symlink and junction (reparse point) sources are refused.
func RenameNoReplace(src, dst string) error {
	src = trimPath(src)
	dst = trimPath(dst)
	info, err := os.Lstat(src)
	if err != nil {
		return err
	}
	if info.Mode()&fs.ModeSymlink != 0 || isReparsePoint(info) {
		return &os.LinkError{Op: "rename symlink", Old: src, New: dst, Err: fs.ErrInvalid}
	}
	srcPtr, err := windows.UTF16PtrFromString(src)
	if err != nil {
		return err
	}
	dstPtr, err := windows.UTF16PtrFromString(dst)
	if err != nil {
		return err
	}
	if err := windows.MoveFileEx(srcPtr, dstPtr, 0); err != nil {
		if errors.Is(err, windows.ERROR_FILE_EXISTS) || errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
			err = fmt.Errorf("%w: %w", fs.ErrExist, err)
		}
		return &os.LinkError{Op: "rename without replacement", Old: src, New: dst, Err: err}
	}
	return nil
}
