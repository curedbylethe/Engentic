package install

import (
	"crypto/rand"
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
	"time"

	"golang.org/x/sys/unix"

	"github.com/curedbylethe/agent-kit/internal/fsx"
)

// Test-only fault-injection hooks. Production code never sets these.
var (
	atomicWriteHook         func(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error
	writeManifestHook       func(path string, manifest *BackupManifest) error
	createBackupDirTreeHook func(target, backup string) (*BackupDirRecord, error)
	replacePathHook         func(src, dst string) error
	symlinkHook             func(oldname, newname string) error
	removeAllStagedHook     func(path string) error
	beforeTOCTOUCheckHook   func()
)

func unixModeFromFS(m fs.FileMode) uint32 {
	out := uint32(m & fs.ModePerm)
	if m&fs.ModeSetuid != 0 {
		out |= 0o4000
	}
	if m&fs.ModeSetgid != 0 {
		out |= 0o2000
	}
	if m&fs.ModeSticky != 0 {
		out |= 0o1000
	}
	return out
}

func fsModeFromUnix(u uint32) fs.FileMode {
	out := fs.FileMode(u & 0o777)
	if u&0o4000 != 0 {
		out |= fs.ModeSetuid
	}
	if u&0o2000 != 0 {
		out |= fs.ModeSetgid
	}
	if u&0o1000 != 0 {
		out |= fs.ModeSticky
	}
	return out
}

func sha256Bytes(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func sha256File(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func randomHex(nBytes int) string {
	b := make([]byte, nBytes)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func isSymlink(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && info.Mode()&os.ModeSymlink != 0
}

func isRealDir(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && info.IsDir()
}

func isRegularFileNoFollow(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && info.Mode().IsRegular()
}

func pathExistsFollow(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func pathExistsNoFollow(path string) bool {
	_, err := os.Lstat(path)
	return err == nil
}

func isDirFollow(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.IsDir()
}

func isRegularFileFollow(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.Mode().IsRegular()
}

func isWritable(path string) bool {
	return unix.Access(path, unix.W_OK) == nil
}

func replacePath(src, dst string) error {
	if replacePathHook != nil {
		return replacePathHook(src, dst)
	}
	return os.Rename(src, dst)
}

func createSymlink(oldname, newname string) error {
	if symlinkHook != nil {
		return symlinkHook(oldname, newname)
	}
	return os.Symlink(oldname, newname)
}

func removeAllStaged(path string) error {
	if removeAllStagedHook != nil {
		return removeAllStagedHook(path)
	}
	return os.RemoveAll(path)
}

func atomicWriteBytes(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) error {
	if atomicWriteHook != nil {
		return atomicWriteHook(target, data, mode, allowReplaceSymlink)
	}
	return atomicWriteBytesDirect(target, data, mode, allowReplaceSymlink)
}

func atomicWriteBytesDirect(target string, data []byte, mode fs.FileMode, allowReplaceSymlink bool) (err error) {
	parent := filepath.Dir(target)
	if err := os.MkdirAll(parent, 0o755); err != nil {
		return err
	}
	if !allowReplaceSymlink || !isSymlink(target) {
		return fsx.AtomicWrite(target, data, mode)
	}
	// Used only for rollback --force replacing a symlinked target without following it.
	tmp, err := os.CreateTemp(parent, "."+filepath.Base(target)+".*.tmp")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer func() {
		if err != nil {
			_ = os.Remove(tmpName)
		}
	}()
	if _, err = tmp.Write(data); err != nil {
		_ = tmp.Close()
		return err
	}
	if err = tmp.Chmod(mode); err != nil {
		_ = tmp.Close()
		return err
	}
	if err = tmp.Sync(); err != nil {
		_ = tmp.Close()
		return err
	}
	if err = tmp.Close(); err != nil {
		return err
	}
	if isRealDir(target) {
		return fmt.Errorf("Sync target is a directory, not a file: %s", target)
	}
	return replacePath(tmpName, target)
}

func atomicSymlinkReplace(target, linkTarget string) error {
	parent := filepath.Dir(target)
	if err := os.MkdirAll(parent, 0o755); err != nil {
		return err
	}
	tmpPath := filepath.Join(parent, fmt.Sprintf(".%s.%d.%s.tmp", filepath.Base(target), os.Getpid(), randomHex(4)))
	if err := createSymlink(linkTarget, tmpPath); err != nil {
		return err
	}
	if err := replacePath(tmpPath, target); err != nil {
		_ = os.Remove(tmpPath)
		return err
	}
	return nil
}

func replaceDirectory(source, target string) error {
	err := replacePath(source, target)
	if err == nil {
		return nil
	}
	// macOS rejects rename of a directory over a symlink with ENOTDIR.
	if !errors.Is(err, syscall.ENOTDIR) || !isSymlink(target) {
		return err
	}
	aside := filepath.Join(filepath.Dir(target), fmt.Sprintf(".%s.agent-kit-replace-%s", filepath.Base(target), randomHex(16)))
	if renameErr := os.Rename(target, aside); renameErr != nil {
		return renameErr
	}
	if err2 := replacePath(source, target); err2 != nil {
		_ = os.Rename(aside, target)
		return err2
	}
	_ = os.Remove(aside)
	return nil
}

func createBackupDir(backupRoot string) (ts, bdir, filesDir string, err error) {
	now := time.Now().UTC()
	baseTS := fmt.Sprintf("%s_%06dZ", now.Format("20060102T150405"), now.Nanosecond()/1000)
	if err := os.MkdirAll(backupRoot, 0o700); err != nil {
		return "", "", "", err
	}
	if err := os.Chmod(backupRoot, 0o700); err != nil {
		return "", "", "", err
	}
	ts = baseTS
	suffix := 0
	for {
		bdir = filepath.Join(backupRoot, ts)
		err = fsx.MkdirPrivate(bdir)
		if err == nil {
			break
		}
		if errors.Is(err, fs.ErrExist) {
			suffix++
			ts = fmt.Sprintf("%s_%d", baseTS, suffix)
			continue
		}
		return "", "", "", err
	}
	filesDir = filepath.Join(bdir, "files")
	if err := fsx.MkdirPrivate(filesDir); err != nil {
		return "", "", "", err
	}
	return ts, bdir, filesDir, nil
}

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

func createPrivateBackupDirectory(target, backup string) (*BackupDirRecord, error) {
	if createBackupDirTreeHook != nil {
		return createBackupDirTreeHook(target, backup)
	}
	return createPrivateBackupDirectoryDirect(target, backup)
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

func validateRelativeBackupPath(rel string) ([]string, error) {
	if rel == "" || strings.HasPrefix(rel, "/") {
		return nil, fmt.Errorf("Invalid backup entry: %s", rel)
	}
	parts := strings.Split(rel, "/")
	for _, part := range parts {
		if part == "" || part == "." || part == ".." {
			return nil, fmt.Errorf("Invalid backup entry: %s", rel)
		}
	}
	return parts, nil
}

func restoreBackupDirectory(rec *BackupDirRecord) error {
	target := rec.Target
	backup := rec.BackupDir
	if rec.StagedDirectory != "" {
		if directoryMatchesBackup(rec.StagedDirectory, rec) && (isSymlink(target) || !pathExistsFollow(target)) {
			return replaceDirectory(rec.StagedDirectory, target)
		}
	}
	if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
		return err
	}
	stage, err := os.MkdirTemp(filepath.Dir(target), "."+filepath.Base(target)+".")
	if err != nil {
		return err
	}
	defer func() {
		if pathExistsNoFollow(stage) {
			_ = os.Chmod(stage, 0o700)
			_ = filepath.WalkDir(stage, func(p string, d fs.DirEntry, err error) error {
				if err == nil && d.IsDir() && !isSymlink(p) {
					_ = os.Chmod(p, 0o700)
				}
				return nil
			})
			_ = os.RemoveAll(stage)
		}
	}()

	for _, item := range rec.Entries {
		if _, err := validateRelativeBackupPath(item.Path); err != nil {
			return err
		}
		dest := filepath.Join(stage, filepath.FromSlash(item.Path))
		switch item.Type {
		case "directory":
			if err := fsx.MkdirPrivate(dest); err != nil {
				return err
			}
		case "file":
			srcFD, err := unix.Open(filepath.Join(backup, filepath.FromSlash(item.Path)), unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
			if err != nil {
				return err
			}
			srcFile := os.NewFile(uintptr(srcFD), item.Path)
			outFile, err := os.OpenFile(dest, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
			if err != nil {
				_ = srcFile.Close()
				return err
			}
			_, copyErr := io.Copy(outFile, srcFile)
			syncErr := outFile.Sync()
			closeErr := outFile.Close()
			_ = srcFile.Close()
			if copyErr != nil {
				return copyErr
			}
			if syncErr != nil {
				return syncErr
			}
			if closeErr != nil {
				return closeErr
			}
			if err := os.Chmod(dest, fsModeFromUnix(item.Mode)); err != nil {
				return err
			}
		case "symlink":
			if err := os.Symlink(item.LinkTarget, dest); err != nil {
				return err
			}
		default:
			return fmt.Errorf("Invalid backup entry type: %s", item.Type)
		}
	}
	for i := len(rec.Entries) - 1; i >= 0; i-- {
		item := rec.Entries[i]
		if item.Type == "directory" {
			if err := os.Chmod(filepath.Join(stage, filepath.FromSlash(item.Path)), fsModeFromUnix(item.Mode)); err != nil {
				return err
			}
		}
	}
	if err := os.Chmod(stage, fsModeFromUnix(rec.ModeBefore)); err != nil {
		return err
	}
	if isRealDir(target) {
		if err := os.RemoveAll(target); err != nil {
			return err
		}
	} else if isRegularFileNoFollow(target) {
		if err := os.Remove(target); err != nil {
			return err
		}
	}
	return replaceDirectory(stage, target)
}

// MigrationSnapshotEntry is encoded as a 4-element JSON array [rel, kind, mode, value]
// matching Python's _migration_snapshot tuples for review_token parity.
type MigrationSnapshotEntry [4]any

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

func snapshotsEqual(a, b []MigrationSnapshotEntry) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

// embeddedSkillSnapshot builds a canonical MigrationSnapshotEntry slice for skills/<name>
// directly from an embedded AssetBundle filesystem using materialized modes (0755 dirs, 0644 files).
func embeddedSkillSnapshot(assets fs.FS, skillName string) ([]MigrationSnapshotEntry, error) {
	if assets == nil {
		return nil, errors.New("asset filesystem is nil")
	}
	root := "skills/" + skillName
	if _, err := fs.Stat(assets, root); err != nil {
		return nil, err
	}
	entries := []MigrationSnapshotEntry{}
	var scan func(dir, relPrefix string) error
	scan = func(dir, relPrefix string) error {
		items, err := fs.ReadDir(assets, dir)
		if err != nil {
			return err
		}
		names := make([]string, 0, len(items))
		byName := make(map[string]fs.DirEntry, len(items))
		for _, it := range items {
			names = append(names, it.Name())
			byName[it.Name()] = it
		}
		slices.Sort(names)
		for _, name := range names {
			it := byName[name]
			rel := name
			if relPrefix != "" {
				rel = relPrefix + "/" + name
			}
			full := dir + "/" + name
			if it.IsDir() {
				entries = append(entries, MigrationSnapshotEntry{rel, "directory", 0o755, nil})
				if err := scan(full, rel); err != nil {
					return err
				}
			} else {
				data, err := fs.ReadFile(assets, full)
				if err != nil {
					return err
				}
				entries = append(entries, MigrationSnapshotEntry{rel, "file", 0o644, sha256Bytes(data)})
			}
		}
		return nil
	}
	if err := scan(root, ""); err != nil {
		return nil, err
	}
	return entries, nil
}

func checkMigrationAncestors(path, home string) error {
	cleanHome := filepath.Clean(home)
	cur := filepath.Dir(filepath.Clean(path))
	for {
		if isSymlink(cur) {
			return fmt.Errorf("Refusing migration through symlinked ancestor: %s", cur)
		}
		parent := filepath.Dir(cur)
		if cur == cleanHome || cur == parent {
			break
		}
		cur = parent
	}
	return nil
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

func targetIdentity(p string) string {
	clean := filepath.Clean(p)
	return filepath.Join(resolveNonStrict(filepath.Dir(clean)), filepath.Base(clean))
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

func preflightWriteTarget(target string, allowCreateParent bool) error {
	if isSymlink(target) {
		lt, _ := os.Readlink(target)
		return fmt.Errorf("Refusing to overwrite symlinked rule target: %s -> %s", target, lt)
	}
	if isDirFollow(target) {
		return fmt.Errorf("Sync target is a directory, not a file: %s", target)
	}
	if pathExistsFollow(target) && !isRegularFileFollow(target) {
		return fmt.Errorf("Sync target is not a regular file: %s", target)
	}
	parent := filepath.Dir(target)
	if !isDirFollow(parent) {
		if !allowCreateParent {
			return fmt.Errorf("Target parent directory does not exist: %s", parent)
		}
		anc := parent
		for !pathExistsFollow(anc) && anc != filepath.Dir(anc) {
			anc = filepath.Dir(anc)
		}
		if !isDirFollow(anc) || !isWritable(anc) {
			return fmt.Errorf("Target ancestor directory is not writable: %s", anc)
		}
		return nil
	}
	if !isWritable(parent) {
		return fmt.Errorf("Target parent directory is not writable: %s", parent)
	}
	if pathExistsFollow(target) && !isWritable(target) {
		return fmt.Errorf("Sync target is not writable: %s", target)
	}
	return nil
}

func verifyUnchangedBeforeWrite(target string, existed bool, expectedBeforeSHA *string) error {
	if existed {
		if !isRegularFileFollow(target) || isSymlink(target) {
			return fmt.Errorf("Target changed between planning and mutation (no longer a regular file): %s", target)
		}
		curSHA, err := sha256File(target)
		if err != nil {
			return err
		}
		if expectedBeforeSHA == nil || curSHA != *expectedBeforeSHA {
			return fmt.Errorf("Target changed between planning and mutation: %s", target)
		}
	} else {
		if pathExistsFollow(target) || isSymlink(target) {
			return fmt.Errorf("Target appeared between planning and mutation: %s", target)
		}
	}
	return nil
}

// shellQuote matches Python's shlex.quote.
func shellQuote(s string) string {
	if s == "" {
		return "''"
	}
	safe := true
	for i := 0; i < len(s); i++ {
		c := s[i]
		isSafe := (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune("_@%+=:,./-", rune(c))
		if !isSafe {
			safe = false
			break
		}
	}
	if safe {
		return s
	}
	return "'" + strings.ReplaceAll(s, "'", `'"'"'`) + "'"
}
