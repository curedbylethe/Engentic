---
name: engentic-remediate
description: >
  Verify and fix findings from an engentic-review report or PR review comment
  for a plan or fast-lane scope note, keeping changes minimal and recording
  outcomes. Blocking findings only unless told otherwise. Use for
  /engentic-remediate or when addressing review findings.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - Write
  - Edit
---

# Engentic Remediate

Remediate in a session separate from the reviewer. Verify selected findings and make the smallest fixes. Record outcomes in the local review report, any applicable plan files, and the pull request if one is open.

Follow `PLAN-FORMAT.md` and `WORKFLOW.md` (resolved from `engentic/contracts/` or `<plan-root>/`). Invoking this skill authorizes fix commits where Git writes are permitted and, with an open PR, a plain push and reply comment. The smallest fix that works wins; prefer fixes that delete code.

## Prerequisites

- A repository with a rules file or `README.md`.
- An existing review report (`REVIEW-<head-sha>.md` or `<note-stem>.REVIEW-<head-sha>.md`) or PR comment from `engentic-review`. If none exists, ask the user to run `/engentic-review` first.
- Clean working tree on the matching head branch (`HEAD` equals or descends from the PR head when a PR exists; target's recorded `Branch:` matches for local remediation and fast-lane notes). Stop if `Repo-ID` mismatches or `matches_remote` is `false`.
- Optional arguments: issue reference (`#123`, `owner/repo#123`, legacy `CUR-739`), PR (`#N` or URL), scope (`should-fix`, `nice-to-have`, `all`; default: blocking findings only), or explicit finding numbers (`fix 2 and 5`, `only 3`).

## Responsibilities

### Step 0 — Orientation and target resolution

Run `WORKFLOW.md` section 5 orientation. Resolve PR (explicit, conversation, or adapter lookup) and review target via **Review target resolution** in `WORKFLOW.md` section 3. Verify `Repo-ID:` and `matches_remote`. With a PR and no plan/note target, report both missing lookups and skip Step 4.

### Step 1 — Find the review and select findings

- **Local path:** Read the newest report by reviewed revision matching `branch`, repository, and ancestor/equal `head`.
- **Pull request:** List PR comments/reviews; select the latest ending in `<!-- plan-review ... -->`, else starting with `## Plan review`. Honor earlier `review-response` closures unless re-named. If a local report also exists, read both, match findings by content, and take outcomes from the report's `Status:` lines.
- Select open findings in scope (`WORKFLOW.md` section 5, item 9), or those the maintainer names. Mark other open findings without a `Status:` line plain `deferred`. Keep recorded outcomes and finding numbers.

### Step 2 — Verify before touching code

At current `HEAD`, re-read cited lines and run each finding's concrete case. Classify each as `confirmed`, `already fixed`, `not reproducible`, or `disagreed` (with reason and alternative). Never implement an unverified fix. If a confirmed finding shows that a completed stage's verification no longer holds, reopen the stage immediately as directed by the "Stage statuses" section of `PLAN-FORMAT.md`.

### Step 3 — Fix

For each confirmed finding in order:
1. Bug/missing test: write failing test first, then make it pass. Leftover/lean: delete and run covering tests.
2. Make the smallest fix; grep sibling copies and fix matching sites in scope together. After two unsuccessful attempts, apply `WORKFLOW.md` section 5's reassessment checkpoint.
3. Verify intended behavior survives; if a fix drops intended behavior, discard it and record `disagreed`.
4. Run targeted checks, then the full gate once after the last fix. Report states and blind spots per `WORKFLOW.md` section 5.
5. Commit each finding or inseparable group using local conventions (no issue key). With a PR, push plainly once the gate passes.

### Step 4 — Update local review record

Skip when no review target was resolved. Update the selected target's report according to `PLAN-FORMAT.md`: add a `Status:` line under each addressed finding (`fixed in <short sha>`, `verified in working tree (uncommitted)`, `already fixed in <short sha>`, `not reproducible`, `disagreed — <reason>`, or a `deferred` form from `WORKFLOW.md` section 5, item 9) and append `## Addressed` (date, head before/after, finding numbers, verification commands). Leave the review front matter unchanged.

With a fast-lane note, stop after updating the report and proceed to PR reply. With a full plan, update `GAPS.md`, `OPEN-QUESTIONS.md` (delete matching README `none` line when creating either), or the stage file only where fixes changed what is true. Restore a reopened stage's completion only when the stage passes the verification required by the plan format. Keep plan updates out of fix commits.

### Step 5 — Reply on the pull request

Skip when no PR is open. If the review was posted there, post one standalone comment (`## Review response`, linked review/head SHAs, outcome counts, table of the posted findings with commit permalinks, `Verified at <short sha>:`, closing line, ending with `<!-- review-response to=<review URL> head=<new full sha> -->`) after linting with `engentic validate lint-upstream`. Reply inline only where inline threads exist. If it was only local, post no reply.

In both cases, correct and lint review claims in the current PR description that are no longer true, such as "no blockers" or a fixed finding listed as open. Keep all other text and add no private details. If you may not edit it, give the maintainer the corrected text.

## Outputs

- Minimal green fix commit(s), pushed when a PR is open.
- Updated local review report (`Status:` and `## Addressed`) and applicable plan files.
- One standalone `## Review response` PR comment when replying on a PR.
- Final report: finding outcomes, commit state, updated report/plan files, reply URL (or why skipped), and handoff to `/engentic-review` at the new head.

## Completion criteria

- Every selected finding was verified before editing and given an explicit status.
- Full verification gate passed after the final fix.
- Local review record matches actual commits and PR comment (when posted) passes `lint-upstream`.

## Do not

- Fix unselected findings or expand scope to unrelated files, pins, CI config, or design models.
- Amend, rebase, squash, or force-push published commits.
- Merge, close, approve, request changes on, or resolve threads of the PR.
- Change tracker issue status/comments or leak local paths/plan IDs upstream.
- Post more than one summary comment per pass.
