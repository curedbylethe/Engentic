//go:build darwin || linux

package main

import (
	"os"
	"os/signal"
	"sync"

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
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, unix.SIGHUP, unix.SIGINT, unix.SIGQUIT, unix.SIGTERM)
	if unix.IoctlSetTermios(fd, setupSetTermios, &mode) != nil {
		signal.Stop(signals)
		return nil
	}
	restore := sync.OnceFunc(func() { unix.IoctlSetTermios(fd, setupSetTermios, saved) })
	done := make(chan struct{})
	go func() {
		select {
		case sig := <-signals:
			restore()
			os.Exit(128 + int(sig.(unix.Signal)))
		case <-done:
		}
	}()
	return func() {
		restore()
		signal.Stop(signals)
		close(done)
	}
}
