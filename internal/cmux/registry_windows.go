//go:build windows

package cmux

import (
	"os"

	"golang.org/x/sys/windows"
)

// Windows counterpart of flock(LOCK_EX): blocking exclusive byte-range lock
// on the registry lock file handle. No FAIL_IMMEDIATELY, mirroring a blocking
// LOCK_EX (no LOCK_NB at any call site); never a no-op.
func lockRegistryFile(f *os.File) error {
	return windows.LockFileEx(windows.Handle(f.Fd()), windows.LOCKFILE_EXCLUSIVE_LOCK, 0, 1, 0, &windows.Overlapped{})
}

func unlockRegistryFile(f *os.File) error {
	return windows.UnlockFileEx(windows.Handle(f.Fd()), 0, 1, 0, &windows.Overlapped{})
}
