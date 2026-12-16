# STAGE-01 Align audit text tables

Align harness findings and environment key/value rows in one commit.
requires: none; required by: stage 2.

## Scope

Update both audit text renderers and their layout assertions. Stage 2 covers help.

## Acceptance criteria covered

- Audit text mode renders finding fields (severity/kind, check, detail) and key/value sections as aligned tables via the same stdlib `text/tabwriter` approach as the collision table; section headers and all field values preserved. Check the text goldens.
- JSON output on stdout is byte-identical to before (JSON stays the machine contract); only human text layout changes. Check the unchanged JSON goldens.
- Existing text assertions still pass by value (`tests/test_audit_cli.py`, `tests/test_cli.py` help asserts, Go CLI tests), updated only where layout changed. Check the audit assertions here. Stage 2 checks help.

## Dependencies

Uses the collision renderer as a reference. There is no import dependency.

## Gaps resolved here

GAP-1 supplies the base and rendering pattern. GAP-3 leaves the changelog to stage 2.

## Context

- `internal/audit/harness.go:95-115` — `HarnessReport.WriteText` writes one table per harness with SEVERITY, KIND, CHECK, DETAIL. Keep section headers and the empty-findings PASS line byte-for-byte.
- `internal/audit/env.go:284-310` — `EnvReport.WriteText` uses one two-column table per section. Keep headers outside the table. Give `codegraph.db present` and `locks` separate rows. Render suggestions as a single sanitized cell.
- `internal/install/install.go:935-996` — mirror `blockedTargetsTable`: `tabwriter.NewWriter(&b, 0, 8, 2, ' ', 0)`. Replace tab, vertical tab, newline, form feed, and carriage return with spaces byte-wise before writing cells.
- `internal/audit/harness_test.go:56-80` and `internal/audit/env_test.go:100-116` pin text and JSON. Update the environment suggestions assertion too.

File ownership:

- `internal/audit/harness.go` — **exclusive to this stage**
- `internal/audit/env.go` — **exclusive to this stage**
- `internal/audit/harness_test.go` — **exclusive to this stage**
- `internal/audit/env_test.go` — **exclusive to this stage**

## Verification

Run `go test ./internal/audit/`, the audit CLI suite with the built binary, and `sh scripts/verify.sh` before commit.

## What the agent must not do

Keep audit read-only. Preserve JSON encoding, tags, and `WriteText` signatures. Leave the install renderer and the unstaged edit in GAP-2 alone. Use stdlib only.

## Definition of done

Text goldens show aligned fields and preserved values. JSON goldens and CLI value assertions pass unchanged. The commit touches only owned files.

## Open questions carried

None.
