//go:build unix

package main

import (
	"os"

	"golang.org/x/sys/unix"
)

func setupTerminal(file *os.File) bool {
	_, terminal := terminalSize(file)
	return terminal
}

func terminalSize(file *os.File) (int, bool) {
	size, err := unix.IoctlGetWinsize(int(file.Fd()), unix.TIOCGWINSZ)
	if err != nil {
		return 0, false
	}
	return int(size.Col), true
}

func setupStandaloneConsole() bool { return false }

func beginDoctorANSI(_ *os.File) func() { return func() {} }
