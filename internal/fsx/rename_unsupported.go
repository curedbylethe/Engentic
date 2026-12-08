//go:build (!darwin && !linux) || android || ios

package fsx

import "errors"

// RenameNoReplace is unavailable without a native exclusive rename.
func RenameNoReplace(src, dst string) error {
	return errors.ErrUnsupported
}
