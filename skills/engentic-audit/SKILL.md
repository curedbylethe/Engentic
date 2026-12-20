---
name: engentic-audit
description: >
  Read-only forensic audit of stateful features across UI, API, and persistence
  layers: enumerates states and transitions, flags impossible or missing
  transitions with file:line evidence and minimal reproduction scripts, and
  outputs ready-to-file engentic-issue candidates. Use for /engentic-audit or
  state-machine transition audits.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Engentic Audit

Read-only forensic audit of a stateful feature or subsystem, turning invalid or missing state transitions into concrete, evidence-backed `engentic-issue` candidates. You change no repository files and never launch a competing auto-fix loop.

Adapted from Copybook's state-machine check (`@Voxyz_ai`, CC BY 4.0: https://copybook.page/t/state-machine-check-for-wrong-transitions), integrated upstream of `engentic-issue` and `engentic-plan` Step 3.

## Prerequisites

- A named stateful feature, flow, or subsystem within a repository checkout.

## Responsibilities

1. **Scope the stateful subsystem.** Use `codegraph_explore` (when `.codegraph/` exists) and read every file that reads or writes the feature's state across UI, service/controller, and storage layers.
2. **Enumerate states and transitions.** Build a complete table of every observed state, legal transition, guard condition, and side effect, citing exact `path:line` evidence. Separate **verified** (observed in code) from **inferred**.
3. **Flag invalid and missing transitions.** Number defects where impossible transitions are permitted (for example `cancelled -> shipped`), duplicate/out-of-order transitions lack idempotency guards, failures/timeouts strand state with no recovery, or client/UI and server/DB state diverge.
4. **Verify reproducibly (read-only).** Write minimal reproduction commands or scratch scripts in `/tmp` and record exact output. Drop candidates lacking code evidence or reproduction.
5. **Optional untracked visual state chart.** Emit one self-contained offline HTML state graph to an untracked temp path if helpful; when `Design: Aporia` is opted in (`contracts/APORIA-BRIDGE.md`), style with Aporia tokens and mark invalid transitions with red accent + 5px square mark + explicit text label.
6. **Hand off to the standard lifecycle.** Format confirmed defects as ready-to-file `engentic-issue` candidates (remediation flows through `engentic-issue` -> `engentic-plan` -> `engentic-implement` -> `engentic-review`).

## Outputs

- State-transition table (`path:line`, verified vs inferred), numbered confirmed defects with `/tmp` reproduction output, optional untracked HTML graph, and ready-to-file `engentic-issue` candidates.

## Completion criteria

- Every reported defect carries verified `path:line` evidence and reproducible output (or explicit verification limit).
- Tracked repository files remain unchanged.

## Do not

- Modify tracked repository files, create branches, or commit code.
- Embed a parallel auto-fix loop that bypasses `engentic-issue` and `engentic-plan`.
- Report speculative transitions without `path:line` evidence.
