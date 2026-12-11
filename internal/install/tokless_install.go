package install

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/curedbylethe/Engentic/internal/fsx"
)

const toklessReleaseBaseDefault = "https://github.com/HoangP8/tokless/releases/latest/download"

// ToklessReleaseBase overrides the download base when set. Tests use it to
// point installs at a local server; ENGENTIC_TOKLESS_RELEASE_BASE wins.
var ToklessReleaseBase string

func toklessReleaseBaseURL() (string, error) {
	base := toklessReleaseBaseDefault
	override := os.Getenv("ENGENTIC_TOKLESS_RELEASE_BASE")
	if override == "" {
		override = ToklessReleaseBase
	}
	if override != "" {
		base = override
		u, err := url.Parse(base)
		if err != nil {
			return "", fmt.Errorf("invalid Tokless release base %q: %w", base, err)
		}
		host := u.Hostname()
		loopback := host == "localhost" || (net.ParseIP(host) != nil && net.ParseIP(host).IsLoopback())
		if u.Scheme != "https" && !(u.Scheme == "http" && loopback) {
			// Checksums and binary come from the same base, so a non-TLS
			// remote base would make the checksum check meaningless.
			return "", fmt.Errorf("Tokless release base must use https (http allowed only on loopback): %s", base)
		}
	}
	return strings.TrimRight(base, "/"), nil
}

// ensureDirWithinHome creates dir under home, refusing any symlinked
// component so a pre-planted link cannot redirect writes outside home.
func ensureDirWithinHome(home, dir string) error {
	rel, err := filepath.Rel(home, dir)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return fmt.Errorf("Tokless install path escapes home: %s", dir)
	}
	cur := home
	for _, part := range strings.Split(rel, string(filepath.Separator)) {
		cur = filepath.Join(cur, part)
		if _, err := os.Lstat(cur); err == nil && isSymlink(cur) {
			return fmt.Errorf("refusing symlinked Tokless install path: %s", cur)
		} else if err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	homeResolved, err := filepath.EvalSymlinks(home)
	if err != nil {
		return err
	}
	dirResolved, err := filepath.EvalSymlinks(dir)
	if err != nil {
		return err
	}
	homeKey, dirKey := canonicalOwnershipKey(homeResolved), canonicalOwnershipKey(dirResolved)
	if dirKey != homeKey && !strings.HasPrefix(dirKey, homeKey+"/") {
		return fmt.Errorf("Tokless install path escapes home: %s", dir)
	}
	return nil
}

func toklessBinaryName() string {
	if runtime.GOOS == "windows" {
		return "tokless.exe"
	}
	return "tokless"
}

func toklessAssetName(goos, goarch string) (string, error) {
	var arch string
	switch goarch {
	case "arm64":
		arch = "arm64"
	case "amd64":
		arch = "x64"
	default:
		return "", fmt.Errorf("unsupported architecture %q for Tokless", goarch)
	}
	switch goos {
	case "darwin", "linux":
		return fmt.Sprintf("tokless-%s-%s", goos, arch), nil
	case "windows":
		// Tokless ships x64 only, including for its installer on Windows on Arm.
		return "tokless-windows-x64.exe", nil
	default:
		return "", fmt.Errorf("unsupported OS %q for Tokless", goos)
	}
}

func toklessDownload(client *http.Client, url string) ([]byte, error) {
	resp, err := client.Get(url)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("GET %s: %s", url, resp.Status)
	}
	return io.ReadAll(io.LimitReader(resp.Body, 256<<20))
}

func toklessChecksum(sums, asset string) (string, bool) {
	for _, line := range strings.Split(sums, "\n") {
		fields := strings.Fields(line)
		if len(fields) == 2 && strings.TrimPrefix(fields[1], "*") == asset {
			return strings.ToLower(fields[0]), true
		}
	}
	return "", false
}

// InstallLatestTokless downloads the latest Tokless release binary for this
// platform, verifies it against the release SHA256SUMS, and installs it to
// <home>/.local/bin. It writes no remote script and changes nothing outside
// home. Callers must obtain explicit user approval first.
func InstallLatestTokless(home string) error {
	if home == "" {
		return fmt.Errorf("--home is required for Tokless")
	}
	home = resolveNonStrict(home)
	asset, err := toklessAssetName(runtime.GOOS, runtime.GOARCH)
	if err != nil {
		return err
	}
	base, err := toklessReleaseBaseURL()
	if err != nil {
		return err
	}
	client := &http.Client{Timeout: 2 * time.Minute}
	sumsRaw, err := toklessDownload(client, base+"/SHA256SUMS")
	if err != nil {
		return fmt.Errorf("downloading Tokless checksums: %w", err)
	}
	want, ok := toklessChecksum(string(sumsRaw), asset)
	if !ok {
		return fmt.Errorf("release SHA256SUMS does not list %s", asset)
	}
	binary, err := toklessDownload(client, base+"/"+asset)
	if err != nil {
		return fmt.Errorf("downloading Tokless %s: %w", asset, err)
	}
	sum := sha256.Sum256(binary)
	if got := hex.EncodeToString(sum[:]); got != want {
		return fmt.Errorf("Tokless %s checksum mismatch: downloaded %s, release lists %s", asset, got, want)
	}

	dir := filepath.Join(home, ".local", "bin")
	if err := ensureDirWithinHome(home, dir); err != nil {
		return err
	}
	infoDir := filepath.Join(home, ".local", "share", "tokless")
	if runtime.GOOS == "windows" {
		_, local := toklessWindowsAppData(home)
		infoDir = filepath.Join(local, "tokless")
	}
	if err := ensureDirWithinHome(home, infoDir); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".tokless-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName)
	if _, err := tmp.Write(binary); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Chmod(0o755); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	dest := filepath.Join(dir, toklessBinaryName())
	if runtime.GOOS == "windows" {
		// Rename cannot replace a running or existing executable on Windows.
		_ = os.Remove(dest)
	}
	if err := os.Rename(tmpName, dest); err != nil {
		return err
	}

	probeDir, err := os.MkdirTemp("", "engentic-probe-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(probeDir)
	version := toklessProbe(dest, "--version", probeDir)
	if version == "" {
		return fmt.Errorf("installed Tokless at %s does not answer --version", dest)
	}
	// Mirror the upstream install record so `tokless info` stays accurate.
	record := struct {
		Method  string `json:"method"`
		Path    string `json:"path"`
		Version string `json:"version"`
		At      string `json:"at"`
	}{"engentic", dest, version, time.Now().UTC().Format("2006-01-02T15:04:05Z")}
	data, err := json.Marshal(record)
	if err != nil {
		return err
	}
	return fsx.AtomicWrite(filepath.Join(infoDir, "install.json"), append(data, '\n'), 0o644)
}
