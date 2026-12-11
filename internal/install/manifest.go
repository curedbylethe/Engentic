package install

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"unicode/utf8"
)

const OwnershipSchemaVersion = 2

// NewerOwnershipManifestError signals that an ownership manifest requires a newer binary.
type NewerOwnershipManifestError struct {
	Path    string
	Version string
}

func (e *NewerOwnershipManifestError) Error() string {
	return fmt.Sprintf(
		"Ownership manifest %s uses version %s, but this checkout supports version %d. Use a newer engentic checkout.",
		e.Path, e.Version, OwnershipSchemaVersion,
	)
}

type ManagedFileMeta struct {
	Harness           string `json:"harness"`
	CreatedByEngentic bool   `json:"created_by_engentic"`
	BlockSHA256       string `json:"block_sha256,omitempty"`
	FileSHA256        string `json:"file_sha256,omitempty"`
}

type ManagedSymlinkMeta struct {
	Harness    string  `json:"harness,omitempty"`
	Kind       string  `json:"kind,omitempty"`
	LinkTarget *string `json:"link_target,omitempty"`
}

type ManagedReleaseMeta struct {
	Version    string `json:"version"`
	TreeSHA256 string `json:"tree_sha256"`
}

type OwnershipManifest struct {
	Tokless           *ToklessExpectation `json:"-"`
	otherIntegrations map[string]any
	extraFields       map[string]any
	toklessFields     map[string]any
	Version           any                           `json:"version"`
	RepoRoot          string                        `json:"repo_root,omitempty"`
	ReleaseID         string                        `json:"release_id,omitempty"`
	ReleaseVersion    string                        `json:"release_version,omitempty"`
	ReleaseDigest     string                        `json:"release_digest,omitempty"`
	ManagedFiles      map[string]ManagedFileMeta    `json:"managed_files"`
	ManagedSymlinks   map[string]ManagedSymlinkMeta `json:"managed_symlinks"`
	ManagedReleases   map[string]ManagedReleaseMeta `json:"managed_releases,omitempty"`
}

// Ownership map access goes through these helpers so keys are canonicalized
// at lookup and write. canonicalOwnershipKey is the identity on POSIX and a
// Clean + ToSlash + case-fold form on Windows, so a key written with one
// casing matches a lookup with another on Windows only.
func (m *OwnershipManifest) fileMeta(key string) (ManagedFileMeta, bool) {
	v, ok := m.ManagedFiles[canonicalOwnershipKey(key)]
	return v, ok
}

func (m *OwnershipManifest) symlinkMeta(key string) (ManagedSymlinkMeta, bool) {
	v, ok := m.ManagedSymlinks[canonicalOwnershipKey(key)]
	return v, ok
}

func (m *OwnershipManifest) releaseMeta(key string) (ManagedReleaseMeta, bool) {
	v, ok := m.ManagedReleases[canonicalOwnershipKey(key)]
	return v, ok
}

func (m *OwnershipManifest) setFileMeta(key string, meta ManagedFileMeta) {
	if m.ManagedFiles == nil {
		m.ManagedFiles = map[string]ManagedFileMeta{}
	}
	m.ManagedFiles[canonicalOwnershipKey(key)] = meta
}

func (m *OwnershipManifest) setSymlinkMeta(key string, meta ManagedSymlinkMeta) {
	if m.ManagedSymlinks == nil {
		m.ManagedSymlinks = map[string]ManagedSymlinkMeta{}
	}
	m.ManagedSymlinks[canonicalOwnershipKey(key)] = meta
}

func (m *OwnershipManifest) setReleaseMeta(key string, meta ManagedReleaseMeta) {
	if m.ManagedReleases == nil {
		m.ManagedReleases = map[string]ManagedReleaseMeta{}
	}
	m.ManagedReleases[canonicalOwnershipKey(key)] = meta
}

func (m *OwnershipManifest) deleteSymlinkMeta(key string) {
	delete(m.ManagedSymlinks, canonicalOwnershipKey(key))
}

