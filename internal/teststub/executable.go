// Package teststub installs a copy of a test executable as a command fixture.
package teststub

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

// Install copies the test executable under name and returns its directory.
// The test binary's TestMain handles invocations under that name.
func Install(t *testing.T, name string) string {
	t.Helper()
	dir := t.TempDir()
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(self)
	if err != nil {
		t.Fatal(err)
	}
	if runtime.GOOS == "windows" {
		name += ".exe"
	}
	if err := os.WriteFile(filepath.Join(dir, name), data, 0700); err != nil {
		t.Fatal(err)
	}
	return dir
}
