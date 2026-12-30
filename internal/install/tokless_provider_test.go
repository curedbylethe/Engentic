package install

import (
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func fakeTokless(t *testing.T) (home, bin string) {
	t.Helper()
	home, bin = t.TempDir(), t.TempDir()
	for _, key := range toklessRedirects {
		t.Setenv(key, "")
	}
	t.Setenv("PATH", bin)
	if testWindows {
		home, bin = settlePath(home), settlePath(bin)
		t.Setenv("PATH", bin)
		if err := os.WriteFile(filepath.Join(bin, "tokless.exe"), fakeExeBytes(t, "tokless", "1.0.19", false, true), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(bin, "opencode.exe"), fakeExeBytes(t, "opencode", "", false, false), 0o755); err != nil {
			t.Fatal(err)
		}
		return home, bin
	}
	script := `#!/bin/sh
case "$1" in
--version) echo "1.0.19" ;;
--help)
  printf '%s\n' ' --add  additive' ' --no-project' "${LAST_FLAG:---no-self-update}" ;;
*)
  printf '%s\n' "$PWD" "$HOME" "$@" > "$HOME/invocation"
  read line && exit 2
  exit "${INSTALL_EXIT:-0}" ;;
esac
: > "$PWD/probe-cwd"
: > "$HOME/probe-home"
test -z "$CODEX_HOME" || : > "$CODEX_HOME/probe-redirect"
`
	if err := os.WriteFile(filepath.Join(bin, "tokless"), []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(bin, "opencode"), []byte("#!/bin/sh\necho \"OpenCode ${OC_VERSION:-v2.5.0}\"\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	return home, bin
}

func TestToklessProviderIsolationAndApply(t *testing.T) {
	home, _ := fakeTokless(t)
	t.Setenv("CODEX_HOME", home)
	t.Setenv("OC_VERSION", "unknown")
	p, err := PrepareTokless(home, []string{"claude-code", "codex", "codex", "opencode"})
	if err != nil {
		t.Fatal(err)
	}
	if p.Version != "1.0.19" || p.Harnesses["opencode"] != "opencode2" {
		t.Fatalf("unexpected provider version or mapping: %q, %v", p.Version, p.Harnesses)
	}
	files, err := os.ReadDir(home)
	if err != nil || len(files) != 0 {
		t.Fatalf("preview changed home: %v %v", files, err)
	}
	if err := p.Apply(); err != nil {
		t.Fatal(err)
	}
	got, err := os.ReadFile(filepath.Join(home, "invocation"))
	if err != nil {
		t.Fatal(err)
	}
	want := []string{resolveNonStrict(home), resolveNonStrict(home), "--tools", "rtk,projectmem,context-mode,codegraph,caveman,ponytail", "--agents", "claude,codex,opencode2", "--add", "--no-project", "--no-self-update"}
	if !reflect.DeepEqual(strings.Split(strings.TrimSpace(string(got)), "\n"), want) {
		t.Fatalf("unexpected invocation: %s", got)
	}
	t.Setenv("INSTALL_EXIT", "9")
	p, err = PrepareTokless(home, []string{"opencode"})
	if err != nil {
		t.Fatal(err)
	}
	if err := p.Apply(); err == nil {
		t.Fatal("expected provider failure")
	}
}

func TestToklessProviderBlocksUnsafeApply(t *testing.T) {
	home, bin := fakeTokless(t)
	t.Setenv("LAST_FLAG", "--no-self-update-preview")
	outside := filepath.Join(t.TempDir(), "missing")
	link := filepath.Join(home, "redirect")
	if err := makeDirLink(outside, link); err != nil {
		t.Fatal(err)
	}
	t.Setenv("CODEX_HOME", filepath.Join(link, "codex"))
	p, err := PrepareTokless(home, []string{"opencode"})
	if err == nil || p == nil || p.Ready || p.Apply() == nil {
		t.Fatalf("expected blocked operation: %v", err)
	}
	for _, want := range []string{"CODEX_HOME is outside", "lacks --no-self-update"} {
		if !strings.Contains(err.Error(), want) {
			t.Errorf("missing %q: %v", want, err)
		}
	}
	files, err := os.ReadDir(home)
	if err != nil || len(files) != 1 || files[0].Name() != "redirect" {
		t.Fatalf("unexpected files: %v %v", files, err)
	}
	if err := os.Remove(filepath.Join(bin, "tokless"+exeSuffix)); err != nil {
		t.Fatal(err)
	}
	if _, err := PrepareTokless(home, []string{"codex"}); err == nil || !strings.Contains(err.Error(), "tokless not found") {
		t.Fatalf("missing provider: %v", err)
	}
}

func TestPrepareToklessRejectsCoreOnlyHarnesses(t *testing.T) {
	home, _ := fakeTokless(t)
	for _, h := range []string{"pi", "antigravity", "copilot", "cursor"} {
		p, err := PrepareTokless(home, []string{h})
		if err == nil || p != nil {
			t.Fatalf("core-only %s: want nil provider + error, got provider=%+v err=%v", h, p, err)
		}
		want := `Tokless does not support harness(es) "` + h + `"`
		if !strings.Contains(err.Error(), want) || !strings.Contains(err.Error(), "no Tokless agent mapping") {
			t.Fatalf("core-only %s: error %q must contain %q + mapping note", h, err, want)
		}
	}
	if _, err := PrepareTokless(home, []string{"codex", "pi"}); err == nil || !strings.Contains(err.Error(), `"pi"`) {
		t.Fatalf("mixed explicit selection must fail naming pi, got %v", err)
	}
	// No explicit selection narrows the seven defaults to the Tokless-supported three.
	p, err := PrepareTokless(home, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(p.Harnesses) != 3 {
		t.Fatalf("default Tokless harnesses = %v, want the three supported", p.Harnesses)
	}
	for _, h := range []string{"claude-code", "codex", "opencode"} {
		if _, ok := p.Harnesses[h]; !ok {
			t.Fatalf("default Tokless harnesses missing %s: %v", h, p.Harnesses)
		}
	}
	for _, h := range []string{"pi", "antigravity", "copilot", "cursor"} {
		if _, ok := p.Harnesses[h]; ok {
			t.Fatalf("default Tokless harnesses must exclude core-only %s: %v", h, p.Harnesses)
		}
	}
}
