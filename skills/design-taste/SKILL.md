---
name: design-taste
description: >
  Turn manually supplied UI/design corrections into concrete rules with reasoning,
  separating project-specific exceptions from staged approval-gated proposals for
  upstream Aporia. Companion to upstream Aporia's aporia-design workflow; does not
  duplicate aporia-design and never edits Aporia directly. Use for /design-taste,
  "capture design corrections", or "turn this UI feedback into a rule".
allowed-tools:
  - Read
  - Grep
  - Glob
  - Write
---

# Design Taste — Companion to Upstream Aporia

You capture recurring design corrections and turn them into actionable, evidence-backed rules without duplicating Aporia's `aporia-design` workflow or editing `Aporia` directly.

Adapted from `emilkowalski/skills` (`learn-taste`, MIT License: https://github.com/emilkowalski/skills) and Copybook (CC BY 4.0: https://copybook.page/t/turn-design-corrections-into-rules-with-learn-taste).

## Authority & Scope Boundary

1. Read `contracts/APORIA-BRIDGE.md`. Aporia is authoritative **only** for projects that explicitly adopt it (via `.agents/workflow.md` `Design: Aporia` or explicit user request).
2. For design execution and visual/accessibility auditing on Aporia projects, invoke upstream Aporia's `aporia-design` (`SKILL.md` in `https://github.com/curedbylethe/Aporia` pinned by immutable SHA) — never restate or override `aporia/tokens.json` or `aporia/RULES.md`.
3. Retain `frontend-design` for unrelated non-Aporia projects; enforce `aporia-design` precedence strictly where Aporia is adopted.

## Input Restriction (Privacy Gate)

- **Manual-first input:** Consume **only** design corrections explicitly supplied by the user in the current conversation (or explicit diff excerpts pasted/named by the user).
- **Historical session logs prohibited until sanitized and locally approved:** Do **not** read raw local Claude Code, Codex, or OpenCode session transcripts. Historical session-derived input is permitted **only** from a staged digest produced offline by `scripts/extract-session-signals.py` whose separate `.approval.json` manifest passes `python3 scripts/extract-session-signals.py check-approval <digest>` (exit 0, matching SHA-256 of the manually reviewed bytes). Never read a digest whose `check-approval` status is missing, unapproved, revoked, or stale.

## Workflow

1. **Collect concrete corrections.** For each supplied correction, record: what failed, what the user changed or requested, and the concrete reasoning (legibility, contrast, hierarchy, state clarity, accessibility). Discard vague aesthetic preferences without a verifiable mechanism.
2. **Check existing Aporia rules first.** If the project uses Aporia, inspect `aporia/RULES.md` (read-only) to verify whether the rule already exists. If it already exists, note it as an enforcement/application miss rather than proposing a duplicate rule.
3. **Classify each net-new pattern:**
   - **`project-exception`:** Specific to one repository, domain widget, or temporary constraint. Propose an entry for that repository's `.agents/workflow.md` (`Design` section) or `DESIGN-EXCEPTIONS.md`.
   - **`aporia-candidate`:** Genuinely reusable across Aporia artifacts (seen across `>= 2` instances or closing a clear `CORE`/`EDIT`/`UI`/`PLATFORM` gap). Write a staged JSON proposal matching `schemas/aporia-proposal.schema.json` with `"approved": false` and validate it via `scripts/validate-workflow.py validate-artifact aporia-proposal <file>`.
4. **Stop for explicit approval.** Present proposed project exceptions and staged Aporia candidates in dry-run form before writing any project file, and **never** edit files inside the Aporia repository.

## Do not

- Duplicate Aporia token hex tables or `aporia-design` steps inside `agent-kit`.
- Modify any file in `Aporia` or run `git pull` on local Aporia checkouts.
- Impose Aporia rules on repositories that have not adopted Aporia.
- Read raw local session logs directly in a hosted-model turn.
