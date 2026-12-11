//go:build unix

package main

import (
	"os"

	"golang.org/x/sys/unix"
)

func setupTerminal(file *os.File) bool {
	_, err := unix.IoctlGetWinsize(int(file.Fd()), unix.TIOCGWINSZ)
	return err == nil
}

func setupStandaloneConsole() bool { return false }
