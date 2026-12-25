package fsx

import (
	"errors"
	"io"
)

// ReadRegular reads a regular file without following a symlink at the leaf.
func ReadRegular(path string) ([]byte, error) {
	file, _, err := openRegular(path)
	if err != nil {
		return nil, err
	}
	data, err := io.ReadAll(file)
	return data, errors.Join(err, file.Close())
}
