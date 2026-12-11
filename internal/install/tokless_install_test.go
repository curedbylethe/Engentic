package install

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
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

var fakeExeCache = map[string][]byte{}

const fakeToklessGoSrc = `package main

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

const bakedVersion = __VERSION__
const envAware = __ENV_AWARE__
const providerVariant = __PROVIDER__

func main() {
	args := os.Args[1:]
	version := bakedVersion
	if envAware {
		if v := os.Getenv("TOKLESS_VERSION"); v != "" {
			version = v
		}
	}
	if len(args) > 0 && args[0] == "--version" {
		fmt.Println(version)
	} else if len(args) > 0 && args[0] == "--help" {
		fmt.Println(" --add  additive")
		fmt.Println(" --no-project")
		if providerVariant {
			flag := os.Getenv("LAST_FLAG")
			if flag == "" {
				flag = "--no-self-update"
			}
			fmt.Println(flag)
		} else {
			fmt.Println(" --no-self-update")
		}
	} else {
		wd, _ := os.Getwd()
		home := os.Getenv("HOME")
		lines := append([]string{wd, home}, args...)
		_ = os.WriteFile(filepath.Join(home, "invocation"), []byte(strings.Join(lines, "\n")+"\n"), 0o644)
		if line, _ := bufio.NewReader(os.Stdin).ReadString('\n'); line != "" {
			os.Exit(2)
		}
		code := 0
		if v := os.Getenv("INSTALL_EXIT"); v != "" {
			code, _ = strconv.Atoi(v)
		}
		os.Exit(code)
	}
	wd, _ := os.Getwd()
	_ = os.WriteFile(filepath.Join(wd, "probe-cwd"), nil, 0o644)
	if home := os.Getenv("HOME"); home != "" {
		_ = os.WriteFile(filepath.Join(home, "probe-home"), nil, 0o644)
	}
	if redirect := os.Getenv("CODEX_HOME"); redirect != "" {
		_ = os.WriteFile(filepath.Join(redirect, "probe-redirect"), nil, 0o644)
	}
}
`

const fakeOpencodeGoSrc = `package main

import (
	"fmt"
	"os"
)

func main() {
	v := os.Getenv("OC_VERSION")
	if v == "" {
		v = "v2.5.0"
	}
	fmt.Println("OpenCode " + v)
}
`

// fakeExeBytes builds a compiled fake executable (kind tokless|opencode) once
// per variant. Windows cannot exec the POSIX sh fakes, so tests there use
// these; POSIX keeps the script bytes.
func fakeExeBytes(t *testing.T, kind, version string, envAware, provider bool) []byte {
	t.Helper()
	key := fmt.Sprintf("%s|%s|%v|%v", kind, version, envAware, provider)
	if b, ok := fakeExeCache[key]; ok {
		return b
	}
	src := fakeOpencodeGoSrc
	if kind == "tokless" {
		src = strings.ReplaceAll(fakeToklessGoSrc, "__VERSION__", fmt.Sprintf("%q", version))
		src = strings.ReplaceAll(src, "__ENV_AWARE__", map[bool]string{true: "true", false: "false"}[envAware])
		src = strings.ReplaceAll(src, "__PROVIDER__", map[bool]string{true: "true", false: "false"}[provider])
	}
	dir := t.TempDir()
	srcPath := filepath.Join(dir, "main.go")
	if err := os.WriteFile(srcPath, []byte(src), 0o644); err != nil {
		t.Fatal(err)
	}
	out := filepath.Join(dir, "fake"+exeSuffix)
	goExe := filepath.Join(runtime.GOROOT(), "bin", "go"+exeSuffix)
	if _, err := os.Stat(goExe); err != nil {
		goExe = "go"
	}
	cmd := exec.Command(goExe, "build", "-o", out, srcPath)
	if combined, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("build fake %s: %v\n%s", kind, err, combined)
	}
	b, err := os.ReadFile(out)
	if err != nil {
		t.Fatal(err)
	}
	fakeExeCache[key] = b
	return b
}

// fakeToklessServeBytes returns the bytes served/installed as the tokless
// binary: the sh script on POSIX, a compiled fake on Windows.
func fakeToklessServeBytes(t *testing.T, version string, envAware bool) []byte {
	t.Helper()
	if testWindows {
		return fakeExeBytes(t, "tokless", version, envAware, false)
	}
	if envAware {
		return []byte(strings.Replace(fakeToklessBinary, "1.0.20", "${TOKLESS_VERSION:-"+version+"}", 1))
	}
	return []byte(fakeToklessBinary)
}

