---
name: state-audit
description: >
  Read-only forensic audit of stateful features across UI, API, and persistence
  layers: enumerates states and transitions, flags impossible or missing
  transitions with file:line evidence and minimal reproduction scripts, and
  outputs ready-to-file /file-issue bug candidates. Use for /state-audit,
  "audit state transitions", or "check this state machine for bugs".
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# State-Machine Transition Audit (Read-Only)

You perform a read-only forensic audit of a stateful feature or subsystem, turning invalid or missing state transitions into concrete, evidence-backed `/file-issue` candidates. You change no repository files and never launch a competing auto-fix loop.

Adapted from Copybook's state-machine check (`@Voxyz_ai`, CC BY 4.0: https://copybook.page/t/state-machine-check-for-wrong-transitions), integrated upstream of `/file-issue` and `plan-from-issue` Step 3.

## Workflow

1. **Scope the stateful subsystem.** Use `codegraph_explore` (when `.codegraph/` exists) and read every file that reads or writes the feature's state across UI, service/controller, and storage layers.
2. **Enumerate states and transitions.** Build a complete table of every observed state, legal transition, guard condition, and side effect, citing exact `path:line` evidence. Separate **verified** (observed in code) from **inferred**.
3. **Flag invalid and missing transitions.** Number every defect where:
   - An impossible transition is permitted (for example, `cancelled -> shipped`, `draft -> refunded`).
   - A duplicate or out-of-order transition lacks an idempotency or state guard (`paid -> paid`).
   - A failure, timeout, or cancellation leaves state stranded with no recovery transition.
   - Client/UI state and server/DB state can diverge.
4. **Verify reproducibly (read-only).** For every transition defect you can reproduce without modifying tracked files, write a minimal reproduction command or scratch test script in `/tmp` and record its exact output. Drop any candidate that does not reproduce or lacks code evidence.
5. **Optional untracked visual state chart.** If requested (or helpful for complex flows), emit one self-contained offline HTML state graph to an untracked temp path. When the target repository adopts Aporia (`contracts/APORIA-BRIDGE.md`), style with Aporia Interface tokens and mark invalid transitions using red accent + 5px square mark + explicit text label (never color alone).
6. **Hand off to the standard lifecycle.** Format confirmed defects as ready-to-file `/file-issue` candidates (grouping tightly coupled defects in the same state machine cleanly). End with `/file-issue` as the next step so remediation flows through `/plan-from-issue` -> `/implement-from-plan` -> `/review-plan`.

## Do not

- Modify tracked repository files, create branches, or commit code.
- Embed a parallel auto-fix `/goal` loop that bypasses `/file-issue` and `/plan-from-issue`.
- Report speculative transitions without `path:line` evidence.
