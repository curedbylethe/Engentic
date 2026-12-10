//go:build !windows

package cmux

import (
	"os"

	"golang.org/x/sys/unix"
)

func lockRegistryFile(f *os.File) error {
	return unix.Flock(int(f.Fd()), unix.LOCK_EX)
}

func unlockRegistryFile(f *os.File) error {
	return unix.Flock(int(f.Fd()), unix.LOCK_UN)
}
