package main

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

func setupCLIForHome(home string) *setupCLIInstall {
	destination := filepath.Join(home, ".local", "engentic", "bin", "engentic.exe")
	return &setupCLIInstall{
		destination: destination,
		apply: func() error {
			source, err := os.Executable()
			if err != nil {
				return err
			}
			return installWindowsCLI(source, destination)
		},
	}
}

func installWindowsCLI(source, destination string) error {
	dir := filepath.Dir(destination)
	if !filepath.IsAbs(dir) || strings.ContainsAny(dir, ";%") {
		return fmt.Errorf("cannot add directory %q to the user PATH", dir)
	}
	if err := copyWindowsCLI(source, destination); err != nil {
		return err
	}

	key, _, err := registry.CreateKey(registry.CURRENT_USER, "Environment", registry.QUERY_VALUE|registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer key.Close()

	changed, err := addWindowsUserPath(key, dir)
	if err != nil {
		return err
	}
	if changed {
		// Notify Explorer and other listeners so newly launched apps can inherit the updated PATH.
		send := windows.NewLazySystemDLL("user32.dll").NewProc("SendMessageTimeoutW")
		environment := windows.StringToUTF16Ptr("Environment")
		const (
			broadcast     = 0xffff
			settingChange = 0x001a
			abortIfHung   = 0x0002
			timeoutMillis = 100
		)
		send.Call(broadcast, settingChange, 0, uintptr(unsafe.Pointer(environment)), abortIfHung, timeoutMillis, 0)
	}
	return nil
}

func addWindowsUserPath(key registry.Key, dir string) (bool, error) {
	raw, kind, err := key.GetStringValue("Path")
	if errors.Is(err, registry.ErrNotExist) {
		kind = registry.SZ
	} else if err != nil {
		return false, err
	}
	effective := raw
	if kind == registry.EXPAND_SZ {
		effective, err = registry.ExpandString(raw)
		if err != nil {
			return false, err
		}
	}
	for _, entry := range filepath.SplitList(effective) {
		if strings.EqualFold(filepath.Clean(entry), dir) {
			return false, nil
		}
	}

	value := dir
	if raw != "" {
		value = raw + ";" + dir
	}
	if kind == registry.EXPAND_SZ {
		err = key.SetExpandStringValue("Path", value)
	} else {
		err = key.SetStringValue("Path", value)
	}
	return err == nil, err
}

func copyWindowsCLI(source, destination string) error {
	if existing, err := os.Lstat(destination); err == nil {
		if !existing.Mode().IsRegular() {
			return fmt.Errorf("move the existing item at %q aside and rerun setup", destination)
		}
		original, err := os.Stat(source)
		if err != nil {
			return err
		}
		if os.SameFile(original, existing) {
			return nil
		}
		if original.Size() == existing.Size() {
			a, err := os.ReadFile(source)
			if err != nil {
				return err
			}
			b, err := os.ReadFile(destination)
			if err != nil {
				return err
			}
			if bytes.Equal(a, b) {
				return nil
			}
		}
		return fmt.Errorf("move the existing executable at %q aside and rerun setup", destination)
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}

	dir := filepath.Dir(destination)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return err
	}
	in, err := os.Open(source)
	if err != nil {
		return err
	}
	defer in.Close()
	tmp, err := os.CreateTemp(dir, ".engentic-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	_, copyErr := io.Copy(tmp, in)
	if err := errors.Join(copyErr, tmp.Close()); err != nil {
		return err
	}
	from, err := windows.UTF16PtrFromString(tmp.Name())
	if err != nil {
		return err
	}
	to, err := windows.UTF16PtrFromString(destination)
	if err != nil {
		return err
	}
	// Unlike os.Rename on Windows, MoveFile fails if the destination now exists.
	return windows.MoveFile(from, to)
}
