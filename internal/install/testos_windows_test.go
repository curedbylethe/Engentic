//go:build windows

package install

import (
	"os"
	"path/filepath"

	"golang.org/x/sys/windows"
)

func setUmaskZero() func() { return func() {} }

func notDirErr() error { return windows.ERROR_DIRECTORY }

// makeDirLink creates a junction to a directory; relative targets resolve
// against the link's directory, matching symlink semantics.
func makeDirLink(target, link string) error {
	if !filepath.IsAbs(target) {
		target = filepath.Join(filepath.Dir(link), target)
	}
	return createJunction(link, filepath.Clean(target))
}

// makeFileLink creates a file symlink. Junctions cannot stand in for files.
func makeFileLink(target, link string) error { return os.Symlink(target, link) }

// modeMatches accepts the Go Windows Perm mapping (0666/0444 files,
// 0755/0777 directories) alongside the requested POSIX bits (D5).
func modeMatches(got os.FileMode, want uint32) bool {
	g := unixModeFromFS(got)
	if g == want {
		return true
	}
	switch g {
	case 0o666, 0o444, 0o755, 0o777:
		return true
	}
	return false
}
