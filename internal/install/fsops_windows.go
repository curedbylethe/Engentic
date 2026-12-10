//go:build windows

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
	"strings"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/curedbylethe/agent-kit/internal/fsx"
)

// Windows filesystem layer. Directory links are NTFS junctions created with
// FSCTL_SET_REPARSE_POINT, which needs no administrator rights or Developer
// Mode. A junction reports IsDir=false and ModeIrregular from os.Lstat, so
// links are detected via the reparse-point file attribute, never via
// ModeSymlink alone. Walkers are path-based (Lstat plus a reparse refusal
// per entry, identity via FILE_ID_INFO); the wider race window compared
// with the fd-pinned POSIX walks is accepted and documented in DECISIONS D4.
// Perm bits are ignored by Windows (D5): mode_before records Perm() and
// backup equality skips mode bits.

func isSymlink(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && isLinkInfo(info)
}

// isLinkInfo reports whether info describes a symlink or any reparse point
// (junctions included). The Sys() value from os.Lstat on Windows is the
// stdlib *syscall.Win32FileAttributeData, not the x/sys/windows type.
func isLinkInfo(info fs.FileInfo) bool {
	if info.Mode()&os.ModeSymlink != 0 {
		return true
	}
	attrs, ok := info.Sys().(*syscall.Win32FileAttributeData)
	return ok && attrs.FileAttributes&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0
}

func probeWritable(path string) bool {
	info, err := os.Stat(path)
	if err != nil {
		return false
	}
	if info.IsDir() {
		tmp, err := os.CreateTemp(path, ".agent-kit-write-probe-*")
		if err != nil {
			return false
		}
		name := tmp.Name()
		_ = tmp.Close()
		_ = os.Remove(name)
		return true
	}
	if !info.Mode().IsRegular() {
		return false
	}
	namePtr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return false
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_WRITE, windows.FILE_SHARE_READ, nil,
		windows.OPEN_EXISTING, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return false
	}
	_ = windows.CloseHandle(h)
	return true
}

func createLink(oldname, newname string) error {
	if !filepath.IsAbs(oldname) {
		return &os.PathError{Op: "create junction", Path: newname, Err: fs.ErrInvalid}
	}
	return createJunction(newname, filepath.Clean(oldname))
}