func canonicalKeyMap[V any](in map[string]V, xform func(V) V) map[string]V {
	if in == nil {
		return nil
	}
	keys := make([]string, 0, len(in))
	for k := range in {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	out := make(map[string]V, len(in))
	for _, k := range keys {
		out[canonicalOwnershipKey(k)] = xform(in[k])
	}
	return out
}

func canonicalFileMap(in map[string]ManagedFileMeta) map[string]ManagedFileMeta {
	return canonicalKeyMap(in, func(v ManagedFileMeta) ManagedFileMeta { return v })
}

func canonicalSymlinkMap(in map[string]ManagedSymlinkMeta) map[string]ManagedSymlinkMeta {
	return canonicalKeyMap(in, func(v ManagedSymlinkMeta) ManagedSymlinkMeta {
		if v.LinkTarget != nil {
			s := canonicalOwnershipKey(*v.LinkTarget)
			v.LinkTarget = &s
		}
		return v
	})
}

func canonicalReleaseMap(in map[string]ManagedReleaseMeta) map[string]ManagedReleaseMeta {
	return canonicalKeyMap(in, func(v ManagedReleaseMeta) ManagedReleaseMeta { return v })
}

func DefaultOwnershipPath(home string) string {
	return filepath.Join(home, ".agents", "engentic-ownership.json")
}

// LoadOwnershipManifest loads an ownership manifest from path.
// When allowNewer is false, any manifest whose numeric version exceeds OwnershipSchemaVersion
// returns NewerOwnershipManifestError.
func LoadOwnershipManifest(path, defaultRepoRoot string, allowNewer bool) (*OwnershipManifest, error) {
	info, err := os.Stat(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return &OwnershipManifest{
				Version:         OwnershipSchemaVersion,
				RepoRoot:        defaultRepoRoot,
				ManagedFiles:    map[string]ManagedFileMeta{},
				ManagedSymlinks: map[string]ManagedSymlinkMeta{},
				ManagedReleases: map[string]ManagedReleaseMeta{},
			}, nil
		}
		return nil, err
	}
	if !info.Mode().IsRegular() {
		return &OwnershipManifest{
			Version:         OwnershipSchemaVersion,
			RepoRoot:        defaultRepoRoot,
			ManagedFiles:    map[string]ManagedFileMeta{},
			ManagedSymlinks: map[string]ManagedSymlinkMeta{},
			ManagedReleases: map[string]ManagedReleaseMeta{},
		}, nil
	}

	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if !utf8.Valid(data) {
		return nil, fmt.Errorf("Invalid UTF-8 in ownership manifest: %s", path)
	}

	dec := json.NewDecoder(bytes.NewReader(data))
	dec.UseNumber()
	var raw any
	if err := dec.Decode(&raw); err != nil {
		return nil, err
	}
	obj, ok := raw.(map[string]any)
	if !ok {
		return nil, fmt.Errorf("Invalid ownership manifest (expected JSON object): %s", path)
	}

	var version any = OwnershipSchemaVersion
	if v, exists := obj["version"]; exists {
		version = v
		if num, ok := v.(json.Number); ok {
			f, err := num.Float64()
			if err == nil && f > float64(OwnershipSchemaVersion) {
				if !allowNewer {
					return nil, &NewerOwnershipManifestError{Path: path, Version: num.String()}
				}
			}
		}
	}

	m := &OwnershipManifest{
		Version:         version,
		ManagedFiles:    map[string]ManagedFileMeta{},
		ManagedSymlinks: map[string]ManagedSymlinkMeta{},
		ManagedReleases: map[string]ManagedReleaseMeta{},
	}
	if rr, ok := obj["repo_root"].(string); ok {
		m.RepoRoot = rr
	}
	if rid, ok := obj["release_id"].(string); ok {
		m.ReleaseID = rid
	}
	if rv, ok := obj["release_version"].(string); ok {
		m.ReleaseVersion = rv
	}
	if rd, ok := obj["release_digest"].(string); ok {
		m.ReleaseDigest = rd
	}
	if mfRaw, exists := obj["managed_files"]; exists && mfRaw != nil {
		mfMap, ok := mfRaw.(map[string]any)
		if !ok {
			return nil, fmt.Errorf("Invalid ownership manifest (managed_files must be object): %s", path)
		}
		for k, v := range mfMap {
			entry, ok := v.(map[string]any)
			if !ok {
				continue
			}
			var meta ManagedFileMeta
			if s, ok := entry["harness"].(string); ok {
				meta.Harness = s
			}
			if b, ok := entry["created_by_engentic"].(bool); ok {
				meta.CreatedByEngentic = b
			}
			if s, ok := entry["block_sha256"].(string); ok {
				meta.BlockSHA256 = s
			}
			if s, ok := entry["file_sha256"].(string); ok {
				meta.FileSHA256 = s
			}
			m.ManagedFiles[k] = meta
		}
	}
	if msRaw, exists := obj["managed_symlinks"]; exists && msRaw != nil {
		msMap, ok := msRaw.(map[string]any)
		if !ok {
			return nil, fmt.Errorf("Invalid ownership manifest (managed_symlinks must be object): %s", path)
		}
		for k, v := range msMap {
			entry, ok := v.(map[string]any)
			if !ok {
				continue
			}
			var meta ManagedSymlinkMeta
			if s, ok := entry["harness"].(string); ok {
				meta.Harness = s
			}
			if s, ok := entry["kind"].(string); ok {
				meta.Kind = s
			}
			if lt, exists := entry["link_target"]; exists && lt != nil {
				if s, ok := lt.(string); ok {
					meta.LinkTarget = &s
				}
			}
			m.ManagedSymlinks[k] = meta
		}
	}
	if mrRaw, exists := obj["managed_releases"]; exists && mrRaw != nil {
		mrMap, ok := mrRaw.(map[string]any)
		if !ok {
			return nil, fmt.Errorf("Invalid ownership manifest (managed_releases must be object): %s", path)
		}
		for k, v := range mrMap {
			entry, ok := v.(map[string]any)
			if !ok {
				continue
			}
			var meta ManagedReleaseMeta
			if s, ok := entry["version"].(string); ok {
				meta.Version = s
			}
			if s, ok := entry["tree_sha256"].(string); ok {
				meta.TreeSHA256 = s
			}
			m.ManagedReleases[k] = meta
		}
	}
	if integrations, present := obj["integrations"]; present {
		entries, ok := integrations.(map[string]any)
		if !ok {
			return nil, fmt.Errorf("Invalid ownership manifest (integrations must be object): %s", path)
		}
		if rec, ok := entries["tokless"]; ok {
			data, err := json.Marshal(rec)
			if err != nil {
				return nil, err
			}
			if err := json.Unmarshal(data, &m.Tokless); err != nil {
				return nil, fmt.Errorf("invalid Tokless expectation in %s: %w", path, err)
			}
			m.toklessFields, _ = rec.(map[string]any)
			delete(entries, "tokless")
		}
		m.otherIntegrations = entries
	}
	for _, key := range []string{"version", "repo_root", "release_id", "release_version", "release_digest", "managed_files", "managed_symlinks", "managed_releases", "integrations"} {
		delete(obj, key)
	}
	m.extraFields = obj
	m.ManagedFiles = canonicalFileMap(m.ManagedFiles)
	m.ManagedSymlinks = canonicalSymlinkMap(m.ManagedSymlinks)
	m.ManagedReleases = canonicalReleaseMap(m.ManagedReleases)
	return m, nil
}

