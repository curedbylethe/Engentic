---
name: engentic-engineer
description: >
  Orchestrate the complete Engentic lifecycle: intake, triage, conditional
  research, planning, implementation, independent review, remediation, and PR.
  Use for /engentic-engineer, "Engineer #123", or "Engineer <task>". Not for
  single-phase requests.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Edit
  - Write
  - Bash
  - mcp__linear__*
  - mcp__open-design__*
---

# Engentic Engineer

Stateless orchestrator composing `engentic-<verb>` skills. `WORKFLOW.md` (§), `PLAN-FORMAT.md`, and `SOURCE-RESEARCH.md` (`engentic/contracts/`) govern orientation, resolution, stops, decisions, and outward actions.

## Prerequisites

- Task, forge issue (`#123`, `owner/repo#123`, URL), or Linear key in a repo with rules or `README.md`, else stop.
- Run in build mode, never harness Plan Mode; load skills natively, else read `SKILL.md`.
- Stop if `Repo-ID` mismatches `identity.repo_id` or `matches_remote` is `false`.

## Responsibilities

- **Resume:** Orient (§5); run `engentic status` first, with `--issue`/`--slug` when known. If the CLI lacks `status`, fall back to `resolve-plan` (both lanes, §3), `check-plan --repo-root .`, `BRANCH`, `REVIEW-*.md`, `git status`. Check `engentic decide list`, `git log`, needed files (`DEPENDENCIES.md`, `HANDOFF.md`, `OPEN-QUESTIONS.md`, plan/note, review). Status is recorded evidence, not proof of passing checks or independent review. Resume at the matching phase, or triage if no task matches; commits are not stage boundaries.
- **Triage:** Judge the five signals (§8). Existing code/config meets goal: apply trade-off gate, stop with `No change needed / Existing solution available`. Unknown defect cause: `engentic-debug` first. Low on all signals, one writer: delegate to `engentic-patch`. Request a verified-commit handoff if fresh-context isolation is available. `Reason: scope-growth` promotes to `engentic-plan`; `Reason: hard-stop` stops and asks.
- **Research:** Run `engentic-research` only for external uncertainty, unfamiliar mechanisms, or build-versus-reuse; reuse `RESEARCH/`, `RESEARCH.md` first. Apply trade-off gate (§8); log via `engentic decide add`.
- **Issue, plan, implement:** For free text, search open issues; run `engentic-issue` if unfiled and overlay permits. Run `engentic-plan`, then `check-plan <plan-dir> --repo-root .`. When no required confirmation blocks work, continue automatically to `engentic-implement`.
- **Review:** Before a PR, run `engentic status` (same selector/fallback), read its review; handle missing/outdated review or blocking findings under this policy: with fresh-context isolation (`fork_turns: "none"` in Codex), run planned/fast-lane `engentic-review` at green `HEAD`, cap `engentic-remediate` at two rounds on blocking findings only, complete the PR steps once blocking findings clear on fast-lane handoffs, stop if blockers remain after two rounds or failures repeat; without isolation, hand the open PR to a separate reviewer.

## Outputs

- Plan or `FASTLANE/` artifacts, decisions, verified commits, optional review, PR URL, one outcome: `No change needed / Existing solution available`, `Implementation complete (local, no PR)`, `PR opened — independent review passed`, `PR opened — awaiting separate review`, or `Blocked / Escalated`.

## Completion criteria

- Verification evidence, commits/PR URL, decisions, and follow-ups match §5.
- Artifacts and Git state re-read at each transition.

## Do not

- Duplicate or bypass `engentic-plan`, `engentic-implement`, or `engentic-review` guarantees.
- Overwrite plans, rebase diverged branches, or silently reset dirty trees.
- Merge, deploy, force-push, publish, or edit global configs.
