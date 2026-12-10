package install

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

const fakeToklessBinary = `#!/bin/sh
case "$1" in
--version) echo "1.0.20" ;;
--help) printf '%s\n' ' --add  additive' ' --no-project' ' --no-self-update' ;;
*) exit 0 ;;
esac
`

func fakeReleaseServer(t *testing.T, binary []byte, corrupt bool) string {
	t.Helper()
	asset, err := toklessAssetName(runtime.GOOS, runtime.GOARCH)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(binary)
	if corrupt {
		sum[0] ^= 0xff
	}
	sums := fmt.Sprintf("%s  %s\n", hex.EncodeToString(sum[:]), asset)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/SHA256SUMS":
			_, _ = w.Write([]byte(sums))
		case "/" + asset:
			_, _ = w.Write(binary)
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(server.Close)
	return server.URL
}

func TestInstallLatestToklessVerifiesAndInstalls(t *testing.T) {
	base := fakeReleaseServer(t, []byte(fakeToklessBinary), false)
	previous := ToklessReleaseBase
	ToklessReleaseBase = base
	t.Cleanup(func() { ToklessReleaseBase = previous })

	home := t.TempDir()
	emptyBin := t.TempDir()
	for _, key := range toklessRedirects {
		t.Setenv(key, "")
	}
	t.Setenv("PATH", emptyBin)
	t.Setenv("AGENT_KIT_TOKLESS_RELEASE_BASE", "")
	if err := InstallLatestTokless(home); err != nil {
		t.Fatal(err)
	}
	dest := filepath.Join(home, ".local", "bin", "tokless")
	got, err := os.ReadFile(dest)
	if err != nil || string(got) != fakeToklessBinary {
		t.Fatalf("installed binary: %v %q", err, got)
	}
	info, err := os.Stat(dest)
	if err != nil || info.Mode().Perm()&0o100 == 0 {
		t.Fatalf("installed binary not executable: %v %v", info, err)
	}
	record, err := os.ReadFile(filepath.Join(home, ".local", "share", "tokless", "install.json"))
	if err != nil || !strings.Contains(string(record), `"method":"agent-kit"`) || !strings.Contains(string(record), `"version":"1.0.20"`) {
		t.Fatalf("install record: %v %s", err, record)
	}
	// The bootstrapped binary is found without tokless on PATH.
	p, err := PrepareTokless(home, []string{"codex"})
	if err != nil || !p.Ready || p.Version != "1.0.20" || p.NeedsTokless != "" {
		t.Fatalf("probe after bootstrap: %v %+v", err, p)
	}
}

func TestInstallLatestToklessRejectsBadChecksum(t *testing.T) {
	base := fakeReleaseServer(t, []byte(fakeToklessBinary), true)
	previous := ToklessReleaseBase
	ToklessReleaseBase = base
	t.Cleanup(func() { ToklessReleaseBase = previous })
	t.Setenv("AGENT_KIT_TOKLESS_RELEASE_BASE", "")

	home := t.TempDir()
	err := InstallLatestTokless(home)
	if err == nil || !strings.Contains(err.Error(), "checksum mismatch") {
		t.Fatalf("expected checksum failure: %v", err)
	}
	if _, statErr := os.Stat(filepath.Join(home, ".local", "bin", "tokless")); !os.IsNotExist(statErr) {
		t.Fatalf("binary installed despite bad checksum: %v", statErr)
	}
}

func TestToklessAssetName(t *testing.T) {
	cases := []struct {
		goos, goarch, want string
		wantErr            bool
	}{
		{"darwin", "arm64", "tokless-darwin-arm64", false},
		{"darwin", "amd64", "tokless-darwin-x64", false},
		{"linux", "amd64", "tokless-linux-x64", false},
		{"linux", "arm64", "tokless-linux-arm64", false},
		{"windows", "amd64", "tokless-windows-x64.exe", false},
		{"windows", "arm64", "", true},
		{"freebsd", "amd64", "", true},
		{"linux", "386", "", true},
	}
	for _, c := range cases {
		got, err := toklessAssetName(c.goos, c.goarch)
		if c.wantErr && err == nil {
			t.Errorf("%s/%s: expected error, got %s", c.goos, c.goarch, got)
		}
		if !c.wantErr && (err != nil || got != c.want) {
			t.Errorf("%s/%s: got %s, %v; want %s", c.goos, c.goarch, got, err, c.want)
		}
	}
}

