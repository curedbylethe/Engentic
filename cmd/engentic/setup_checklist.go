package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"
)

func terminalSetupChoices(out io.Writer, input *bufio.Reader, question string, options []string, defaultChoice string) ([]string, bool) {
	if os.Getenv("TERM") != "dumb" {
		if restore := beginSetupChecklist(os.Stdin, os.Stdout, setupChecklistRows(question, options)+1); restore != nil {
			defer restore()
			return setupChecklist(out, input, question, options, defaultChoice, terminalColorEnabled())
		}
	}
	return setupChoices(out, input, question, options, defaultChoice)
}

func terminalColorEnabled() bool { return os.Getenv("NO_COLOR") == "" }

func setupChecklistRows(question string, options []string) int {
	// Count the question, the options, and the controls below them.
	return strings.Count(question, "\n") + len(options) + 2
}

func setupChecklist(out io.Writer, input *bufio.Reader, question string, options []string, defaultChoice string, color bool) ([]string, bool) {
	checked := make([]bool, len(options))
	for i := range checked {
		checked[i] = defaultChoice == "all"
	}
	cursor := 0
	const controls = "Arrows move  Space toggle  A toggle all  Enter next  Q quit"
	notice := controls
	clear := fmt.Sprintf("\x1b[%dA\r\x1b[J", setupChecklistRows(question, options))
	focus, reset := "", ""
	if color {
		focus, reset = "\x1b[1;36m", "\x1b[0m"
	}
	var escape byte
	for {
		fmt.Fprintln(out, question)
		for i, option := range options {
			marker := " "
			if checked[i] {
				marker = "x"
			}
			line := fmt.Sprintf("[%s] %s", marker, setupLabel(option))
			if i == cursor {
				fmt.Fprintf(out, "> %s%s%s\n", focus, line, reset)
			} else {
				fmt.Fprintln(out, " ", line)
			}
		}
		fmt.Fprintln(out, notice)
		notice = controls

		for {
			key, err := input.ReadByte()
			if err != nil {
				fmt.Fprint(out, clear)
				return nil, false
			}
			switch {
			case key == 27:
				escape = key
				continue
			case escape == 27 && (key == '[' || key == 'O'):
				escape = key
				continue
			case escape == '[' || escape == 'O':
				escape = 0
				switch key {
				case 'A':
					cursor = (cursor - 1 + len(options)) % len(options)
				case 'B':
					cursor = (cursor + 1) % len(options)
				default:
					continue
				}
			default:
				escape = 0
				switch key {
				case ' ':
					checked[cursor] = !checked[cursor]
				case 'a', 'A':
					selectAll := slices.Contains(checked, false)
					for i := range checked {
						checked[i] = selectAll
					}
				case '\t':
					cursor = (cursor + 1) % len(options)
				case 'q', 'Q', 3, 4:
					fmt.Fprint(out, clear)
					return nil, false
				case '\r', '\n':
					var selected []string
					for i, option := range options {
						if checked[i] {
							selected = append(selected, option)
						}
					}
					if len(selected) > 0 || defaultChoice == "none" {
						fmt.Fprint(out, clear)
						return selected, true
					}
					notice = "Select at least one coding agent. Use Space or A to select."
				default:
					continue
				}
			}
			fmt.Fprint(out, clear)
			break
		}
	}
}

func setupLabel(option string) string {
	switch option {
	case "rtk":
		return "rtk — compress command output"
	case "projectmem":
		return "projectmem — record project decisions"
	case "context-mode":
		return "context-mode — filter large tool output"
	case "codegraph":
		return "codegraph — index code and callers"
	case "caveman":
		return "caveman — terse responses with clarity exceptions"
	case "ponytail":
		return "ponytail — minimal code, reuse before writing your own"
	default:
		return option
	}
}