// SaveOwnershipManifest atomically writes the ownership manifest with mode 0600 and sorted keys.
func SaveOwnershipManifest(path string, m *OwnershipManifest) error {
	payload := map[string]any{
		"version":          m.Version,
		"managed_files":    canonicalFileMap(m.ManagedFiles),
		"managed_symlinks": canonicalSymlinkMap(m.ManagedSymlinks),
	}
	maps.Copy(payload, m.extraFields)
	if m.RepoRoot != "" {
		payload["repo_root"] = m.RepoRoot
	}
	if m.ReleaseID != "" {
		payload["release_id"] = m.ReleaseID
	}
	if m.ReleaseVersion != "" {
		payload["release_version"] = m.ReleaseVersion
	}
	if m.ReleaseDigest != "" {
		payload["release_digest"] = m.ReleaseDigest
	}
	if len(m.ManagedReleases) > 0 {
		payload["managed_releases"] = canonicalReleaseMap(m.ManagedReleases)
	}
	if m.Tokless != nil || len(m.otherIntegrations) > 0 {
		integrations := make(map[string]any, len(m.otherIntegrations)+1)
		maps.Copy(integrations, m.otherIntegrations)
		if m.Tokless != nil {
			fields := make(map[string]any, len(m.toklessFields))
			maps.Copy(fields, m.toklessFields)
			delete(fields, "harness_phases") // The typed record omits empty phases.
			delete(fields, "tools_by_harness")
			raw, err := marshalPrettyJSON(m.Tokless)
			if err != nil {
				return err
			}
			// Decoding into an existing map updates known fields and keeps extensions.
			if err := json.Unmarshal(raw, &fields); err != nil {
				return err
			}
			if phases, ok := fields["harness_phases"].(map[string]any); ok {
				previous, _ := m.toklessFields["harness_phases"].(map[string]any)
				for harness, phase := range phases {
					old, _ := previous[harness].(map[string]any)
					if len(old) == 0 {
						continue
					}
					merged := maps.Clone(old)
					maps.Copy(merged, phase.(map[string]any))
					phases[harness] = merged
				}
			}
			integrations["tokless"] = fields
		}
		payload["integrations"] = integrations
	}
	data, err := marshalPrettyJSON(payload)
	if err != nil {
		return err
	}
	return atomicWriteBytes(path, data, 0o600, false)
}

