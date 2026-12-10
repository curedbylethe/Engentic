//go:build windows

package install

import (
	"errors"
	"io"
	"io/fs"
	"os"

	"golang.org/x/sys/windows"
)

func isExistRenameErr(err error) bool {
	return errors.Is(err, fs.ErrExist) ||
		errors.Is(err, windows.ERROR_ALREADY_EXISTS) ||
		errors.Is(err, windows.ERROR_FILE_EXISTS)
}

// readRegularNoFollow opens p without following a junction or symlink at
// the leaf (FILE_FLAG_OPEN_REPARSE_POINT) and refuses non-regular files.
func readRegularNoFollow(p string) ([]byte, error) {
	f, err := openRegularNoFollowFile(p)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	return io.ReadAll(f)
}

// writeNewFileExactMode creates dst with CREATE_NEW. Windows has no exact
// modes (D5): the mode applies only the read-only bit semantics.
func writeNewFileExactMode(dst string, data []byte, mode fs.FileMode) error {
	f, err := createNewFile(dst)
	if err != nil {
		return err
	}
	if _, err := f.Write(data); err != nil {
		_ = f.Close()
		_ = os.Remove(dst)
		return err
	}
	if err := f.Chmod(mode & fs.ModePerm); err != nil {
		_ = f.Close()
		_ = os.Remove(dst)
		return err
	}
	if err := f.Sync(); err != nil {
		_ = f.Close()
		_ = os.Remove(dst)
		return err
	}
	return f.Close()
}
