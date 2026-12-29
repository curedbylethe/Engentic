---
name: engentic-patch
description: >
  Plan and implement a small bounded task in one pass: a forge issue (#123),
  a legacy Linear key (CUR-231), or free text fitting one PR. Records a
  FASTLANE/ scope note, runs the size gate before editing, implements directly,
  verifies, commits, and opens a PR or hands off for independent review.
  Escalates to engentic-plan if scope grows.
  Use for /engentic-patch or small bounded fixes.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Edit
  - Write
  - Bash
  - mcp__linear__*
---

# Engentic Patch

Plan and implement in one invocation for work that fits one PR and one sitting. The size gate comes before the first edit; escalation is a normal successful outcome, not a failure.

The shared contract is `WORKFLOW.md` (plan-root resolution, issue references, plan keys, forge adapter, overlay, verification states, reassessment checkpoints, upstream hygiene, outward actions; resolved from `engentic/contracts/` or `<plan-root>/`). Follow it; do not restate it. Invoking this skill authorizes the branch, push, and pull request.

## Prerequisites

- A repository with a rules file or `README.md`.
- One task: forge issue (`#123`, `owner/repo#123`, URL), legacy Linear key (`CUR-231`), or clear free text.
- No existing full plan directory for the issue (if one exists, stop and use `/engentic-implement` instead).


## Responsibilities

### Step 0 — Orientation and task resolution

Run `WORKFLOW.md` section 5 orientation and identify the task source. For a forge issue or legacy Linear key, run `engentic validate resolve-plan --lane fastlane --issue <ref>`. For free text, derive a short kebab-case slug and run `engentic validate resolve-plan --lane fastlane --slug <slug>`.

Follow `WORKFLOW.md` section 3 to verify repository identity and resolve checkout identity separately if a legacy response omits it. Stop if `matches_remote` is `false` or if an existing note's `Repo-ID` mismatches. If the note exists, read it and resume using it.

For a forge issue, search the open pull requests that reference it (`WORKFLOW.md` section 2); report every match and stop to ask before planning, editing, or branching. Free-text and legacy Linear tasks skip this check.

### Step 1 — Size gate (before any edit)

Inspect symbols, target modules, and recent `git log --oneline -20 -- <files>`. Test against `WORKFLOW.md` section 8 signals; all must hold:

- One area (module, package, service, docs, or build/CI).
- Bounded scope (every touched file named before editing).
- Nothing security-sensitive or irreversible (auth, secrets, permissions, deletions, migrations, deploys).
- No new or changed public contract, flag, endpoint, schema, config key, or documented default.
- No visual/interaction design decision.
- No dependency, manifest, lockfile, or toolchain pin change.
- No layering-rule change.
- Nothing CI cannot run.
- No performance/memory change against declared budgets.
- No version bump, release work, changelog generation, or tag.
- Known verification target and testable acceptance criteria with no open product decision.
- Nothing on the overlay's `Escalate` list.

If any line fails, stop before touching the tree and route to `/engentic-plan <reference>` then `/engentic-implement` (or a narrowed scope for free text). Borderline scope: get go-ahead first. Record any accepted exception with reason in the scope note (two exceptions signals escalation; never bypass a hard stop).

### Step 2 — Prepare the branch and scope note

For a new task or a note without `Branch:`, require a clean working tree. When resuming a note without `Branch:`, allow the resolved note as the only untracked file. Create branch `<prefix>/<short-slug>` with no issue reference (stop if the branch exists on origin). Record `Branch:` when writing the new note or add it to an existing note. When resuming with a recorded `Branch:`, require that branch before editing.

For a new task, write one file at the resolved `FASTLANE/` path. Use the exact match in `engentic-plan` under **Linked research reports** for an issue-backed task. Record each matching slug once in stable order. Omit the line if no report matches.

```md
# <task>
Repo-ID: <40-hex identity>
Repo: <origin URL | none>
Source: <resolver's issue_header for forge issues | Linear key | user request>
Branch: <task branch>
Research: <slug>
Assumed scope: <one paragraph — what changes, where>
Files: <named list>
Acceptance: <checkable statements>
Verification: <commands>
Gate exceptions: <none | line + why>
Lane: engentic-patch
```

### Step 3 — Implement directly

Touch only listed files. Add no unrequested abstractions, options, or configs. Write a small focused test beside non-trivial branches, loops, or parsers. Do not spawn subagents.

### Step 4 — Verify and ship

For consequential choices in the PR description, follow the **Summarize** rule under "Decision log" in `WORKFLOW.md`.

1. Run targeted checks while iterating, then the full gate before the first commit (applying `WORKFLOW.md` section 5 reassessment checkpoint after two unsuccessful attempts). Report verification states and blind spots per `WORKFLOW.md` section 5.
2. Stage only scoped source changes. Commit per meaningful change using `git log --oneline -50` conventions (no issue key).
3. If `engentic-engineer` requested a verified-commit handoff, return the scope note and verified `HEAD` before pushing or opening a PR. The orchestrator completes the remaining steps after independent review clears blocking findings.
4. Settle open review findings per `WORKFLOW.md` section 5, item 9. Push and open the PR with Goal, What changed, Verification, Acceptance criteria, Follow-ups, and `Closes #N` (`Refs #N` per item 9) for a forge issue of this repository only. When linked research explains the direction, state its consequence in one sentence. Omit report names, slugs, and paths. Lint body with `engentic validate lint-upstream`.
5. Update legacy Linear status (**In Progress** / **In Review**) or overlay labels if defined.
6. After the pull request opens, follow [Offer an engineering record after opening a pull request](WORKFLOW.md#offer-an-engineering-record-after-opening-a-pull-request) only if the user asked for a fast-lane record.

### Step 5 — Escalate when the task grows

Stop at the first sign of scope growth or a hard stop (unlisted file, security/permission/secret/migration/contract change, design call, un-runnable CI path, or materially better alternative needing a decision).

1. Leave the tree legible (commit completed green coherent work, else report unstaged diff).
2. Append `## Escalated <date>` to the scope note with trigger, evidence, completed/remaining work, and `Reason: scope-growth` for bounded growth without a hard stop or trade-off requiring approval under WORKFLOW.md section 8; otherwise `Reason: hard-stop`.
3. When invoked by `engentic-engineer`, `Reason: scope-growth` may proceed directly to `engentic-plan` with the scope note and green branch; `Reason: hard-stop` always stops and asks.

## Outputs

- `FASTLANE/` scope note (with `Branch:`, optional `## Escalated` block).
- Green commits on `<prefix>/<short-slug>` and the PR URL or verified-commit handoff. For escalation, return the escalation summary. Record non-trivial trade-offs in the decision log.

## Completion criteria

- Scope note existed and gate held before edits.
- Verification gate passed at final `HEAD` and a clean PR opened or the verified commit handed back to the orchestrator. Scope growth can complete with a clean escalation.
- Decisions logged per `WORKFLOW.md` section 3 when applicable.

## Do not

- Merge, watch CI, or answer review comments (use `/engentic-remediate`).
- Widen the scope note to absorb growth, write a plan directory, or spawn subagents.
- Hand-edit generated changelogs, bump versions, cut tags, or edit lockfiles.
- Close issues, set Linear issues to Done, or leak local paths/plan IDs upstream.
