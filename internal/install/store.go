package install

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"unicode/utf8"

	"golang.org/x/sys/unix"

	agentkit "github.com/curedbylethe/agent-kit"
	"github.com/curedbylethe/agent-kit/internal/fsx"
)

// AssetBundle carries the version string and asset filesystem used by the Go installer.
// Production commands use DefaultAssetBundle (embedded via go:embed).
type AssetBundle struct {
	Version string
	FS      fs.FS
}

// ReleaseMeta is written to RELEASE.json inside each immutable materialized release directory.
type ReleaseMeta struct {
	Version    string `json:"version"`
	TreeSHA256 string `json:"tree_sha256"`
}

// MaterializedAssetRoots lists the embedded directory trees written into each release directory.
var MaterializedAssetRoots = []string{"skills", "contracts", "rules", "schemas", "hooks", "adapters"}

// SharedStoreAssets lists the stable asset symlinks maintained under $HOME/.agents/agent-kit/.
var SharedStoreAssets = []string{"contracts", "rules", "schemas", "hooks"}

// DefaultAssetBundle returns the embedded assets and VERSION compiled into the binary.
func DefaultAssetBundle() AssetBundle {
	return AssetBundle{
		Version: strings.TrimSpace(agentkit.Version),
		FS:      agentkit.Assets,
	}
}

func resolveAssetBundle(opts PlanOptions) AssetBundle {
	if opts.Assets != nil {
		b := *opts.Assets
		if b.FS == nil {
			b.FS = agentkit.Assets
		}
		if strings.TrimSpace(b.Version) == "" {
			b.Version = readVersionFromFS(b.FS)
		}
		b.Version = strings.TrimSpace(b.Version)
		return b
	}
	if opts.RepoRoot != "" {
		dirFS := os.DirFS(resolveNonStrict(opts.RepoRoot))
		return AssetBundle{
			Version: readVersionFromFS(dirFS),
			FS:      dirFS,
		}
	}
	return DefaultAssetBundle()
}

func readVersionFromFS(assets fs.FS) string {
	if assets != nil {
		if data, err := fs.ReadFile(assets, "VERSION"); err == nil {
			if v := strings.TrimSpace(string(data)); v != "" {
				return v
			}
		}
	}
	return strings.TrimSpace(agentkit.Version)
}

func validateReleaseVersion(version string) error {
	if version == "" || strings.ContainsAny(version, "/\\ \t\r\n") || version == "." || version == ".." || strings.Contains(version, "..") {
		return fmt.Errorf("invalid release version %q", version)
	}
	return nil
}

