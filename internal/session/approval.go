package session

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"unicode/utf8"

	"github.com/curedbylethe/agent-kit/internal/fsx"
)

func sidecar(path string) string {
	return path + ".approval.json"
}

func writePrivate(path string, value any) error {
	data, err := marshal(value)
	if err != nil {
		return err
	}
	return fsx.AtomicWrite(path, data, 0600)
}

func marshal(value any) ([]byte, error) {
	var out bytes.Buffer
	encoder := json.NewEncoder(&out)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(value); err != nil {
		return nil, err
	}
	return out.Bytes(), nil
}

func ensureDirectory(path string, private bool) error {
	info, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		err = fsx.MkdirPrivate(path)
		if !errors.Is(err, os.ErrExist) {
			return err
		}
		info, err = os.Lstat(path)
	}
	if err != nil {
		return err
	}
	if !info.IsDir() {
		return fmt.Errorf("refusing non-directory or symlink in staging path: %s", path)
	}
	if private {
		return os.Chmod(path, 0700)
	}
	return nil
}

func prepareOutput(output string, allowOutside bool) (string, error) {
	target, err := filepath.Abs(output)
	if err != nil {
		return "", err
	}
	staging, err := filepath.Abs("evals/staging")
	if err != nil {
		return "", err
	}
	relative, err := filepath.Rel(staging, target)
	if err != nil {
		return "", err
	}
	if relative == "." {
		return "", fmt.Errorf("output must be a file inside staging: %s", staging)
	}
	if relative == ".." || strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
		if !allowOutside {
			return "", fmt.Errorf("refusing to write digest outside private staging directory (%s); pass --allow-outside-staging to override", staging)
		}
		return target, os.MkdirAll(filepath.Dir(target), 0755)
	}
	for _, path := range []string{target, sidecar(target)} {
		if err := requireGitIgnored(path); err != nil {
			return "", err
		}
	}
	if err := ensureDirectory(filepath.Dir(staging), false); err != nil {
		return "", err
	}
	if err := ensureDirectory(staging, true); err != nil {
		return "", err
	}
	dir := staging
	if parent := filepath.Dir(relative); parent != "." {
		for part := range strings.SplitSeq(parent, string(filepath.Separator)) {
			dir = filepath.Join(dir, part)
			if err := ensureDirectory(dir, true); err != nil {
				return "", err
			}
		}
	}
	return target, nil
}

func requireGitIgnored(path string) error {
	command := exec.Command("git", "check-ignore", "--quiet", "--", path)
	output, err := command.CombinedOutput()
	if err == nil {
		return nil
	}
	var exit *exec.ExitError
	if errors.As(err, &exit) && exit.ExitCode() == 1 {
		return fmt.Errorf("refusing to write staging output that Git does not ignore: %s", path)
	}
	if detail := strings.TrimSpace(string(output)); detail != "" {
		return fmt.Errorf("cannot verify Git ignore status for %s: %w (%s)", path, err, detail)
	}
	return fmt.Errorf("cannot verify Git ignore status for %s: %w", path, err)
}

func manifest(path, hash string, excerpts bool, approvedAt any) map[string]any {
	return map[string]any{
		"schema_version": schemaVersion,
		"digest_file":    filepath.Base(path), "digest_sha256": hash,
		"include_excerpts": excerpts, "approved": approvedAt != nil, "approved_at": approvedAt,
	}
}

// WriteDigest stages a digest and invalidates any prior approval before publishing it.
func WriteDigest(output string, digest map[string]any, allowOutside bool) (map[string]any, error) {
	target, err := prepareOutput(output, allowOutside)
	if err != nil {
		return nil, err
	}
	info, err := os.Lstat(target)
	if err == nil && !info.Mode().IsRegular() {
		return nil, fmt.Errorf("refusing to replace non-regular digest: %s", output)
	}
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return nil, err
	}
	data, err := marshal(digest)
	if err != nil {
		return nil, err
	}
	hash := fmt.Sprintf("%x", sha256.Sum256(data))
	excerpts := digest["include_excerpts"] == true
	if err := writePrivate(sidecar(target), manifest(target, hash, excerpts, nil)); err != nil {
		return nil, err
	}
	if err := fsx.AtomicWrite(target, data, 0600); err != nil {
		return nil, err
	}
	return map[string]any{
		"status": "extracted_unapproved", "approved": false,
		"digest_path": filepath.Clean(output), "manifest_path": sidecar(filepath.Clean(output)),
		"digest_sha256": hash, "include_excerpts": excerpts,
	}, nil
}

