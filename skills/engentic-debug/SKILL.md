---
name: engentic-debug
description: >
  Systematically investigate defects, test failures, regressions, and
  unexpected behavior using deterministic reproduction, falsifiable
  hypotheses, root-cause tracing, and sibling-copy sweeps. Read-only by
  default; hands off fixes to engentic-patch, engentic-plan, or engentic-issue.
  Use for /engentic-debug or defect root-cause investigation.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Engentic Debug

Systematically isolate the root cause of a defect before proposing or applying a fix. Read-only by default: change no repository code unless the user explicitly invokes a fix lane after diagnosis.

Follow `WORKFLOW.md` (orientation, verification states, section 5.7 reassessment checkpoint, upstream hygiene).

## Prerequisites

- An observed symptom, failing command/test, error message, or unexpected behavior.
- A repository checkout (with rules file or `README.md` per `WORKFLOW.md` section 5). Stop if required inputs are too ambiguous to reproduce or inspect and ask for one concrete example.

## Responsibilities

1. **Orient and scope:** Run `WORKFLOW.md` section 5 orientation and check `engentic decide list` for constraints or prior rejected fixes.
2. **Reproduce deterministically:** Capture the exact command, inputs, environment, revision (`git rev-parse HEAD`), working-tree state, and minimal failing output. If unreproducible, classify as `unverifiable` or intermittent and list missing conditions.
3. **Trace and form falsifiable hypotheses:** Read the failing code path, callers, and recent changes (`git log -n 10 -- <paths>`). List hypotheses ranked by likelihood, each with a discriminating read-only check or isolated `/tmp` probe.
4. **Apply reassessment checkpoint (`WORKFLOW.md` section 5.7):** After two failed hypotheses or fix attempts on the same symptom, pause before trying a third. Summarize tried hypotheses and failed checks; continue only with a materially different evidence-backed hypothesis or escalate cleanly.
5. **Sweep sibling copies:** Once the root-cause pattern is confirmed, search the repository for every sibling site sharing the same defect pattern and cite each `path:line`.
6. **Recommend next lane:** Hand off to:
   - `engentic-patch` for a bounded, low-risk fix with known files;
   - `engentic-plan` (and optionally `engentic-issue` first) for coupled, contract, security, or multi-stage fixes;
   - `engentic-issue` when tracking without immediate implementation.

## Outputs

- Structured investigation summary containing: symptom, deterministic reproducer (or missing conditions), reviewed revision and verification state, root cause with `path:line` evidence (distinguishing `verified` vs `inferred`), ruled-out hypotheses, sibling sites found, smallest recommended fix, and recommended next skill.

## Completion criteria

- Defect is either reproduced with exact command/output and traced to a verified root-cause mechanism (plus sibling-copy check), or explicitly reported as unreproducible with tested hypotheses and missing evidence.
- Tracked repository files remain unchanged.

## Do not

- Modify tracked repository files, create branches, commit, or push during investigation.
- Guess at root causes or patch symptoms without confirming the underlying mechanism.
- Repeat a failed hypothesis without new discriminating evidence.
- Run destructive commands or untrusted scripts outside isolated scratch space.