// createJunction converts the empty directory at link into an NTFS junction
// to the absolute target. The buffer construction mirrors Go stdlib's
// createMountPoint helper: names stay NUL-terminated inside PathBuffer
// while length fields exclude the terminators, and ReparseDataLength
// covers the terminators (8 + full path-buffer bytes).
func createJunction(link, target string) error {
	if err := os.Mkdir(link, 0o755); err != nil {
		return err
	}
	fail := func(err error) error {
		_ = os.Remove(link)
		return err
	}
	namePtr, err := windows.UTF16PtrFromString(link)
	if err != nil {
		return fail(err)
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_WRITE, 0, nil, windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		return fail(err)
	}
	// No deferred close: post-open cleanup (fail) removes the link directory,
	// which requires the handle closed first (it is opened with share mode 0).
	subst, err := windows.UTF16FromString(`\??\` + target)
	if err != nil {
		_ = windows.CloseHandle(h)
		return fail(err)
	}
	printName, err := windows.UTF16FromString(target)
	if err != nil {
		_ = windows.CloseHandle(h)
		return fail(err)
	}
	const header = 16
	pathBytes := (len(subst) + len(printName)) * 2
	buf := make([]byte, header+pathBytes)
	*(*uint32)(unsafe.Pointer(&buf[0])) = windows.IO_REPARSE_TAG_MOUNT_POINT
	*(*uint16)(unsafe.Pointer(&buf[4])) = uint16(8 + pathBytes)
	off := func(p int) *uint16 { return (*uint16)(unsafe.Pointer(&buf[p])) }
	*off(8) = 0
	*off(10) = uint16((len(subst) - 1) * 2)
	*off(12) = uint16(len(subst) * 2)
	*off(14) = uint16((len(printName) - 1) * 2)
	copy(buf[header:], junctionUTF16LE(subst))
	copy(buf[header+len(subst)*2:], junctionUTF16LE(printName))

	var returned uint32
	if err := windows.DeviceIoControl(h, windows.FSCTL_SET_REPARSE_POINT,
		&buf[0], uint32(len(buf)), nil, 0, &returned, nil); err != nil {
		_ = windows.CloseHandle(h)
		return fail(err)
	}
	_ = windows.CloseHandle(h)
	return nil
}

func junctionUTF16LE(s []uint16) []byte {
	b := make([]byte, len(s)*2)
	for i, u := range s {
		b[i*2] = byte(u)
		b[i*2+1] = byte(u >> 8)
	}
	return b
}

func isRenameOverLinkErr(err error) bool {
	return errors.Is(err, windows.ERROR_ACCESS_DENIED) ||
		errors.Is(err, windows.ERROR_DIRECTORY) ||
		errors.Is(err, windows.ERROR_ALREADY_EXISTS) ||
		errors.Is(err, windows.ERROR_FILE_EXISTS) ||
		errors.Is(err, fs.ErrExist)
}

func isVolumeRelPath(rel string) bool {
	if strings.HasPrefix(rel, `\`) || strings.HasPrefix(rel, "/") || strings.Contains(rel, `\`) {
		return true
	}
	return len(rel) >= 2 && rel[1] == ':' && (rel[0] >= 'a' && rel[0] <= 'z' || rel[0] >= 'A' && rel[0] <= 'Z')
}

func samePath(a, b string) bool {
	return canonicalOwnershipKey(a) == canonicalOwnershipKey(b)
}

// canonicalOwnershipKey is the case-folded, slash-canonical form used for
// manifest absolute-path keys and case-insensitive path compares. It is
// applied on Windows only; the POSIX counterpart is the identity.
func canonicalOwnershipKey(p string) string {
	if p == "" {
		return ""
	}
	return strings.ToLower(filepath.ToSlash(filepath.Clean(p)))
}

func absForCompare(linkPath, p string) string {
	if !filepath.IsAbs(p) && linkPath != "" {
		p = filepath.Join(filepath.Dir(linkPath), p)
	}
	if abs, err := filepath.Abs(p); err == nil {
		p = abs
	}
	return canonicalOwnershipKey(resolveNonStrict(p))
}

func linkMatchesAt(linkPath, actual, expected string) bool {
	return absForCompare(linkPath, actual) == absForCompare(linkPath, expected)
}

func linkTargetEqual(actual, expected string) bool {
	return linkMatchesAt("", actual, expected)
}

func desiredLinkTarget(linkPath, target string) string {
	if filepath.IsAbs(target) {
		return target
	}
	return filepath.Join(filepath.Dir(linkPath), target)
}

func resolveOwnedLink(p string) (string, error) {
	if lt, err := os.Readlink(p); err == nil && filepath.IsAbs(lt) {
		return filepath.Clean(lt), nil
	}
	return filepath.EvalSymlinks(p)
}

func replaceLinkPath(src, dst string) error {
	err := os.Rename(src, dst)
	if err == nil {
		return nil
	}
	// MoveFileEx refuses to replace a file or junction with a directory
	// junction. Mirror replaceDirectory: move the destination aside, rename
	// the source in, then delete the aside on success or restore it on
	// failure, so the destination is never lost before the replacement lands.
	info, lerr := os.Lstat(dst)
	if lerr != nil || !(isLinkInfo(info) || info.Mode().IsRegular()) {
		return err
	}
	aside := filepath.Join(filepath.Dir(dst), fmt.Sprintf(".%s.agent-kit-replace-%s", filepath.Base(dst), randomHex(16)))
	if merr := os.Rename(dst, aside); merr != nil {
		return err
	}
	if err2 := os.Rename(src, dst); err2 != nil {
		_ = os.Rename(aside, dst)
		return err2
	}
	_ = os.Remove(aside)
	return nil
}

func openPathHandle(p string, access uint32) (windows.Handle, error) {
	namePtr, err := windows.UTF16PtrFromString(p)
	if err != nil {
		return 0, err
	}
	return windows.CreateFile(namePtr, access,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE|windows.FILE_SHARE_DELETE, nil,
		windows.OPEN_EXISTING, windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
}

func openRegularNoFollowFile(p string) (*os.File, error) {
	h, err := openPathHandle(p, windows.GENERIC_READ)
	if err != nil {
		return nil, err
	}
	file := os.NewFile(uintptr(h), p)
	info, err := file.Stat()
	if err == nil && (!info.Mode().IsRegular() || isLinkInfo(info)) {
		err = &os.PathError{Op: "open non-regular file", Path: p, Err: fs.ErrInvalid}
	}
	if err != nil {
		return nil, errors.Join(err, file.Close())
	}
	return file, nil
}

func createNewFile(p string) (*os.File, error) {
	namePtr, err := windows.UTF16PtrFromString(p)
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_WRITE, 0, nil,
		windows.CREATE_NEW, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return nil, err
	}
	return os.NewFile(uintptr(h), p), nil
}

type fileIdentity struct {
	volume uint32
	id     [16]byte
}

// fileIDInfo is 24 bytes: volume serial, padding, then the 16-byte file ID.
type fileIDInfo struct {
	VolumeSerialNumber uint32
	_                  [4]byte
	FileID             [16]byte
}

func identityOfHandle(h windows.Handle) (fileIdentity, error) {
	var info fileIDInfo
	err := windows.GetFileInformationByHandleEx(h, windows.FileIdInfo,
		(*byte)(unsafe.Pointer(&info)), uint32(unsafe.Sizeof(info)))
	if err != nil {
		return fileIdentity{}, err
	}
	return fileIdentity{volume: info.VolumeSerialNumber, id: info.FileID}, nil
}

func identityOfPath(p string) (fileIdentity, error) {
	h, err := openPathHandle(p, windows.GENERIC_READ)
	if err != nil {
		return fileIdentity{}, err
	}
	defer windows.CloseHandle(h)
	return identityOfHandle(h)
}

func readDirNames(dir string) ([]string, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	names := make([]string, 0, len(entries))
	for _, e := range entries {
		names = append(names, e.Name())
	}
	return names, nil
}

func createPrivateBackupDirectoryDirect(target, backup string) (*BackupDirRecord, error) {
	rootInfo, err := os.Lstat(target)
	if err != nil {
		return nil, err
	}
	if !rootInfo.IsDir() || isLinkInfo(rootInfo) {
		return nil, fmt.Errorf("Backup target is not a real directory: %s", target)
	}
	if err := fsx.MkdirPrivate(backup); err != nil {
		return nil, err
	}
	entries := []BackupDirEntry{}
	var copyDir func(dir, rel string) error
	copyDir = func(dir, rel string) error {
		names, err := readDirNames(dir)
		if err != nil {
			return err
		}
		for _, name := range names {
			entryRel := name
			if rel != "" {
				entryRel = rel + "/" + name
			}
			src := filepath.Join(dir, name)
			info, err := os.Lstat(src)
			if err != nil {
				return err
			}
			// Refuse reparse points: never follow junctions into owned trees.
			if isLinkInfo(info) {
				return fmt.Errorf("Unsupported backup entry: %s", src)
			}
			dest := filepath.Join(backup, filepath.FromSlash(entryRel))
			mode := uint32(info.Mode().Perm())
			switch {
			case info.IsDir():
				idBefore, err := identityOfPath(src)
				if err != nil {
					return err
				}
				if err := fsx.MkdirPrivate(dest); err != nil {
					return err
				}
				idAfter, err := identityOfPath(src)
				if err != nil {
					return err
				}
				if idBefore != idAfter {
					return fmt.Errorf("Backup source changed: %s", src)
				}
				entries = append(entries, BackupDirEntry{Path: entryRel, Mode: mode, Type: "directory"})
				if err := copyDir(src, entryRel); err != nil {
					return err
				}
			case info.Mode().IsRegular():
				idBefore, err := identityOfPath(src)
				if err != nil {
					return err
				}
				srcFile, err := openRegularNoFollowFile(src)
				if err != nil {
					return err
				}
				idHandle, err := identityOfHandle(windows.Handle(srcFile.Fd()))
				if err != nil || idHandle != idBefore {
					_ = srcFile.Close()
					if err != nil {
						return err
					}
					return fmt.Errorf("Backup source changed type: %s", src)
				}
				outFile, err := createNewFile(dest)
				if err != nil {
					_ = srcFile.Close()
					return err
				}
				hasher := sha256.New()
				_, copyErr := io.Copy(io.MultiWriter(outFile, hasher), srcFile)
				_ = srcFile.Close()
				if copyErr == nil {
					copyErr = outFile.Sync()
				}
				if cerr := outFile.Close(); copyErr == nil {
					copyErr = cerr
				}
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
			default:
				return fmt.Errorf("Unsupported backup entry: %s", src)
			}
		}
		return nil
	}
	if err := copyDir(target, ""); err != nil {
		return nil, err
	}
	return &BackupDirRecord{
		Target:     target,
		BackupDir:  backup,
		ModeBefore: uint32(rootInfo.Mode().Perm()),
		Entries:    entries,
	}, nil
}

func directoryMatchesBackup(target string, rec *BackupDirRecord) bool {
	expected := make(map[string]BackupDirEntry, len(rec.Entries))
	for _, e := range rec.Entries {
		expected[e.Path] = e
	}
	found := make(map[string]bool, len(rec.Entries))
	rootInfo, err := os.Lstat(target)
	if err != nil || !rootInfo.IsDir() || isLinkInfo(rootInfo) {
		return false
	}
	// Mode bits are skipped on Windows (D5): content, identity, and mtime
	// are compared instead.
	_ = rec.ModeBefore
	var scan func(dir, rel string) bool
	scan = func(dir, rel string) bool {
		names, err := readDirNames(dir)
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
			full := filepath.Join(dir, name)
			info, err := os.Lstat(full)
			if err != nil || isLinkInfo(info) {
				return false
			}
			switch {
			case item.Type == "directory" && info.IsDir():
				if !scan(full, key) {
					return false
				}
			case item.Type == "file" && info.Mode().IsRegular():
				idBefore, err := identityOfPath(full)
				if err != nil {
					return false
				}
				f, err := openRegularNoFollowFile(full)
				if err != nil {
					return false
				}
				before, err := f.Stat()
				if err != nil {
					_ = f.Close()
					return false
				}
				h := sha256.New()
				_, copyErr := io.Copy(h, f)
				after, statErr := f.Stat()
				idAfter, idErr := identityOfHandle(windows.Handle(f.Fd()))
				_ = f.Close()
				if copyErr != nil || statErr != nil || idErr != nil {
					return false
				}
				if hex.EncodeToString(h.Sum(nil)) != item.SHA256 || idBefore != idAfter || !after.ModTime().Equal(before.ModTime()) {
					return false
				}
			default:
				return false
			}
		}
		return true
	}
	if !scan(target, "") {
		return false
	}
	return len(found) == len(expected)
}

func migrationSnapshot(path string) ([]MigrationSnapshotEntry, error) {
	rootInfo, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if !rootInfo.IsDir() || isLinkInfo(rootInfo) {
		return nil, fmt.Errorf("Skill path is not a real directory: %s", path)
	}
	entries := []MigrationSnapshotEntry{}
	var scan func(dir, rel string) error
	scan = func(dir, rel string) error {
		names, err := readDirNames(dir)
		if err != nil {
			return err
		}
		for _, name := range names {
			entryRel := name
			if rel != "" {
				entryRel = rel + "/" + name
			}
			full := filepath.Join(dir, name)
			info, err := os.Lstat(full)
			if err != nil {
				return err
			}
			if isLinkInfo(info) {
				return fmt.Errorf("Unsupported skill entry: %s", full)
			}
			mode := int(info.Mode().Perm())
			switch {
			case info.IsDir():
				idBefore, err := identityOfPath(full)
				if err != nil {
					return err
				}
				idAfter, err := identityOfPath(full)
				if err != nil {
					return err
				}
				if idBefore != idAfter {
					return fmt.Errorf("Skill changed while inspecting: %s", full)
				}
				entries = append(entries, MigrationSnapshotEntry{entryRel, "directory", mode, nil})
				if err := scan(full, entryRel); err != nil {
					return err
				}
			case info.Mode().IsRegular():
				f, err := openRegularNoFollowFile(full)
				if err != nil {
					return err
				}
				before, err := f.Stat()
				if err != nil {
					_ = f.Close()
					return err
				}
				idBefore, err := identityOfHandle(windows.Handle(f.Fd()))
				if err != nil {
					_ = f.Close()
					return err
				}
				h := sha256.New()
				_, copyErr := io.Copy(h, f)
				after, statErr := f.Stat()
				idAfter, idErr := identityOfHandle(windows.Handle(f.Fd()))
				_ = f.Close()
				if copyErr != nil {
					return copyErr
				}
				if statErr != nil {
					return statErr
				}
				if idErr != nil {
					return idErr
				}
				if idBefore != idAfter || !after.ModTime().Equal(before.ModTime()) {
					return fmt.Errorf("Skill changed while inspecting: %s", full)
				}
				entries = append(entries, MigrationSnapshotEntry{entryRel, "file", mode, hex.EncodeToString(h.Sum(nil))})
			default:
				return fmt.Errorf("Unsupported skill entry: %s", full)
			}
		}
		return nil
	}
	if err := scan(path, ""); err != nil {
		return nil, err
	}
	return entries, nil
}

// resolveNonStrict mirrors Python's Path.resolve(strict=False), following
// links (junctions included) up to a bounded hop limit. Volume-aware: the
// drive or UNC root is preserved across relative ".." and link hops.
func resolveNonStrict(p string) string {
	abs, err := filepath.Abs(p)
	if err != nil {
		return filepath.Clean(p)
	}
	if resolved, err := filepath.EvalSymlinks(abs); err == nil {
		return resolved
	}
	vol := filepath.VolumeName(abs)
	resolved := vol + string(filepath.Separator)
	if vol == "" {
		resolved = string(filepath.Separator)
	}
	queue := strings.Split(strings.TrimPrefix(abs[len(vol):], string(filepath.Separator)), string(filepath.Separator))
	const maxLinkHops = 40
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
		if err == nil && isLinkInfo(info) && hops < maxLinkHops {
			linkTarget, readErr := os.Readlink(next)
			if readErr == nil {
				hops++
				if filepath.IsAbs(linkTarget) {
					v2 := filepath.VolumeName(linkTarget)
					resolved = v2 + string(filepath.Separator)
					if v2 == "" {
						resolved = string(filepath.Separator)
					}
					targetParts := strings.Split(strings.TrimPrefix(linkTarget[len(v2):], string(filepath.Separator)), string(filepath.Separator))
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
	// Settle the longest existing prefix: EvalSymlinks canonicalizes 8.3
	// short names (RUNNER~1) to long form, but the lexical walk above keeps
	// them, so a dangling tail under a short-named dir mismatches the
	// long-form prefix of an existing sibling dir.
	var suffix []string
	for cur := filepath.Clean(resolved); ; {
		if ev, err := filepath.EvalSymlinks(cur); err == nil {
			parts := append([]string{ev}, suffix...)
			return filepath.Clean(filepath.Join(parts...))
		}
		parent := filepath.Dir(cur)
		if parent == cur {
			break
		}
		suffix = append([]string{filepath.Base(cur)}, suffix...)
		cur = parent
	}
	return filepath.Clean(resolved)
}

func within(parent, child string) bool {
	p := filepath.Clean(resolveNonStrict(parent))
	c := filepath.Clean(resolveNonStrict(child))
	if !strings.EqualFold(filepath.VolumeName(p), filepath.VolumeName(c)) {
		return false
	}
	pf := strings.ToLower(filepath.ToSlash(p))
	cf := strings.ToLower(filepath.ToSlash(c))
	if cf == pf {
		return true
	}
	if strings.HasSuffix(pf, "/") {
		return strings.HasPrefix(cf, pf)
	}
	return strings.HasPrefix(cf, pf+"/")
}
