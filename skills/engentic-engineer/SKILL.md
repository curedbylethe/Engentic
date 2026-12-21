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

Thin stateless orchestrator. `WORKFLOW.md`, `PLAN-FORMAT.md`, and
`SOURCE-RESEARCH.md` in `engentic/contracts/` govern orientation, resolution,
hard stops, decisions, and outward actions. Composes canonical `engentic-<verb>`
skills without duplicating their rules.

## Prerequisites

- Task, forge issue (`#123`, `owner/repo#123`, URL), or legacy Linear key in a repo with rules or `README.md`.
- Run in build mode, never harness Plan Mode. Load skills via the native skill tool, else read installed `SKILL.md`.
- Stop if no rules file and no `README.md`, if `Repo-ID` mismatches `identity.repo_id`, or if `matches_remote` is `false`.

## Responsibilities

- **Resume:** Orient (`WORKFLOW.md` §5) and inspect `resolve-plan` (`plan`, `fastlane`, `research`, `--branch`), `check-plan --repo-root .`, `BRANCH`, `DEPENDENCIES.md`, `HANDOFF.md`, `engentic decide list`, `OPEN-QUESTIONS.md`, `REVIEW-*.md`, `git status`, `git log`. Resume at the matching phase; commits are not stage boundaries.
- **Triage:** Judge the five signals (`WORKFLOW.md` §8). If existing code/config meets the goal, apply the trade-off gate and stop with `No change needed / Existing solution available`. For defects with unknown root cause, run `engentic-debug` first. If low on every signal with one writer, delegate to `engentic-patch`. Request a verified-commit handoff if fresh-context isolation is available. `Reason: scope-growth` promotes to `engentic-plan`; `Reason: hard-stop` stops and asks.
- **Research:** Run `engentic-research` only for external uncertainty, unfamiliar mechanisms, or build-versus-reuse choices; reuse `RESEARCH/` and `RESEARCH.md` first. Apply the Consequential Trade-Off Approval Gate (`WORKFLOW.md` §8) and log choices via `engentic decide add`.
- **Issue, plan, implement:** For free text, search open issues, then run `engentic-issue` when no duplicate exists and the overlay permits. Run `engentic-plan`, then `check-plan <plan-dir> --repo-root .`. When no required confirmation blocks work, continue automatically to `engentic-implement`.
- **Review:** With fresh-context isolation (`fork_turns: "none"` in Codex), run `engentic-review` in planned/fast-lane mode at green `HEAD` before the PR. Cap `engentic-remediate` at two rounds on blocking findings only. For a fast-lane handoff, complete the PR steps once blocking findings clear. Stop if blockers remain after two rounds or failures repeat. Without isolation, hand the open PR to a separate reviewer.

## Outputs

- Plan or `FASTLANE/` artifacts, decision log entries, verified commits, optional review report, PR URL, and one outcome: `No change needed / Existing solution available`, `Implementation complete (local, no PR)`, `PR opened — independent review passed`, `PR opened — awaiting separate review`, or `Blocked / Escalated`.

## Completion criteria

- Verification evidence, commits or PR URL, logged decisions, and follow-ups match `WORKFLOW.md` §5.
- On-disk artifacts and Git state were re-read at each phase transition.

## Do not

- Duplicate or bypass `engentic-plan`, `engentic-implement`, or `engentic-review` guarantees.
- Overwrite plans, rebase diverged branches, or reset dirty trees silently.
- Merge, deploy, force-push, publish releases, or edit global configs.