func marshalPrettyJSON(v any) ([]byte, error) {
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(v); err != nil {
		return nil, err
	}
	return buf.Bytes(), nil
}

type OwnershipBackupRecord struct {
	Target       string  `json:"target"`
	Existed      bool    `json:"existed"`
	BackupFile   string  `json:"backup_file,omitempty"`
	SHA256Before string  `json:"sha256_before,omitempty"`
	ModeBefore   *uint32 `json:"mode_before,omitempty"`
}

type BackupFileRecord struct {
	Target       string  `json:"target"`
	Harness      string  `json:"harness,omitempty"`
	Action       string  `json:"action,omitempty"`
	Existed      bool    `json:"existed"`
	Applied      bool    `json:"applied"`
	BackupFile   string  `json:"backup_file,omitempty"`
	SHA256Before *string `json:"sha256_before,omitempty"`
	SHA256After  *string `json:"sha256_after"`
	ModeBefore   *uint32 `json:"mode_before,omitempty"`
}

type BackupSymlinkRecord struct {
	Path         string  `json:"path"`
	BeforeTarget *string `json:"before_target"`
	AfterTarget  *string `json:"after_target"`
	Applied      bool    `json:"applied"`
}

type BackupDirEntry struct {
	Path       string `json:"path"`
	Mode       uint32 `json:"mode"`
	Type       string `json:"type"`
	SHA256     string `json:"sha256,omitempty"`
	LinkTarget string `json:"link_target,omitempty"`
}

type BackupDirRecord struct {
	Target          string           `json:"target"`
	BackupDir       string           `json:"backup_dir"`
	ModeBefore      uint32           `json:"mode_before"`
	Entries         []BackupDirEntry `json:"entries"`
	AfterTarget     string           `json:"after_target,omitempty"`
	StagedDirectory string           `json:"staged_directory,omitempty"`
}

type BackupManifest struct {
	Timestamp       string                 `json:"timestamp"`
	Home            string                 `json:"home"`
	Operation       string                 `json:"operation"`
	SafetyHooks     bool                   `json:"safety_hooks,omitempty"`
	Status          string                 `json:"status"`
	RolledBackAt    string                 `json:"rolled_back_at,omitempty"`
	Files           []BackupFileRecord     `json:"files"`
	Symlinks        []BackupSymlinkRecord  `json:"symlinks"`
	Directories     []BackupDirRecord      `json:"directories,omitempty"`
	CreatedReleases []string               `json:"created_releases,omitempty"`
	OwnershipBackup *OwnershipBackupRecord `json:"ownership_backup"`
}

func writeBackupManifest(path string, manifest *BackupManifest) error {
	if writeManifestHook != nil {
		return writeManifestHook(path, manifest)
	}
	return writeBackupManifestDirect(path, manifest)
}

func writeBackupManifestDirect(path string, manifest *BackupManifest) error {
	data, err := marshalPrettyJSON(manifest)
	if err != nil {
		return err
	}
	return atomicWriteBytes(path, data, 0o600, false)
}

