//go:build !windows

package install

import (
	"os"
	"syscall"
)

func setUmaskZero() func() {
	old := syscall.Umask(0)
	return func() { syscall.Umask(old) }
}

func notDirErr() error { return syscall.ENOTDIR }

// makeDirLink creates a symlink to a directory (target may be relative or dangling).
func makeDirLink(target, link string) error { return os.Symlink(target, link) }

// makeFileLink creates a symlink to a file (target may be relative or dangling).
func makeFileLink(target, link string) error { return os.Symlink(target, link) }

// modeMatches reports whether got carries the requested POSIX mode bits.
// Windows Perm bits ignore POSIX modes (D5), so the Windows helper accepts
// the platform mapping instead.
func modeMatches(got os.FileMode, want uint32) bool {
	return unixModeFromFS(got) == want
}

const testWindows = false

const exeSuffix = ""

func settlePath(p string) string { return p }

// readlinkMatches reports whether link's stored target equals want.
func readlinkMatches(link, want string) bool {
	got, err := os.Readlink(link)
	return err == nil && got == want
}
