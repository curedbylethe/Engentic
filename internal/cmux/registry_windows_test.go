//go:build windows

package cmux

import (
	"testing"
	"time"
)

func TestAcquireRegistryLockBlocksAndReleases(t *testing.T) {
	dir := t.TempDir()
	release, err := acquireRegistryLock(dir)
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() {
		release2, err := acquireRegistryLock(dir)
		if err == nil {
			release2()
		}
		done <- err
	}()
	select {
	case err := <-done:
		t.Fatalf("second acquire finished while lock held: %v", err)
	case <-time.After(500 * time.Millisecond):
	}
	release()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("acquire after release: %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("second acquire did not complete after release")
	}
	// Re-acquire after full release also works (unlock really released).
	release, err = acquireRegistryLock(dir)
	if err != nil {
		t.Fatal(err)
	}
	release()
}
