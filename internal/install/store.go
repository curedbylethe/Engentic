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
	"unicode/utf8"

	engentic "github.com/curedbylethe/Engentic"
	"github.com/curedbylethe/Engentic/internal/fsx"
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
var MaterializedAssetRoots = []string{"skills", "contracts", "rules", "schemas", "adapters"}

// SharedStoreAssets lists the stable asset symlinks maintained under $HOME/.agents/engentic/.
var SharedStoreAssets = []string{"contracts", "rules", "schemas"}

// DefaultAssetBundle returns the embedded assets and VERSION compiled into the binary.
func DefaultAssetBundle() AssetBundle {
	return AssetBundle{
		Version: strings.TrimSpace(engentic.Version),
		FS:      engentic.Assets,
	}
}

func resolveAssetBundle(opts PlanOptions) AssetBundle {
	if opts.Assets != nil {
		b := *opts.Assets
		if b.FS == nil {
			b.FS = engentic.Assets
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
	return strings.TrimSpace(engentic.Version)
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

func VerifyReleaseDir(releaseDir, expectedVersion, expectedDigest string) (*ReleaseMeta, error) {
	if isSymlink(releaseDir) || !isRealDir(releaseDir) {
		return nil, fmt.Errorf("release path is not a real directory: %s", releaseDir)
	}
	metaPath := filepath.Join(releaseDir, "RELEASE.json")
	rawMeta, err := readRegularNoFollow(metaPath)
	if err != nil {
		return nil, fmt.Errorf("cannot read RELEASE.json in %s: %w", releaseDir, err)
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
			if isLinkInfo(info) {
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
		data, err := readRegularNoFollow(filepath.Join(releaseDir, filepath.FromSlash(rel)))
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

func mkdirExactMode(dst string, mode fs.FileMode) error {
	if err := os.MkdirAll(dst, mode); err != nil {
		return err
	}
	return os.Chmod(dst, mode)
}

// syncDirPath is best-effort. Directory Sync is unsupported on Windows, so
// durability of a rename there relies on the filesystem journal, not fsync.
func syncDirPath(dir string) {
	if f, err := os.Open(dir); err == nil {
		_ = f.Sync()
		_ = f.Close()
	}
}

// MaterializeRelease writes an immutable release directory under
// $HOME/.agents/engentic/releases/<version>-<digest12>/ via a temp directory and no-replace rename.
// If the release already exists, its RELEASE.json and full tree digest are verified and any mismatch is refused.
func MaterializeRelease(home string, bundle AssetBundle) (releaseDir, releaseID, treeSHA string, created bool, err error) {
	var version string
	releaseID, version, treeSHA, err = ReleaseIdentity(bundle)
	if err != nil {
		return "", "", "", false, err
	}
	assetsRoot := filepath.Join(filepath.Clean(home), ".agents", "engentic")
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
			return writeNewFileExactMode(dst, data, 0o644)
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
		if isExistRenameErr(renameErr) {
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

// planLegacyHookPin preserves an existing stable hook link without carrying
// the old scripts into the new release. No hook link is created on a fresh install.
func planLegacyHookPin(root string, ownership *OwnershipManifest) (*SymlinkSpec, error) {
	link := filepath.Join(root, "hooks")
	if !isSymlink(link) {
		return nil, nil
	}
	target, err := os.Readlink(link)
	if err != nil {
		return nil, err
	}
	current := filepath.Join(root, "current")
	info, err := os.Stat(link)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil // already dangling
	}
	if err != nil {
		return nil, err
	}
	currentInfo, err := os.Stat(filepath.Join(current, "hooks"))
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if !os.SameFile(info, currentInfo) {
		return nil, nil
	}

	releases := filepath.Join(root, "releases")
	oldRelease := resolveNonStrict(current)
	oldID := filepath.Base(oldRelease)
	pinnedTarget := desiredLinkTarget(link, filepath.Join("releases", oldID, "hooks"))
	if sameStoredLinkTarget(link, target, pinnedTarget) || sameStoredLinkTarget(link, target, filepath.Join(oldRelease, "hooks")) {
		return nil, nil // already points directly to the release, independent of current
	}

	meta, owned := ownership.symlinkMeta(link)
	if !owned || meta.Kind != "asset" || meta.Harness != "shared" || meta.LinkTarget == nil ||
		!linkMatchesAt(link, target, *meta.LinkTarget) {
		return nil, fmt.Errorf("refusing to switch releases while the unverified legacy hook link %s points through current", link)
	}

	storeInfo, storeErr := os.Stat(releases)
	parentInfo, parentErr := os.Stat(filepath.Dir(oldRelease))
	if _, ok := ownership.releaseMeta(filepath.Join(releases, oldID)); !ok ||
		storeErr != nil || parentErr != nil || !os.SameFile(storeInfo, parentInfo) ||
		!isRealDir(oldRelease) || !isRealDir(filepath.Join(oldRelease, "hooks")) || !info.IsDir() {
		return nil, fmt.Errorf("refusing to retarget %s outside an owned release with a real hooks directory", link)
	}
	return &SymlinkSpec{
		Path:           link,
		LinkTarget:     pinnedTarget,
		PreviousTarget: target,
		Harness:        "shared",
		Kind:           "asset",
	}, nil
}

// sameStoredLinkTarget compares the link destinations without traversing
// current or any other links in those destinations.
func sameStoredLinkTarget(link, actual, expected string) bool {
	absolute := func(target string) (string, error) {
		if !filepath.IsAbs(target) {
			target = filepath.Join(filepath.Dir(link), target)
		}
		return filepath.Abs(target)
	}
	a, errA := absolute(actual)
	b, errB := absolute(expected)
	return errA == nil && errB == nil && samePath(a, b)
}
