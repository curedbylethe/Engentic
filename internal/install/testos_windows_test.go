//go:build windows

package install

import (
	"os"
	"path/filepath"
	"strings"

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

// modeMatches accepts the Go Windows Perm mapping alongside the requested
// POSIX bits (D5): directories report 0777/0755, regular files 0666.
func modeMatches(got os.FileMode, want uint32) bool {
	g := unixModeFromFS(got)
	if g == want {
		return true
	}
	if got.IsDir() {
		return g == 0o777 || g == 0o755
	}
	if got.IsRegular() {
		return g == 0o666
	}
	return false
}

const testWindows = true

const exeSuffix = ".exe"

func settlePath(p string) string {
	if resolved, err := filepath.EvalSymlinks(p); err == nil {
		return resolved
	}
	return filepath.Clean(p)
}

// readlinkMatches reports whether link's stored target equals want. Junction
// targets are stored absolute, so a relative want also matches its
// link-dir-joined form; comparison is case-insensitive (NTFS).
func readlinkMatches(link, want string) bool {
	got, err := os.Readlink(link)
	if err != nil {
		return false
	}
	gotClean := filepath.Clean(got)
	candidates := []string{want, filepath.FromSlash(want)}
	if !filepath.IsAbs(want) {
		candidates = append(candidates, filepath.Join(filepath.Dir(link), filepath.FromSlash(want)))
	}
	for _, c := range candidates {
		if strings.EqualFold(filepath.Clean(c), gotClean) {
			return true
		}
	}
	return false
}