// ComputeAssetDigest returns a deterministic SHA-256 hex digest over all materialized asset files.
func ComputeAssetDigest(assets fs.FS) (string, error) {
	if assets == nil {
		return "", errors.New("asset filesystem is nil")
	}
	var paths []string
	for _, root := range MaterializedAssetRoots {
		if _, err := fs.Stat(assets, root); err != nil {
			if errors.Is(err, fs.ErrNotExist) {
				continue
			}
			return "", err
		}
		err := fs.WalkDir(assets, root, func(p string, d fs.DirEntry, walkErr error) error {
			if walkErr != nil {
				return walkErr
			}
			if !d.IsDir() {
				paths = append(paths, p)
			}
			return nil
		})
		if err != nil {
			return "", err
		}
	}
	slices.Sort(paths)
	h := sha256.New()
	for _, p := range paths {
		data, err := fs.ReadFile(assets, p)
		if err != nil {
			return "", err
		}
		fmt.Fprintf(h, "%x %q\n", sha256.Sum256(data), p)
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// ReleaseIdentity computes the canonical release ID (<version>-<digest12>), version, and full digest.
func ReleaseIdentity(bundle AssetBundle) (releaseID, version, digest string, err error) {
	version = strings.TrimSpace(bundle.Version)
	if version == "" {
		version = readVersionFromFS(bundle.FS)
	}
	if err := validateReleaseVersion(version); err != nil {
		return "", "", "", err
	}
	digest, err = ComputeAssetDigest(bundle.FS)
	if err != nil {
		return "", "", "", err
	}
	return fmt.Sprintf("%s-%s", version, digest[:12]), version, digest, nil
}

// AssembleRulesFromFS reads rules/{core,style,tools}.md from an asset filesystem in order.
func AssembleRulesFromFS(assets fs.FS) (string, error) {
	if assets == nil {
		return "", errors.New("asset filesystem is nil")
	}
	var parts []string
	for _, name := range ruleFileNames {
		p := path.Join("rules", name)
		info, err := fs.Stat(assets, p)
		if err != nil {
			if errors.Is(err, fs.ErrNotExist) {
				continue
			}
			return "", err
		}
		if !info.Mode().IsRegular() {
			continue
		}
		data, err := fs.ReadFile(assets, p)
		if err != nil {
			return "", err
		}
		if !utf8.Valid(data) {
			return "", fmt.Errorf("invalid UTF-8 in rule file %s", p)
		}
		parts = append(parts, pyTrimSpace(string(data)))
	}
	return strings.Join(parts, "\n\n") + "\n", nil
}

// DiscoverSkillsFromFS lists sorted skill names under skills/ that contain SKILL.md.
func DiscoverSkillsFromFS(assets fs.FS) []string {
	if assets == nil {
		return nil
	}
	entries, err := fs.ReadDir(assets, "skills")
	if err != nil {
		return nil
	}
	var names []string
	for _, entry := range entries {
		if !entry.IsDir() {
			continue
		}
		skillMD := path.Join("skills", entry.Name(), "SKILL.md")
		info, err := fs.Stat(assets, skillMD)
		if err == nil && info.Mode().IsRegular() {
			names = append(names, entry.Name())
		}
	}
	slices.Sort(names)
	return names
}

func materializedFileMode(relSlash string) fs.FileMode {
	if strings.HasPrefix(relSlash, "hooks/") && strings.HasSuffix(relSlash, ".sh") {
		return 0o755
	}
	return 0o644
}

// VerifyReleaseDir validates RELEASE.json and recomputes the on-disk tree digest of releaseDir,
// refusing symlinks, non-regular entries, or any digest/version mismatch.
func VerifyReleaseDir(releaseDir, expectedVersion, expectedDigest string) (*ReleaseMeta, error) {
	if isSymlink(releaseDir) || !isRealDir(releaseDir) {
		return nil, fmt.Errorf("release path is not a real directory: %s", releaseDir)
	}
	metaPath := filepath.Join(releaseDir, "RELEASE.json")
	metaFD, err := unix.Open(metaPath, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
	if err != nil {
		return nil, fmt.Errorf("cannot open RELEASE.json in %s: %w", releaseDir, err)
	}
	metaFile := os.NewFile(uintptr(metaFD), metaPath)
	metaInfo, statErr := metaFile.Stat()
	if statErr != nil || !metaInfo.Mode().IsRegular() {
		_ = metaFile.Close()
		if statErr != nil {
			return nil, statErr
		}
		return nil, fmt.Errorf("RELEASE.json is not a regular file: %s", metaPath)
	}
	rawMeta, readErr := os.ReadFile(metaPath)
	_ = metaFile.Close()
	if readErr != nil {
		return nil, readErr
	}
	var meta ReleaseMeta
	if err := json.Unmarshal(rawMeta, &meta); err != nil {
		return nil, fmt.Errorf("invalid RELEASE.json in %s: %w", releaseDir, err)
	}
	if meta.Version == "" || meta.TreeSHA256 == "" {
		return nil, fmt.Errorf("incomplete RELEASE.json in %s", releaseDir)
	}
	if expectedVersion != "" && meta.Version != expectedVersion {
		return nil, fmt.Errorf("release version mismatch in %s: got %q, want %q", releaseDir, meta.Version, expectedVersion)
	}
	if expectedDigest != "" && meta.TreeSHA256 != expectedDigest {
		return nil, fmt.Errorf("release digest mismatch in %s: got %q, want %q", releaseDir, meta.TreeSHA256, expectedDigest)
	}

	var relPaths []string
	var scan func(dir, relPrefix string) error
	scan = func(dir, relPrefix string) error {
		entries, err := os.ReadDir(dir)
		if err != nil {
			return err
		}
		for _, entry := range entries {
			name := entry.Name()
			full := filepath.Join(dir, name)
			info, err := os.Lstat(full)
			if err != nil {
				return err
			}
			rel := name
			if relPrefix != "" {
				rel = relPrefix + "/" + name
			}
			if info.Mode()&os.ModeSymlink != 0 {
				return fmt.Errorf("unexpected symlink inside release directory: %s", full)
			}
			if info.IsDir() {
				if err := scan(full, rel); err != nil {
					return err
				}
				continue
			}
			if !info.Mode().IsRegular() {
				return fmt.Errorf("unexpected non-regular entry inside release directory: %s", full)
			}
			if rel == "RELEASE.json" {
				continue
			}
			relPaths = append(relPaths, rel)
		}
		return nil
	}
	if err := scan(releaseDir, ""); err != nil {
		return nil, err
	}
	slices.Sort(relPaths)
	h := sha256.New()
	for _, rel := range relPaths {
		data, err := os.ReadFile(filepath.Join(releaseDir, filepath.FromSlash(rel)))
		if err != nil {
			return nil, err
		}
		fmt.Fprintf(h, "%x %q\n", sha256.Sum256(data), rel)
	}
	actualDigest := hex.EncodeToString(h.Sum(nil))
	if actualDigest != meta.TreeSHA256 {
		return nil, fmt.Errorf("release contents in %s do not match RELEASE.json digest (got %s, recorded %s)", releaseDir, actualDigest, meta.TreeSHA256)
	}
	if expectedDigest != "" && actualDigest != expectedDigest {
		return nil, fmt.Errorf("release contents in %s do not match expected digest (got %s, want %s)", releaseDir, actualDigest, expectedDigest)
	}
	return &meta, nil
}

func writeNewFileExactMode(dst string, data []byte, mode fs.FileMode) error {
	f, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL|unix.O_NOFOLLOW, mode)
	if err != nil {
		return err
	}
	if _, err := f.Write(data); err != nil {
		_ = f.Close()
		_ = os.Remove(dst)
		return err
	}
	if err := f.Chmod(mode); err != nil {
		_ = f.Close()
		_ = os.Remove(dst)
		return err
	}
	if err := f.Sync(); err != nil {
		_ = f.Close()
		_ = os.Remove(dst)
		return err
	}
	return f.Close()
}

func mkdirExactMode(dst string, mode fs.FileMode) error {
	if err := os.MkdirAll(dst, mode); err != nil {
		return err
	}
	return os.Chmod(dst, mode)
}

func syncDirPath(dir string) {
	if f, err := os.Open(dir); err == nil {
		_ = f.Sync()
		_ = f.Close()
	}
}

// MaterializeRelease writes an immutable release directory under
// $HOME/.agents/agent-kit/releases/<version>-<digest12>/ via a temp directory and no-replace rename.
// If the release already exists, its RELEASE.json and full tree digest are verified and any mismatch is refused.
func MaterializeRelease(home string, bundle AssetBundle) (releaseDir, releaseID, treeSHA string, created bool, err error) {
	var version string
	releaseID, version, treeSHA, err = ReleaseIdentity(bundle)
	if err != nil {
		return "", "", "", false, err
	}
	assetsRoot := filepath.Join(filepath.Clean(home), ".agents", "agent-kit")
	releasesDir := filepath.Join(assetsRoot, "releases")
	releaseDir = filepath.Join(releasesDir, releaseID)

	if pathExistsNoFollow(assetsRoot) && (isSymlink(assetsRoot) || !isRealDir(assetsRoot)) {
		return "", "", "", false, fmt.Errorf("Refusing release materialization: %s is a symlink or not a directory", assetsRoot)
	}
	if pathExistsNoFollow(releasesDir) && (isSymlink(releasesDir) || !isRealDir(releasesDir)) {
		return "", "", "", false, fmt.Errorf("Refusing release materialization: %s is a symlink or not a directory", releasesDir)
	}
	if pathExistsNoFollow(releaseDir) {
		if _, err := VerifyReleaseDir(releaseDir, version, treeSHA); err != nil {
			return "", "", "", false, fmt.Errorf("Refusing release materialization: existing release %s differs: %w", releaseDir, err)
		}
		return releaseDir, releaseID, treeSHA, false, nil
	}

	if err := os.MkdirAll(releasesDir, 0o755); err != nil {
		return "", "", "", false, err
	}
	if isSymlink(assetsRoot) || !isRealDir(assetsRoot) {
		return "", "", "", false, fmt.Errorf("Refusing release materialization: %s is a symlink or not a directory", assetsRoot)
	}
	if isSymlink(releasesDir) || !isRealDir(releasesDir) {
		return "", "", "", false, fmt.Errorf("Refusing release materialization: %s is a symlink or not a directory", releasesDir)
	}

	tmpDir, err := os.MkdirTemp(releasesDir, ".tmp-"+releaseID+"-*")
	if err != nil {
		return "", "", "", false, err
	}
	defer func() {
		if err != nil && pathExistsNoFollow(tmpDir) {
			_ = os.RemoveAll(tmpDir)
		}
	}()
	if err = os.Chmod(tmpDir, 0o755); err != nil {
		return "", "", "", false, err
	}

	for _, root := range MaterializedAssetRoots {
		if _, statErr := fs.Stat(bundle.FS, root); statErr != nil {
			if errors.Is(statErr, fs.ErrNotExist) {
				continue
			}
			err = statErr
			return "", "", "", false, err
		}
		err = fs.WalkDir(bundle.FS, root, func(p string, d fs.DirEntry, walkErr error) error {
			if walkErr != nil {
				return walkErr
			}
			dst := filepath.Join(tmpDir, filepath.FromSlash(p))
			if d.IsDir() {
				return mkdirExactMode(dst, 0o755)
			}
			if err := mkdirExactMode(filepath.Dir(dst), 0o755); err != nil {
				return err
			}
			data, err := fs.ReadFile(bundle.FS, p)
			if err != nil {
				return err
			}
			return writeNewFileExactMode(dst, data, materializedFileMode(p))
		})
		if err != nil {
			return "", "", "", false, err
		}
	}

	metaBytes, err := marshalPrettyJSON(ReleaseMeta{
		Version:    version,
		TreeSHA256: treeSHA,
	})
	if err != nil {
		return "", "", "", false, err
	}
	if err = writeNewFileExactMode(filepath.Join(tmpDir, "RELEASE.json"), metaBytes, 0o644); err != nil {
		return "", "", "", false, err
	}
	syncDirPath(tmpDir)

	if renameErr := fsx.RenameNoReplace(tmpDir, releaseDir); renameErr != nil {
		_ = os.RemoveAll(tmpDir)
		if errors.Is(renameErr, fs.ErrExist) || errors.Is(renameErr, syscall.EEXIST) {
			if _, verifyErr := VerifyReleaseDir(releaseDir, version, treeSHA); verifyErr != nil {
				err = fmt.Errorf("Refusing release materialization: existing release %s differs: %w", releaseDir, verifyErr)
				return "", "", "", false, err
			}
			return releaseDir, releaseID, treeSHA, false, nil
		}
		err = renameErr
		return "", "", "", false, err
	}
	syncDirPath(releasesDir)
	return releaseDir, releaseID, treeSHA, true, nil
}