// Approve binds approval to the exact digest bytes.
func Approve(digest string) (map[string]any, error) {
	info, err := os.Stat(digest)
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() {
		return nil, fmt.Errorf("digest is not a regular file: %s", digest)
	}
	raw, err := os.ReadFile(digest)
	if err != nil {
		return nil, err
	}
	if !utf8.Valid(raw) {
		return nil, errors.New("digest is not valid UTF-8")
	}
	object, err := decodeObject(string(raw))
	if err != nil {
		return nil, err
	}
	hash := fmt.Sprintf("%x", sha256.Sum256(raw))
	excerpts := truthy(object["include_excerpts"])
	if err := writePrivate(sidecar(digest), manifest(digest, hash, excerpts, timestamp())); err != nil {
		return nil, err
	}
	return map[string]any{
		"status": "approved", "approved": true, "digest_file": filepath.Base(digest),
		"manifest_file": filepath.Base(sidecar(digest)), "digest_sha256": hash, "include_excerpts": excerpts,
	}, nil
}

// Revoke clears approval without reading the digest.
func Revoke(digest string) (map[string]any, error) {
	path := sidecar(digest)
	fields := map[string]any{"schema_version": schemaVersion, "digest_file": filepath.Base(digest)}
	info, err := os.Stat(path)
	if err == nil {
		if !info.Mode().IsRegular() {
			return nil, fmt.Errorf("manifest is not a regular file: %s", path)
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			return nil, err
		}
		if !utf8.Valid(raw) {
			return nil, errors.New("manifest is not valid UTF-8")
		}
		decoder := json.NewDecoder(bytes.NewReader(raw))
		decoder.UseNumber()
		var value any
		if err := decoder.Decode(&value); err != nil {
			return nil, err
		}
		if err := decoder.Decode(new(any)); !errors.Is(err, io.EOF) {
			return nil, errors.New("expected one JSON manifest")
		}
		if object, ok := value.(map[string]any); ok {
			fields = object
		} else {
			fields = map[string]any{}
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return nil, err
	} else if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		return nil, err
	}
	fields["approved"], fields["approved_at"] = false, nil
	if err := writePrivate(path, fields); err != nil {
		return nil, err
	}
	return map[string]any{
		"status": "revoked", "approved": false, "digest_file": filepath.Base(digest),
		"manifest_file": filepath.Base(path),
	}, nil
}

func truthy(value any) bool {
	switch value := value.(type) {
	case nil:
		return false
	case bool:
		return value
	case string:
		return value != ""
	case []any:
		return len(value) != 0
	case map[string]any:
		return len(value) != 0
	case json.Number:
		number, _ := value.Float64()
		return number != 0
	}
	return true
}

// CheckApproval verifies the manifest against the digest hash without emitting digest contents.
func CheckApproval(digest string) (map[string]any, error) {
	result := map[string]any{"approved": false, "digest_file": filepath.Base(digest)}
	if info, err := os.Stat(digest); err != nil || !info.Mode().IsRegular() {
		result["status"] = "missing_digest"
		return result, nil
	}
	path := sidecar(digest)
	if info, err := os.Stat(path); err != nil || !info.Mode().IsRegular() {
		result["status"] = "missing_manifest"
		return result, nil
	}
	data, err := os.ReadFile(path)
	if err != nil || !utf8.Valid(data) {
		result["status"] = "invalid_manifest"
		return result, nil
	}
	manifest, err := decodeObject(string(data))
	if err != nil {
		result["status"] = "invalid_manifest"
		return result, nil
	}
	file, err := os.Open(digest)
	if err != nil {
		return nil, err
	}
	hasher := sha256.New()
	_, copyErr := io.Copy(hasher, file)
	if err := errors.Join(copyErr, file.Close()); err != nil {
		return nil, err
	}
	hash := hex.EncodeToString(hasher.Sum(nil))
	result["digest_sha256"] = hash
	if manifest["approved"] != true {
		result["status"] = "unapproved"
		result["include_excerpts"] = truthy(manifest["include_excerpts"])
		return result, nil
	}
	if manifest["digest_sha256"] != hash {
		result["status"] = "stale"
		result["expected_sha256"] = manifest["digest_sha256"]
		return result, nil
	}
	result["status"], result["approved"] = "approved", true
	result["include_excerpts"] = truthy(manifest["include_excerpts"])
	result["approved_at"] = manifest["approved_at"]
	return result, nil
}