func writeFakeTokless(t *testing.T, dir, version string, envAware bool) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(dir, "tokless"+exeSuffix), fakeToklessServeBytes(t, version, envAware), 0o755); err != nil {
		t.Fatal(err)
	}
}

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
	serve := fakeToklessServeBytes(t, "1.0.20", false)
	base := fakeReleaseServer(t, serve, false)
	previous := ToklessReleaseBase
	ToklessReleaseBase = base
	t.Cleanup(func() { ToklessReleaseBase = previous })

	home := t.TempDir()
	emptyBin := t.TempDir()
	for _, key := range toklessRedirects {
		t.Setenv(key, "")
	}
	t.Setenv("PATH", emptyBin)
	t.Setenv("ENGENTIC_TOKLESS_RELEASE_BASE", "")
	if err := InstallLatestTokless(home); err != nil {
		t.Fatal(err)
	}
	dest := filepath.Join(home, ".local", "bin", "tokless"+exeSuffix)
	got, err := os.ReadFile(dest)
	if err != nil || string(got) != string(serve) {
		t.Fatalf("installed binary: %v %q", err, got)
	}
	info, err := os.Stat(dest)
	if err != nil || (!testWindows && info.Mode().Perm()&0o100 == 0) {
		t.Fatalf("installed binary not executable: %v %v", info, err)
	}
	recordPath := filepath.Join(home, ".local", "share", "tokless", "install.json")
	if testWindows {
		recordPath = filepath.Join(home, "AppData", "Local", "tokless", "install.json")
	}
	record, err := os.ReadFile(recordPath)
	if err != nil || !strings.Contains(string(record), `"method":"engentic"`) || !strings.Contains(string(record), `"version":"1.0.20"`) {
		t.Fatalf("install record: %v %s", err, record)
	}
	var marker struct{ Path string }
	if err := json.Unmarshal(record, &marker); err != nil || !samePath(marker.Path, resolveNonStrict(dest)) {
		t.Fatalf("install record executable: %q, %v", marker.Path, err)
	}
	// The bootstrapped binary is found without tokless on PATH.
	p, err := PrepareTokless(home, []string{"codex"})
	if err != nil || !p.Ready || p.Version != "1.0.20" || p.NeedsTokless != "" {
		t.Fatalf("probe after bootstrap: %v %+v", err, p)
	}
}

func TestInstallLatestToklessRejectsBadChecksum(t *testing.T) {
	base := fakeReleaseServer(t, fakeToklessServeBytes(t, "1.0.20", false), true)
	previous := ToklessReleaseBase
	ToklessReleaseBase = base
	t.Cleanup(func() { ToklessReleaseBase = previous })
	t.Setenv("ENGENTIC_TOKLESS_RELEASE_BASE", "")

	home := t.TempDir()
	err := InstallLatestTokless(home)
	if err == nil || !strings.Contains(err.Error(), "checksum mismatch") {
		t.Fatalf("expected checksum failure: %v", err)
	}
	if _, statErr := os.Stat(filepath.Join(home, ".local", "bin", "tokless"+exeSuffix)); !os.IsNotExist(statErr) {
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
		{"windows", "arm64", "tokless-windows-x64.exe", false},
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
	writeFakeTokless(t, bin, "1.0.20", true)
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
	writeFakeTokless(t, bin, "1.0.20", true)
	homeBin := filepath.Join(home, ".local", "bin")
	if err := os.MkdirAll(homeBin, 0o755); err != nil {
		t.Fatal(err)
	}
	writeFakeTokless(t, homeBin, "1.0.20", false)
	t.Setenv("TOKLESS_VERSION", "1.0.18")
	p, err := PrepareTokless(home, []string{"codex"})
	if err != nil || p.NeedsTokless != "" || !strings.HasSuffix(p.Path, filepath.Join(".local", "bin", "tokless"+exeSuffix)) {
		t.Fatalf("expected bootstrapped binary to win over outdated PATH binary: %v %+v", err, p)
	}
}

func TestInstallLatestToklessRejectsRemoteHTTPBase(t *testing.T) {
	t.Setenv("ENGENTIC_TOKLESS_RELEASE_BASE", "http://example.com/releases")
	err := InstallLatestTokless(t.TempDir())
	if err == nil || !strings.Contains(err.Error(), "https") {
		t.Fatalf("expected https rejection before any download: %v", err)
	}
}

func TestInstallLatestToklessRefusesSymlinkedBin(t *testing.T) {
	home := t.TempDir()
	outside := t.TempDir()
	if err := os.MkdirAll(filepath.Join(home, ".local"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := makeDirLink(outside, filepath.Join(home, ".local", "bin")); err != nil {
		t.Fatal(err)
	}
	t.Setenv("ENGENTIC_TOKLESS_RELEASE_BASE", fakeReleaseServer(t, fakeToklessServeBytes(t, "1.0.20", false), false))
	err := InstallLatestTokless(home)
	if err == nil || !strings.Contains(err.Error(), "symlink") {
		t.Fatalf("expected symlinked bin refusal: %v", err)
	}
	if entries, _ := os.ReadDir(outside); len(entries) != 0 {
		t.Fatalf("nothing must be written outside home, found %v", entries)
	}
}
