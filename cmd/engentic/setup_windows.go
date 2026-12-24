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

func terminalSize(file *os.File) (int, bool) {
	if !setupTerminal(file) {
		return 0, false
	}
	var info windows.ConsoleScreenBufferInfo
	if windows.GetConsoleScreenBufferInfo(windows.Handle(file.Fd()), &info) != nil {
		return 0, true
	}
	return int(info.Window.Right) - int(info.Window.Left) + 1, true
}

func beginDoctorANSI(file *os.File) func() {
	out := windows.Handle(file.Fd())
	var mode uint32
	if windows.GetConsoleMode(out, &mode) != nil {
		return nil
	}
	withANSI := mode | windows.ENABLE_PROCESSED_OUTPUT | windows.ENABLE_VIRTUAL_TERMINAL_PROCESSING
	if mode == withANSI {
		return func() {}
	}
	if windows.SetConsoleMode(out, withANSI) != nil {
		return nil
	}
	return func() { _ = windows.SetConsoleMode(out, mode) }
}

func beginSetupChecklist(input, output *os.File, rows int) func() {
	in, out := windows.Handle(input.Fd()), windows.Handle(output.Fd())
	var info windows.ConsoleScreenBufferInfo
	var inMode, outMode uint32
	if windows.GetConsoleScreenBufferInfo(out, &info) != nil ||
		info.Window.Right-info.Window.Left+1 < 60 ||
		int(info.Window.Bottom-info.Window.Top+1) < rows ||
		windows.GetConsoleMode(in, &inMode) != nil ||
		windows.GetConsoleMode(out, &outMode) != nil {
		return nil
	}
	mode := inMode &^ (windows.ENABLE_LINE_INPUT | windows.ENABLE_ECHO_INPUT | windows.ENABLE_PROCESSED_INPUT)
	if windows.SetConsoleMode(in, mode|windows.ENABLE_VIRTUAL_TERMINAL_INPUT) != nil {
		return nil
	}
	if windows.SetConsoleMode(out, outMode|windows.ENABLE_PROCESSED_OUTPUT|windows.ENABLE_VIRTUAL_TERMINAL_PROCESSING) != nil {
		windows.SetConsoleMode(in, inMode)
		return nil
	}
	return func() {
		windows.SetConsoleMode(in, inMode)
		windows.SetConsoleMode(out, outMode)
	}
}

func setupStandaloneConsole() bool {
	var pid uint32
	list := windows.NewLazySystemDLL("kernel32.dll").NewProc("GetConsoleProcessList")
	count, _, _ := list.Call(uintptr(unsafe.Pointer(&pid)), 1)
	return count == 1
}
