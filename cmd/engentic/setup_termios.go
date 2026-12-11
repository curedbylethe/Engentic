//go:build darwin || linux

package main

import (
	"os"

	"golang.org/x/sys/unix"
)

func beginSetupChecklist(input, output *os.File, rows int) func() {
	size, err := unix.IoctlGetWinsize(int(output.Fd()), unix.TIOCGWINSZ)
	if err != nil || size.Col < 60 || int(size.Row) < rows {
		return nil
	}
	fd := int(input.Fd())
	saved, err := unix.IoctlGetTermios(fd, setupGetTermios)
	if err != nil {
		return nil
	}
	mode := *saved
	mode.Lflag &^= unix.ICANON | unix.ECHO | unix.ISIG | unix.IEXTEN
	mode.Cc[unix.VMIN], mode.Cc[unix.VTIME] = 1, 0
	if unix.IoctlSetTermios(fd, setupSetTermios, &mode) != nil {
		return nil
	}
	return func() { unix.IoctlSetTermios(fd, setupSetTermios, saved) }
}
