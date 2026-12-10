//go:build windows

package install

import "golang.org/x/sys/windows"

func setUmaskZero() func() { return func() {} }

func notDirErr() error { return windows.ERROR_DIRECTORY }
