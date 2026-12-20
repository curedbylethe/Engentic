---
name: engentic-curate
description: >
  Turn manually supplied UI/design corrections into concrete rules with
  reasoning, separating project-specific exceptions from staged approval-gated
  proposals for upstream Aporia. Companion to upstream Aporia's aporia-design;
  never edits Aporia directly. Use for /engentic-curate or capturing UI design
  corrections as rules.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Write
---

# Engentic Curate

Capture recurring design corrections and turn them into actionable, evidence-backed rules without duplicating Aporia's `aporia-design` workflow or editing `Aporia` directly.

Adapted from `emilkowalski/skills` (`learn-taste`, MIT License: https://github.com/emilkowalski/skills) and Copybook (CC BY 4.0: https://copybook.page/t/turn-design-corrections-into-rules-with-learn-taste).

## Prerequisites

- Design corrections supplied explicitly in the current conversation (or explicit diff excerpts pasted/named by the user), OR a staged digest produced offline by `engentic session extract` whose `.approval.json` manifest passes `engentic session check-approval <digest>` (exit 0, matching SHA-256).
- Read `contracts/APORIA-BRIDGE.md`. Aporia is authoritative only for repositories that explicitly adopt it (`Design: Aporia` or explicit user request). Retain `frontend-design` for non-Aporia projects.

## Responsibilities

1. **Collect concrete corrections.** Record what failed, what changed/was requested, and the concrete reasoning (legibility, contrast, hierarchy, state clarity, accessibility). Discard vague preferences without a verifiable mechanism.
2. **Check existing Aporia rules first.** For Aporia projects, inspect `aporia/RULES.md` (read-only) to avoid proposing duplicates; record existing rules as enforcement misses instead.
3. **Classify net-new patterns:**
   - **`project-exception`:** Specific to one repository, domain widget, or temporary constraint. Propose an entry for `.agents/workflow.md` (`Design`) or `DESIGN-EXCEPTIONS.md`.
   - **`aporia-candidate`:** Reusable across Aporia artifacts (`>= 2` instances or closing a `CORE`/`EDIT`/`UI`/`PLATFORM` gap). Write a staged JSON proposal matching `schemas/aporia-proposal.schema.json` with `"approved": false` and validate via `engentic validate validate-artifact aporia-proposal <file>`.
4. **Stop for explicit approval.** Present proposed project exceptions and staged Aporia candidates in dry-run form before writing any project file.

## Outputs

- Dry-run classification report of project exceptions vs enforcement misses vs staged `aporia-proposal` JSON files (validated with `engentic validate validate-artifact aporia-proposal`).

## Completion criteria

- Input satisfied the privacy gate (manual or `check-approval` exit 0).
- Every staged Aporia proposal has `"approved": false` and passed schema validation.
- No project or upstream Aporia file was modified without explicit approval.

## Do not

- Duplicate Aporia token hex tables or `aporia-design` steps inside Engentic.
- Modify any file in `Aporia` or run `git pull` on local Aporia checkouts.
- Impose Aporia rules on repositories that have not adopted Aporia.
- Read raw local session logs directly in a hosted-model turn or read digests failing `check-approval`.
