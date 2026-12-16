# STAGE-02 Align help flag defaults

Align help columns and record both layout changes in one commit.
requires: stage 1; required by: none.

## Scope

Update `printFlagDefaults`, add a layout test, and write the Unreleased entry.

## Acceptance criteria covered

- `printFlagDefaults` renders flag, usage, and default as aligned columns for every command that uses it. Check the exact-output test and caller help.
- JSON output on stdout is byte-identical to before (JSON stays the machine contract); only human text layout changes. Check the unchanged JSON assertions and diff.
- Existing text assertions still pass by value (`tests/test_audit_cli.py`, `tests/test_cli.py` help asserts, Go CLI tests), updated only where layout changed. Check the help assertions here. Stage 1 checks audit.
- Full verification gate green; `CHANGELOG.md` notes the human-output alignment. Check the full gate and Unreleased entry.

## Dependencies

Stage 1 supplies the audit change named by the changelog.

## Gaps resolved here

Reuse the GAP-1 pattern for help. Record the layout changes per GAP-3.

## Context

- `cmd/engentic/help.go:10-31` — `printFlagDefaults` owns rows only. Its callers are install, init, validate, and session. Use one `tabwriter.NewWriter(&b, 0, 8, 2, ' ', 0)` block with FLAG, USAGE, DEFAULT. Keep two-space flag indentation and placeholders.
- Replace tab, vertical tab, newline, form feed, and carriage return byte-wise with spaces in cells. Write three cells even when a value is empty. Trim trailing padding after alignment.
- Keep existing default formatting, including quotes for strings. Suppress empty, false, and zero defaults. Keep existing writer error handling.
- Cover exact output with string and suppressed defaults, empty usage, and multiline usage.

File ownership:

- `cmd/engentic/help.go` — **exclusive to this stage**
- `cmd/engentic/help_test.go` — **exclusive to this stage**
- `CHANGELOG.md` — **exclusive to this stage**

## Verification

Run `go test ./cmd/engentic/`, the CLI suite with the built binary, and `sh scripts/verify.sh` before commit. Inspect help for install, init, validate check-plan, and a session subcommand.

## What the agent must not do

Keep caller Usage lines, flag definitions, and JSON paths unchanged. Use plain stdlib text with no color. Leave audit, install, and the unstaged edit in GAP-2 alone.

## Definition of done

Help shows aligned columns with unchanged defaults and usage values. CLI assertions pass. The Unreleased entry names audit and help, and the commit touches only owned files.

## Open questions carried

None.
