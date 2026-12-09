package initproj

import (
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"golang.org/x/sys/unix"
)

const (
	maxScanDepth   = 2
	maxManifests   = 200
	maxScanEntries = 2000
	maxFileBytes   = 256 * 1024

	readNoFollow = unix.O_RDONLY | unix.O_NOFOLLOW | unix.O_CLOEXEC | unix.O_NONBLOCK
)

func safeRelative(path string, allowDot bool) bool {
	return fs.ValidPath(path) && !strings.ContainsAny(path, "\\\x00") && (allowDot || path != ".")
}

func forbiddenPath(path string) bool {
	lower := strings.ToLower(strings.ReplaceAll(path, "İ", "i\u0307"))
	for name := range strings.SplitSeq(lower, "/") {
		if strings.Contains(name, "secret") || strings.HasPrefix(name, ".env") ||
			name == ".npmrc" || name == ".pypirc" || strings.HasSuffix(name, ".pem") ||
			strings.HasSuffix(name, ".key") || strings.HasPrefix(name, "id_") ||
			strings.HasPrefix(name, "credentials") {
			return true
		}
	}
	return false
}

func openScanEntry(parent *os.File, name string, flags int) (*os.File, error) {
	dir := unix.AT_FDCWD
	fileName := name
	if parent != nil {
		dir = int(parent.Fd())
		fileName = filepath.Join(parent.Name(), name)
	}
	fd, err := unix.Openat(dir, name, readNoFollow|flags, 0)
	if err != nil {
		return nil, err
	}
	return os.NewFile(uintptr(fd), fileName), nil
}

func scanFiles(root string) (paths []string, unknowns []map[string]any, incomplete bool) {
	dir, err := openScanEntry(nil, root, unix.O_DIRECTORY)
	if err != nil {
		return nil, nil, false
	}
	defer dir.Close()

	remaining := maxScanEntries
	var capDetail string
	var walk func(*os.File, string, int)
	walk = func(dir *os.File, prefix string, depth int) {
		entries, err := dir.ReadDir(remaining + 1)
		remaining -= len(entries)
		if remaining < 0 {
			// Omit the entire directory so enumeration order cannot change the result.
			capDetail = fmt.Sprintf("Reached directory entry scan budget (%d entries); incomplete directory omitted.", maxScanEntries)
			return
		}
		if err != nil && !errors.Is(err, io.EOF) {
			return
		}
		slices.SortFunc(entries, func(a, b os.DirEntry) int { return strings.Compare(a.Name(), b.Name()) })
		var subdirs []string
		for _, entry := range entries {
			name := entry.Name()
			if !safeRelative(name, false) || forbiddenPath(name) {
				continue
			}
			if entry.IsDir() {
				switch name {
				case ".git", "node_modules", "vendor", "target", ".venv", "dist", "build":
					continue
				}
				if depth < maxScanDepth {
					subdirs = append(subdirs, name)
				}
				continue
			}
			if !entry.Type().IsRegular() || !allowlistedFile(prefix, name) {
				continue
			}
			if len(paths) == maxManifests {
				capDetail = fmt.Sprintf("Reached manifest scan cap (%d files); deeper or remaining manifests skipped.", maxManifests)
				return
			}
			paths = append(paths, prefix+name)
		}
		for _, name := range subdirs {
			child, err := openScanEntry(dir, name, unix.O_DIRECTORY)
			if err != nil {
				continue
			}
			walk(child, prefix+name+"/", depth+1)
			child.Close()
			if capDetail != "" {
				return
			}
		}
	}
	walk(dir, "", 0)
	slices.Sort(paths)
	if capDetail != "" {
		unknowns = []map[string]any{{"id": "scan-cap", "detail": capDetail}}
	}
	return paths, unknowns, capDetail != ""
}

func allowlistedFile(prefix, name string) bool {
	switch name {
	case "package.json", "tsconfig.json", "pyproject.toml", "Cargo.toml", "go.mod", "go.work", "Makefile", "justfile":
		return true
	case "CONTRIBUTING.md", "AGENTS.md", "README.md":
		return prefix == ""
	}
	return (prefix == ".github/workflows/" || prefix == ".gitea/workflows/") && strings.HasSuffix(name, ".yml")
}

func readEvidence(root, rel string) (raw []byte, evidence map[string]any, unknown map[string]any) {
	if !safeRelative(rel, false) || forbiddenPath(rel) {
		return nil, nil, nil
	}
	unreadable := func() map[string]any {
		return map[string]any{"id": "unreadable-file", "detail": fmt.Sprintf("Could not read %s.", rel)}
	}
	file, err := openScanEntry(nil, root, unix.O_DIRECTORY)
	if err != nil {
		return nil, nil, unreadable()
	}
	parts := strings.Split(rel, "/")
	for idx, part := range parts {
		flags := unix.O_DIRECTORY
		if idx == len(parts)-1 {
			flags = 0
		}
		next, err := openScanEntry(file, part, flags)
		file.Close()
		if errors.Is(err, unix.ELOOP) || errors.Is(err, unix.ENOTDIR) {
			return nil, nil, nil
		}
		if err != nil {
			return nil, nil, unreadable()
		}
		file = next
	}
	defer file.Close()
	stat, err := file.Stat()
	if err != nil {
		return nil, nil, unreadable()
	}
	if !stat.Mode().IsRegular() {
		return nil, nil, nil
	}
	if stat.Size() <= maxFileBytes {
		raw, err = io.ReadAll(io.LimitReader(file, maxFileBytes+1))
		if err != nil {
			return nil, nil, unreadable()
		}
		if len(raw) <= maxFileBytes {
			return raw, map[string]any{"path": rel, "bytes": len(raw), "sha256": fmt.Sprintf("%x", sha256.Sum256(raw))}, nil
		}
	}
	return nil, nil, map[string]any{
		"id": "file-too-large", "detail": fmt.Sprintf("Skipped %s: exceeds %d byte limit.", rel, maxFileBytes),
	}
}
