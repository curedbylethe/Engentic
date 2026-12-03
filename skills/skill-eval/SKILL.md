---
name: skill-eval
description: >
  Dry-run meta-evaluation of agent-kit skills and rules using ONLY user-approved
  offline-sanitised session digests, git reverts, and evals/impossible.md.
  Proposes keep/modify/add/remove diffs and fresh-session regression fixtures;
  never reads raw local session logs in hosted-model turns and never auto-edits
  skills. Use for /skill-eval, "backtest this skill", or "audit stale rules".
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Local Skill Backtesting & Stale-Rule Audit

You evaluate `agent-kit` skills and rules against verified historical friction and `evals/impossible.md`, outputting strictly dry-run proposals that must be validated on fresh-session fixtures (`evals/runner.py`) before any skill file changes.

Adapted from Copybook's skill backtest, session mod-ideas, and `IMPOSSIBLE.md` tips (`@Voxyz_ai`, CC BY 4.0: https://copybook.page/t/backtest-a-skill-against-your-past-sessions, https://copybook.page/t/mod-ideas-from-your-last-20-sessions, https://copybook.page/t/keep-an-impossible-md-of-failed-agent-tasks).

## Mandatory Privacy Gate

1. **Never read raw local session transcripts** (`~/.claude/projects/*.jsonl`, `~/.codex/*.sqlite`, `~/.codex/history.jsonl`, OpenCode logs) directly inside a remotely hosted model turn.
2. **Offline extraction first (structural stats by default):** Require the user to run `scripts/extract-session-signals.py extract <logs...> -o evals/staging/<name>.json` offline. Default output contains bounded structural counts only (no natural-language excerpts or raw error summaries); excerpts require explicit `--include-excerpts`.
3. **Verify separate approval manifest BEFORE reading the digest:** Run `python3 scripts/extract-session-signals.py check-approval evals/staging/<name>.json` first. This verifies the separate `<name>.json.approval.json` manifest against the exact SHA-256 of the reviewed bytes without printing digest contents.
4. **Stop on any unapproved, missing, revoked, or stale status:** Passing automated redaction tests is **not** a disclosure guarantee. If `check-approval` exits non-zero, **do not read the digest**; stop and ask the user to manually inspect it and run `python3 scripts/extract-session-signals.py approve evals/staging/<name>.json` (or use an offline local model).

## Workflow

1. **Collect approved evidence:** Read the target skill or rule file, the user-approved sanitized digest, recent `git log --since=30.days --format=%s | grep '^Revert "'` subjects, and `evals/impossible.md`.
2. **Require recurrence (`>= 2` sessions):** Use the anonymous per-session attribution (`skill_invocations.<skill>.sessions`, `recurring_skills`, `recurring_tool_errors`, and `session_id` fields emitted by `scripts/extract-session-signals.py`) to separate stable multi-session recurrence from repeated mentions inside a single session. Never propose rewriting a rule over a single-session anomaly.
3. **Classify recommendations (dry-run only):**
   - `keep` — rule actively prevents observed failures.
   - `modify` — rule causes repeated friction, skipped steps, or ambiguity (include minimal proposed diff).
   - `add` — repeated manual intervention or revert pattern not yet covered (prefer a deterministic script/linter over prose where possible).
   - `remove` — stale, contradictory, or unused instruction adding context overhead without value.
4. **Require fresh-session validation:** For every proposed `modify` or `add`, define a fresh-session fixture check under `evals/fixtures/` so `evals/runner.py` can compare repeated runs against `evals/baselines/baseline-v0.md` (recording variability and any regressions).
5. **Stop before editing:** Present the dry-run report and wait for explicit user confirmation.

## Do not

- Read raw local session logs in a hosted-model turn.
- Treat passing redaction unit tests as proof that a digest contains zero sensitive context.
- Auto-modify skills, rules, or global harness configs.
- Present historical anecdotes as proof without fresh-session validation.
