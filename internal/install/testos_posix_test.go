//go:build !windows

package install

import "syscall"

func setUmaskZero() func() {
	old := syscall.Umask(0)
	return func() { syscall.Umask(old) }
}

func notDirErr() error { return syscall.ENOTDIR }
