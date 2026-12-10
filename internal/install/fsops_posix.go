//go:build !windows

package install

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"syscall"

	"golang.org/x/sys/unix"

	"github.com/curedbylethe/agent-kit/internal/fsx"
)

func isSymlink(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && isLinkInfo(info)
}

func isLinkInfo(info fs.FileInfo) bool {
	return info.Mode()&os.ModeSymlink != 0
}

func probeWritable(path string) bool {
	return unix.Access(path, unix.W_OK) == nil
}

func createLink(oldname, newname string) error {
	return os.Symlink(oldname, newname)
}

func isRenameOverLinkErr(err error) bool {
	return errors.Is(err, syscall.ENOTDIR)
}

func isVolumeRelPath(rel string) bool { return false }

func samePath(a, b string) bool { return a == b }

func canonicalOwnershipKey(p string) string { return p }

func linkMatchesAt(linkPath, actual, expected string) bool { return actual == expected }

func linkTargetEqual(actual, expected string) bool { return actual == expected }

func desiredLinkTarget(linkPath, target string) string { return target }

func resolveOwnedLink(p string) (string, error) { return filepath.EvalSymlinks(p) }

func openRegularNoFollowFile(p string) (*os.File, error) {
	fd, err := unix.Open(p, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
	if err != nil {
		return nil, err
	}
	f := os.NewFile(uintptr(fd), p)
	info, err := f.Stat()
	if err != nil {
		_ = f.Close()
		return nil, err
	}
	if !info.Mode().IsRegular() {
		_ = f.Close()
		return nil, fmt.Errorf("not a regular file: %s", p)
	}
	return f, nil
}

func replaceLinkPath(src, dst string) error { return os.Rename(src, dst) }

func listDirFD(fd int) ([]string, error) {
	dupFD, err := unix.Dup(fd)
	if err != nil {
		return nil, err
	}
	// Ensure we read from offset 0.
	if _, err := unix.Seek(dupFD, 0, io.SeekStart); err != nil {
		_ = unix.Close(dupFD)
		return nil, err
	}
	f := os.NewFile(uintptr(dupFD), "dirfd")
	defer f.Close()
	names, err := f.Readdirnames(-1)
	if err != nil {
		return nil, err
	}
	slices.Sort(names)
	return names, nil
}

func readlinkAt(dirfd int, name string) (string, error) {
	buf := make([]byte, 256)
	for {
		n, err := unix.Readlinkat(dirfd, name, buf)
		if err != nil {
			return "", err
		}
		if n < len(buf) {
			return string(buf[:n]), nil
		}
		buf = make([]byte, len(buf)*2)
	}
}

func createPrivateBackupDirectoryDirect(target, backup string) (*BackupDirRecord, error) {
	dirFlags := unix.O_RDONLY | unix.O_DIRECTORY | unix.O_NOFOLLOW
	rootFD, err := unix.Open(target, dirFlags, 0)
	if err != nil {
		return nil, err
	}
	defer unix.Close(rootFD)

	if err := fsx.MkdirPrivate(backup); err != nil {
		return nil, err
	}

	var entries []BackupDirEntry
	var copyDir func(fd int, rel string) error
	copyDir = func(fd int, rel string) error {
		names, err := listDirFD(fd)
		if err != nil {
			return err
		}
		for _, name := range names {
			entryRel := name
			if rel != "" {
				entryRel = rel + "/" + name
			}
			var info unix.Stat_t
			if err := unix.Fstatat(fd, name, &info, unix.AT_SYMLINK_NOFOLLOW); err != nil {
				return err
			}
			mode := uint32(info.Mode) & 0o7777
			dest := filepath.Join(backup, filepath.FromSlash(entryRel))
			ftype := info.Mode & unix.S_IFMT
			switch ftype {
			case unix.S_IFDIR:
				childFD, err := unix.Openat(fd, name, dirFlags, 0)
				if err != nil {
					return err
				}
				var cur unix.Stat_t
				err = unix.Fstat(childFD, &cur)
				if err != nil {
					_ = unix.Close(childFD)
					return err
				}
				if cur.Dev != info.Dev || cur.Ino != info.Ino {
					_ = unix.Close(childFD)
					return fmt.Errorf("Backup source changed: %s", filepath.Join(target, filepath.FromSlash(entryRel)))
				}
				if err := fsx.MkdirPrivate(dest); err != nil {
					_ = unix.Close(childFD)
					return err
				}
				entries = append(entries, BackupDirEntry{
					Path: entryRel,
					Mode: mode,
					Type: "directory",
				})
				err = copyDir(childFD, entryRel)
				_ = unix.Close(childFD)
				if err != nil {
					return err
				}
			case unix.S_IFREG:
				srcFD, err := unix.Openat(fd, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
				if err != nil {
					return err
				}
				var cur unix.Stat_t
				err = unix.Fstat(srcFD, &cur)
				if err != nil || cur.Mode&unix.S_IFMT != unix.S_IFREG || cur.Dev != info.Dev || cur.Ino != info.Ino {
					_ = unix.Close(srcFD)
					if err != nil {
						return err
					}
					return fmt.Errorf("Backup source changed type: %s", filepath.Join(target, filepath.FromSlash(entryRel)))
				}
				outFile, err := os.OpenFile(dest, os.O_WRONLY|os.O_CREATE|os.O_EXCL|unix.O_NOFOLLOW, 0o600)
				if err != nil {
					_ = unix.Close(srcFD)
					return err
				}
				srcFile := os.NewFile(uintptr(srcFD), name)
				hasher := sha256.New()
				copyErr := func() error {
					defer srcFile.Close()
					if err := outFile.Chmod(0o600); err != nil {
						_ = outFile.Close()
						return err
					}
					if _, err := io.Copy(io.MultiWriter(outFile, hasher), srcFile); err != nil {
						_ = outFile.Close()
						return err
					}
					if err := outFile.Sync(); err != nil {
						_ = outFile.Close()
						return err
					}
					return outFile.Close()
				}()
				if copyErr != nil {
					_ = os.Remove(dest)
					return copyErr
				}
				entries = append(entries, BackupDirEntry{
					Path:   entryRel,
					Mode:   mode,
					Type:   "file",
					SHA256: hex.EncodeToString(hasher.Sum(nil)),
				})
			case unix.S_IFLNK:
				lt, err := readlinkAt(fd, name)
				if err != nil {
					return err
				}
				if err := os.Symlink(lt, dest); err != nil {
					return err
				}
				entries = append(entries, BackupDirEntry{
					Path:       entryRel,
					Mode:       mode,
					Type:       "symlink",
					LinkTarget: lt,
				})
			default:
				return fmt.Errorf("Unsupported backup entry: %s", filepath.Join(target, filepath.FromSlash(entryRel)))
			}
		}
		return nil
	}

	if err := copyDir(rootFD, ""); err != nil {
		return nil, err
	}
	var rootStat unix.Stat_t
	if err := unix.Fstat(rootFD, &rootStat); err != nil {
		return nil, err
	}
	if entries == nil {
		entries = []BackupDirEntry{}
	}
	return &BackupDirRecord{
		Target:     target,
		BackupDir:  backup,
		ModeBefore: uint32(rootStat.Mode) & 0o7777,
		Entries:    entries,
	}, nil
}

func directoryMatchesBackup(target string, rec *BackupDirRecord) bool {
	expected := make(map[string]BackupDirEntry, len(rec.Entries))
	for _, e := range rec.Entries {
		expected[e.Path] = e
	}
	found := make(map[string]bool, len(rec.Entries))
	dirFlags := unix.O_RDONLY | unix.O_DIRECTORY | unix.O_NOFOLLOW

	var scan func(fd int, rel string) bool
	scan = func(fd int, rel string) bool {
		names, err := listDirFD(fd)
		if err != nil {
			return false
		}
		for _, name := range names {
			key := name
			if rel != "" {
				key = rel + "/" + name
			}
			item, ok := expected[key]
			if !ok {
				return false
			}
			found[key] = true
			var info unix.Stat_t
			if err := unix.Fstatat(fd, name, &info, unix.AT_SYMLINK_NOFOLLOW); err != nil {
				return false
			}
			ftype := info.Mode & unix.S_IFMT
			if item.Type == "symlink" {
				if ftype != unix.S_IFLNK {
					return false
				}
				lt, err := readlinkAt(fd, name)
				if err != nil || lt != item.LinkTarget {
					return false
				}
				continue
			}
			if uint32(info.Mode)&0o7777 != item.Mode {
				return false
			}
			switch {
			case item.Type == "directory" && ftype == unix.S_IFDIR:
				childFD, err := unix.Openat(fd, name, dirFlags, 0)
				if err != nil {
					return false
				}
				var cur unix.Stat_t
				err = unix.Fstat(childFD, &cur)
				ok := err == nil && cur.Dev == info.Dev && cur.Ino == info.Ino && scan(childFD, key)
				_ = unix.Close(childFD)
				if !ok {
					return false
				}
			case item.Type == "file" && ftype == unix.S_IFREG:
				childFD, err := unix.Openat(fd, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
				if err != nil {
					return false
				}
				var cur unix.Stat_t
				err = unix.Fstat(childFD, &cur)
				if err != nil || cur.Mode&unix.S_IFMT != unix.S_IFREG || cur.Dev != info.Dev || cur.Ino != info.Ino {
					_ = unix.Close(childFD)
					return false
				}
				h := sha256.New()
				f := os.NewFile(uintptr(childFD), name)
				_, copyErr := io.Copy(h, f)
				var after unix.Stat_t
				statErr := unix.Fstat(childFD, &after)
				_ = f.Close()
				if copyErr != nil || statErr != nil {
					return false
				}
				if hex.EncodeToString(h.Sum(nil)) != item.SHA256 || after.Mtim != cur.Mtim {
					return false
				}
			default:
				return false
			}
		}
		return true
	}

	rootFD, err := unix.Open(target, dirFlags, 0)
	if err != nil {
		return false
	}
	defer unix.Close(rootFD)
	var rootStat unix.Stat_t
	if err := unix.Fstat(rootFD, &rootStat); err != nil {
		return false
	}
	if uint32(rootStat.Mode)&0o7777 != rec.ModeBefore {
		return false
	}
	if !scan(rootFD, "") {
		return false
	}
	return len(found) == len(expected)
}

func migrationSnapshot(path string) ([]MigrationSnapshotEntry, error) {
	dirFlags := unix.O_RDONLY | unix.O_DIRECTORY | unix.O_NOFOLLOW
	rootFD, err := unix.Open(path, dirFlags, 0)
	if err != nil {
		return nil, err
	}
	defer unix.Close(rootFD)

	entries := []MigrationSnapshotEntry{}
	var scan func(fd int, rel string) error
	scan = func(fd int, rel string) error {
		names, err := listDirFD(fd)
		if err != nil {
			return err
		}
		for _, name := range names {
			entryRel := name
			if rel != "" {
				entryRel = rel + "/" + name
			}
			var info unix.Stat_t
			if err := unix.Fstatat(fd, name, &info, unix.AT_SYMLINK_NOFOLLOW); err != nil {
				return err
			}
			mode := int(uint32(info.Mode) & 0o7777)
			ftype := info.Mode & unix.S_IFMT
			switch ftype {
			case unix.S_IFLNK:
				lt, err := readlinkAt(fd, name)
				if err != nil {
					return err
				}
				entries = append(entries, MigrationSnapshotEntry{entryRel, "symlink", mode, lt})
			case unix.S_IFDIR:
				childFD, err := unix.Openat(fd, name, dirFlags, 0)
				if err != nil {
					return err
				}
				var cur unix.Stat_t
				err = unix.Fstat(childFD, &cur)
				if err != nil {
					_ = unix.Close(childFD)
					return err
				}
				if cur.Dev != info.Dev || cur.Ino != info.Ino {
					_ = unix.Close(childFD)
					return fmt.Errorf("Skill changed while inspecting: %s", filepath.Join(path, filepath.FromSlash(entryRel)))
				}
				entries = append(entries, MigrationSnapshotEntry{entryRel, "directory", mode, nil})
				err = scan(childFD, entryRel)
				_ = unix.Close(childFD)
				if err != nil {
					return err
				}
			case unix.S_IFREG:
				childFD, err := unix.Openat(fd, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
				if err != nil {
					return err
				}
				var cur unix.Stat_t
				err = unix.Fstat(childFD, &cur)
				if err != nil || cur.Mode&unix.S_IFMT != unix.S_IFREG || cur.Dev != info.Dev || cur.Ino != info.Ino {
					_ = unix.Close(childFD)
					if err != nil {
						return err
					}
					return fmt.Errorf("Skill changed while inspecting: %s", filepath.Join(path, filepath.FromSlash(entryRel)))
				}
				h := sha256.New()
				f := os.NewFile(uintptr(childFD), name)
				_, copyErr := io.Copy(h, f)
				var after unix.Stat_t
				statErr := unix.Fstat(childFD, &after)
				_ = f.Close()
				if copyErr != nil {
					return copyErr
				}
				if statErr != nil {
					return statErr
				}
				if after.Mtim != cur.Mtim {
					return fmt.Errorf("Skill changed while inspecting: %s", filepath.Join(path, filepath.FromSlash(entryRel)))
				}
				entries = append(entries, MigrationSnapshotEntry{entryRel, "file", mode, hex.EncodeToString(h.Sum(nil))})
			default:
				return fmt.Errorf("Unsupported skill entry: %s", filepath.Join(path, filepath.FromSlash(entryRel)))
			}
		}
		return nil
	}
	if err := scan(rootFD, ""); err != nil {
		return nil, err
	}
	return entries, nil
}

// resolveNonStrict mirrors Python's Path.resolve(strict=False), following
// symlinks (including dangling ones) up to a bounded hop limit.
func resolveNonStrict(p string) string {
	abs, err := filepath.Abs(p)
	if err != nil {
		return filepath.Clean(p)
	}
	if resolved, err := filepath.EvalSymlinks(abs); err == nil {
		return resolved
	}
	const maxSymlinkHops = 40
	resolved := string(filepath.Separator)
	queue := strings.Split(strings.TrimPrefix(abs, string(filepath.Separator)), string(filepath.Separator))
	hops := 0
	for len(queue) > 0 {
		part := queue[0]
		queue = queue[1:]
		if part == "" || part == "." {
			continue
		}
		if part == ".." {
			resolved = filepath.Dir(resolved)
			continue
		}
		next := filepath.Join(resolved, part)
		info, err := os.Lstat(next)
		if err == nil && info.Mode()&os.ModeSymlink != 0 && hops < maxSymlinkHops {
			linkTarget, readErr := os.Readlink(next)
			if readErr == nil {
				hops++
				if filepath.IsAbs(linkTarget) {
					resolved = string(filepath.Separator)
					targetParts := strings.Split(strings.TrimPrefix(linkTarget, string(filepath.Separator)), string(filepath.Separator))
					queue = append(targetParts, queue...)
				} else {
					targetParts := strings.Split(linkTarget, string(filepath.Separator))
					queue = append(targetParts, queue...)
				}
				continue
			}
		}
		resolved = next
	}
	return filepath.Clean(resolved)
}

func within(parent, child string) bool {
	p := filepath.Clean(parent)
	c := filepath.Clean(child)
	if c == p {
		return true
	}
	if p == "/" {
		return strings.HasPrefix(c, "/")
	}
	return strings.HasPrefix(c, p+"/")
}
