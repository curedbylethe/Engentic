---
name: engentic-eval
description: >
  Dry-run meta-evaluation of Engentic skills and rules using ONLY
  user-approved offline-sanitized session digests, git reverts, and
  evals/impossible.md. Proposes keep/modify/add/remove diffs and fresh-session
  regression fixtures; never reads raw session logs or auto-edits skills. Use
  for /engentic-eval, backtesting skills, or auditing stale rules.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Engentic Eval

Evaluate Engentic skills and rules against verified historical friction and `evals/impossible.md`, producing strictly dry-run proposals that require fresh-session fixture validation (`evals/runner.py`) before any skill file changes.

Adapted from Copybook's skill backtest, session mod-ideas, and `IMPOSSIBLE.md` tips (`@Voxyz_ai`, CC BY 4.0: https://copybook.page/t/backtest-a-skill-against-your-past-sessions, https://copybook.page/t/mod-ideas-from-your-last-20-sessions, https://copybook.page/t/keep-an-impossible-md-of-failed-agent-tasks).

## Prerequisites

- Mandatory privacy gate:
  1. Never read raw local session transcripts (`~/.claude/projects/*.jsonl`, `~/.codex/*.sqlite`, `~/.codex/history.jsonl`, OpenCode logs) inside a hosted-model turn.
  2. Require offline extraction via `engentic session extract <logs...> -o evals/staging/<name>.json` (structural counts by default; `--include-excerpts` only when explicitly requested).
  3. Run `engentic session check-approval evals/staging/<name>.json` BEFORE reading the digest.
  4. Stop immediately on any missing, unapproved, revoked, or stale manifest status without printing or reading digest contents.
- Target skill/rule files, recent revert subjects, and `evals/impossible.md`.

## Responsibilities

1. **Collect approved evidence:** Read target skill/rule file, approved digest, `git log --since=30.days --format=%s | grep '^Revert "'`, and `evals/impossible.md`.
2. **Require recurrence (`>= 2` sessions):** Use anonymous per-session fields (`skill_invocations.<skill>.sessions`, `recurring_skills`, `recurring_tool_errors`, `session_id`) to avoid rewriting rules over single-session anomalies.
3. **Classify recommendations (dry-run only):** `keep` (prevents observed failures), `modify` (causes repeated friction/ambiguity; minimal proposed diff), `add` (repeated manual intervention or revert; prefer deterministic check over prose), `remove` (stale/contradictory/unused overhead).
4. **Define fresh-session validation:** Specify a fixture check under `evals/fixtures/` for every proposed `modify` or `add` so `evals/runner.py` can compare repeated runs against `evals/baselines/baseline-v0.md`.
5. **Stop before editing:** Present the dry-run report and wait for explicit confirmation.

## Outputs

- Dry-run evaluation report with recurrence counts, `keep`/`modify`/`add`/`remove` recommendations, minimal proposed diffs, and proposed fresh-session fixture checks.

## Completion criteria

- `check-approval` passed (exit 0) before any digest was read.
- Every proposed `modify` or `add` cites `>= 2` sessions (or recorded revert/`impossible.md` evidence) and names a validation fixture.
- Zero skill, rule, or global config files were edited.

## Do not

- Read raw local session logs in a hosted-model turn.
- Treat passing redaction unit tests as proof that a digest contains zero sensitive context.
- Auto-modify skills, rules, or global harness configs.
- Present historical anecdotes as proof without fresh-session validation.