func TestToklessVersionSatisfies(t *testing.T) {
	for version, want := range map[string]bool{
		"1.0.18":         false,
		"1.0.19":         true,
		"v1.0.20":        true,
		"tokless 1.0.21": true,
		"1.1.0":          true,
		"2.0.0":          true,
		"1.0":            false,
		"":               false,
		"unknown":        false,
	} {
		if got := toklessVersionSatisfies(version); got != want {
			t.Errorf("toklessVersionSatisfies(%q) = %v, want %v", version, got, want)
		}
	}
}

func TestToklessBelowMinimumVersionNeedsBootstrap(t *testing.T) {
	home, bin := fakeTokless(t)
	script := strings.Replace(fakeToklessBinary, "1.0.20", "${TOKLESS_VERSION:-1.0.20}", 1)
	if err := os.WriteFile(filepath.Join(bin, "tokless"), []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("TOKLESS_VERSION", "1.0.18")
	p, err := PrepareTokless(home, []string{"codex"})
	if err == nil || p.Ready || p.NeedsTokless == "" || !strings.Contains(p.NeedsTokless, "1.0.18") || !strings.Contains(err.Error(), "required version 1.0.19") {
		t.Fatalf("expected below-minimum needsTokless probe: %v %+v", err, p)
	}
	t.Setenv("TOKLESS_VERSION", "1.0.19")
	p, err = PrepareTokless(home, []string{"codex"})
	if err != nil || p.NeedsTokless != "" {
		t.Fatalf("minimum version should satisfy: %v %+v", err, p)
	}
}

func TestPrepareToklessPrefersBootstrappedOverOutdatedPath(t *testing.T) {
	home, bin := fakeTokless(t)
	script := strings.Replace(fakeToklessBinary, "1.0.20", "${TOKLESS_VERSION:-1.0.20}", 1)
	if err := os.WriteFile(filepath.Join(bin, "tokless"), []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	homeBin := filepath.Join(home, ".local", "bin")
	if err := os.MkdirAll(homeBin, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(homeBin, "tokless"), []byte(fakeToklessBinary), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("TOKLESS_VERSION", "1.0.18")
	p, err := PrepareTokless(home, []string{"codex"})
	if err != nil || p.NeedsTokless != "" || !strings.HasSuffix(p.Path, filepath.Join(".local", "bin", "tokless")) {
		t.Fatalf("expected bootstrapped binary to win over outdated PATH binary: %v %+v", err, p)
	}
}

func TestInstallLatestToklessRejectsRemoteHTTPBase(t *testing.T) {
	t.Setenv("AGENT_KIT_TOKLESS_RELEASE_BASE", "http://example.com/releases")
	err := InstallLatestTokless(t.TempDir())
	if err == nil || !strings.Contains(err.Error(), "https") {
		t.Fatalf("expected https rejection before any download: %v", err)
	}
}

func TestInstallLatestToklessRefusesSymlinkedBin(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("symlink setup differs on windows")
	}
	home := t.TempDir()
	outside := t.TempDir()
	if err := os.MkdirAll(filepath.Join(home, ".local"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Join(home, ".local", "bin")); err != nil {
		t.Fatal(err)
	}
	t.Setenv("AGENT_KIT_TOKLESS_RELEASE_BASE", fakeReleaseServer(t, []byte("#!/bin/sh\necho tokless 1.0.20\n"), false))
	err := InstallLatestTokless(home)
	if err == nil || !strings.Contains(err.Error(), "symlink") {
		t.Fatalf("expected symlinked bin refusal: %v", err)
	}
	if entries, _ := os.ReadDir(outside); len(entries) != 0 {
		t.Fatalf("nothing must be written outside home, found %v", entries)
	}
}
