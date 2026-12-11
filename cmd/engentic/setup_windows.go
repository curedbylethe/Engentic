package main

import (
	"os"
	"unsafe"

	"golang.org/x/sys/windows"
)

func setupTerminal(file *os.File) bool {
	var mode uint32
	return windows.GetConsoleMode(windows.Handle(file.Fd()), &mode) == nil
}

func setupStandaloneConsole() bool {
	var pid uint32
	list := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetConsoleProcessList")
	count, _, _ := list.Call(uintptr(unsafe.Pointer(&pid)), 1)
	return count == 1
}
