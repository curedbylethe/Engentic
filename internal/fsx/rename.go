//go:build (darwin || linux) && !android && !ios

package fsx

import (
	"io/fs"
	"os"
	"strings"
)

// RenameNoReplace moves an entry without replacing an existing destination.
// The caller must control the source parent to prevent leaf changes before
// rename. The native operation never follows the endpoints.
func RenameNoReplace(src, dst string) error {
	src = strings.TrimRight(src, "/")
	dst = strings.TrimRight(dst, "/")
	info, err := os.Lstat(src)
	if err != nil {
		return err
	}
	if info.Mode()&fs.ModeSymlink != 0 {
		return &os.LinkError{Op: "rename symlink", Old: src, New: dst, Err: fs.ErrInvalid}
	}
	if err := renameNoReplace(src, dst); err != nil {
		return &os.LinkError{Op: "rename without replacement", Old: src, New: dst, Err: err}
	}
	return nil
}