// NormalizeManifestSymlinks extracts unified before/after symlink records from either
// modern "symlinks" manifests or legacy "removed_symlinks"+"created_symlinks" manifests.
func NormalizeManifestSymlinks(raw map[string]any) ([]BackupSymlinkRecord, error) {
	if symRaw, exists := raw["symlinks"]; exists {
		list, ok := symRaw.([]any)
		if !ok {
			return nil, errors.New("Malformed backup manifest: 'symlinks' must be a list")
		}
		seen := make(map[string]bool, len(list))
		records := make([]BackupSymlinkRecord, 0, len(list))
		for idx, item := range list {
			obj, ok := item.(map[string]any)
			if !ok {
				return nil, fmt.Errorf("Malformed symlink transaction at symlinks[%d]", idx)
			}
			path, ok := obj["path"].(string)
			if !ok || path == "" {
				return nil, fmt.Errorf("Malformed symlink transaction at symlinks[%d]", idx)
			}
			if seen[path] {
				return nil, fmt.Errorf("Duplicate symlink transaction for path %q", path)
			}
			seen[path] = true
			var beforeTarget, afterTarget *string
			if v, ok := obj["before_target"].(string); ok {
				beforeTarget = &v
			}
			if v, ok := obj["after_target"].(string); ok {
				afterTarget = &v
			}
			if beforeTarget == nil && afterTarget == nil {
				return nil, fmt.Errorf("Symlink transaction for %q missing both before_target and after_target", path)
			}
			applied, _ := obj["applied"].(bool)
			records = append(records, BackupSymlinkRecord{
				Path:         path,
				BeforeTarget: beforeTarget,
				AfterTarget:  afterTarget,
				Applied:      applied,
			})
		}
		return records, nil
	}

	merged := map[string]*BackupSymlinkRecord{}
	var order []string
	if remRaw, ok := raw["removed_symlinks"].([]any); ok {
		for _, item := range remRaw {
			obj, ok := item.(map[string]any)
			if !ok {
				continue
			}
			path, _ := obj["path"].(string)
			lt, _ := obj["link_target"].(string)
			removed, _ := obj["removed"].(bool)
			if rec, exists := merged[path]; !exists {
				ltCopy := lt
				merged[path] = &BackupSymlinkRecord{
					Path:         path,
					BeforeTarget: &ltCopy,
					AfterTarget:  nil,
					Applied:      removed,
				}
				order = append(order, path)
			} else {
				ltCopy := lt
				rec.BeforeTarget = &ltCopy
				rec.Applied = rec.Applied || removed
			}
		}
	}
	if creRaw, ok := raw["created_symlinks"].([]any); ok {
		for _, item := range creRaw {
			obj, ok := item.(map[string]any)
			if !ok {
				continue
			}
			path, _ := obj["path"].(string)
			lt, _ := obj["link_target"].(string)
			created, _ := obj["created"].(bool)
			if rec, exists := merged[path]; !exists {
				ltCopy := lt
				merged[path] = &BackupSymlinkRecord{
					Path:         path,
					BeforeTarget: nil,
					AfterTarget:  &ltCopy,
					Applied:      created,
				}
				order = append(order, path)
			} else {
				ltCopy := lt
				rec.AfterTarget = &ltCopy
				rec.Applied = rec.Applied || created
			}
		}
	}
	records := make([]BackupSymlinkRecord, 0, len(order))
	for _, p := range order {
		records = append(records, *merged[p])
	}
	return records, nil
}

type TimestampKey struct {
	Base   string
	Suffix int
}

// ParseBackupTimestamp parses '<base>_<suffix>' or '<base>' for exact chronological ordering.
func ParseBackupTimestamp(ts string) TimestampKey {
	idx := strings.LastIndex(ts, "_")
	if idx > 0 && idx+1 < len(ts) {
		base := ts[:idx]
		tail := ts[idx+1:]
		if strings.HasSuffix(base, "Z") && isAllASCII(tail) {
			if n, err := strconv.Atoi(tail); err == nil {
				return TimestampKey{Base: base, Suffix: n}
			}
		}
	}
	return TimestampKey{Base: ts, Suffix: 0}
}

func (a TimestampKey) GreaterThan(b TimestampKey) bool {
	if a.Base != b.Base {
		return a.Base > b.Base
	}
	return a.Suffix > b.Suffix
}

func isAllASCII(s string) bool {
	if s == "" {
		return false
	}
	for i := 0; i < len(s); i++ {
		if s[i] < '0' || s[i] > '9' {
			return false
		}
	}
	return true
}
