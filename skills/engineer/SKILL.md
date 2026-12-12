---
name: engineer
description: >
  Run the whole engineering lifecycle from one request: intake, routing,
  conditional research, planning, implementation, and optional review. Use for
  /engineer, "Engineer #123", or "Engineer <feature description>". Not for
  single-phase requests such as "only plan", "just research", or "review this
  PR".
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

# Engineer

Stateless orchestrator. `WORKFLOW.md`, `PLAN-FORMAT.md`, and
`SOURCE-RESEARCH.md` in `engentic/contracts/` are authoritative for
orientation, plan resolution, hard stops, and outward actions. This skill only
sequences existing skills.

**Step 0 — Resume.** Run orientation (`WORKFLOW.md` §5) and read what exists:
`resolve-plan` (`plan`, `fastlane`, `research`, `--branch`),
`check-plan --repo-root .`, `BRANCH`, `DEPENDENCIES.md`, `HANDOFF.md`,
`engentic decide list`, `OPEN-QUESTIONS.md`, `REVIEW-*.md`, `git status`, `git log`.
Resume at the matching phase; commits are not stage boundaries. Confirm
plan `Repo-ID` matches the resolver and `matches_remote` is not false. Never silently
overwrite a plan, rebase a diverged branch, or reset a dirty tree.

**Step 1 — Triage and reuse.** Judge the five signals in `WORKFLOW.md` §8. If
existing code, configuration, or another solution meets the goal without new
code, apply the trade-off gate before adopting an external solution, then stop
with `No change needed / Existing solution available`. If low on every signal
with one writer, route to `/quick-task` and carry its escalation:
`Reason: scope-growth` promotes directly to planning, `Reason: hard-stop`
always stops and asks.

**Step 2 — Research and trade-offs.** Trigger `/research-feature` only on
external uncertainty, unfamiliar mechanisms, or a build-versus-reuse choice;
reuse `RESEARCH/` and `issue-<N>/RESEARCH.md` first. A report saves by default
when it ends in a recommendation or issue candidates. Apply the Consequential
Trade-Off Approval Gate in `WORKFLOW.md` §8 before planning or implementing,
log approved choices and rejected alternatives (`engentic decide add`), and do
not reopen them without material new evidence.

**Step 3 — Issue, plan, implement.** For free text, search open issues, then
file one tracking issue with `/file-issue` only when no duplicate exists and
the overlay allows it; bundle the confirmation into an active trade-off
checkpoint. Run `/plan-from-issue`, then `check-plan <plan-dir> --repo-root .`.
With zero blocking open questions and zero unapproved trade-offs, continue
automatically to `/implement-from-plan`. Replan per the reassessment checkpoint
in `WORKFLOW.md` §5.7.

**Step 4 — Review.** With fresh-context subagent isolation, run local
`/review-plan` at green `HEAD` before the PR and cap `/address-review` at two
rounds on blocking findings only. Stop on zero blocking findings or on
repeated-failure evidence, not on a flat raw count. Without isolation, open the
PR and hand off separate review.

**Cross-harness.** Run in build mode, never harness Plan Mode. Load skills
through the native skill tool when available, else read the installed
`SKILL.md`. Use clean-context subagents (`fork_turns: "none"` in Codex).
Re-read on-disk artifacts and Git state at every phase transition.

**Report**, after logging decisions (`WORKFLOW.md` §3), exactly one outcome:
`No change needed / Existing solution available`, `Implementation complete (local, no PR)`, `PR opened — independent
review passed`, `PR opened — awaiting separate review`, or `Blocked /
Escalated`; include verification evidence, commits or PR URL, and follow-ups.
