//go:build unix && !darwin && !linux

package main

import "os"

func beginSetupChecklist(_, _ *os.File, _ int) func() { return nil }
