---
name: address-review
description: >
  Use for /address-review or when fixing findings from a plan review comment
  or local review report for a plan or fast-lane scope note. Takes an optional
  issue reference (#123 or legacy CUR-42), pull request (#N or URL), scope words,
  and finding numbers.
  Blocking findings only unless told otherwise.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - Write
  - Edit
---

# Address a Plan Review

Remediate in a session separate from the reviewer. Verify selected findings and make the smallest fixes. Record outcomes in the local review report, any applicable plan files, and the pull request if one is open.

Follow `PLAN-FORMAT.md` and `WORKFLOW.md` (resolved from `agent-kit/contracts/` or `<plan-root>/`). Invoking this skill authorizes fix commits where Git writes are permitted and, with an open PR, a plain push and reply comment. The Do not list still applies.

The smallest fix that works wins; prefer fixes that delete code. Do not widen scope to findings that were not selected.

## Arguments

All optional. Read them from the prompt, in any order.

| Argument | Forms | Meaning |
| :------- | :---- | :------ |
| Issue | `#123`, `owner/repo#123`, legacy `CUR-739` | Selects the plan or fast-lane scope note (`WORKFLOW.md` section 3) |
| Pull request | `#106`, a PR URL | Selects the pull request |
| Scope | `should-fix`, `nice-to-have`, `all` | Adds those groups to the blocking ones |
| Findings | `fix 2 and 5`, `only 3` | Exactly those numbered findings, whatever their group |

A bare number is ambiguous between issue and pull request: read it as the pull request when a review comment exists on it, otherwise ask.

Default scope: **blocking findings only** — every finding with a `[blocking]` fix, which is the review's *Must fix* group plus any item marked blocking elsewhere. `should-fix` adds the *Should fix* group, `nice-to-have` adds *Nice to have*, `all` adds both. An explicit finding list overrides the scope words.

## Step 0 — Orientation

Do the orientation in `WORKFLOW.md` section 5: the rules file, `README.md`, the testing documentation, the overlay, and the gate. If there is no rules file and no `README.md`, stop and report. The rules file and the overlay's `Review rules` apply to every fix: boundaries, forbidden constructs, configuration matrices, docs updated in the same commit, the gate before every commit.

## Step 1 — Resolve the target

1. **Pull request.** Use the given PR. If the user specifies a local review without a PR, use the local path. Otherwise look for a PR number or URL in the conversation, then use the adapter's "Find the open PR of a branch". Use the local path if the lookup finds no open PR. Stop and report lookup errors. Ask if several PRs match.
2. **Review target.** Use **Review target resolution** in `WORKFLOW.md` section 3 with the given issue, or an issue reference inferred from the conversation or PR body. Otherwise use the PR head branch or current branch. Never invent a key. Verify `Repo-ID:` and `matches_remote` per the shared rules before modifying code. The local path requires a target. With a PR and neither target, report both missing lookups and skip Step 6.
3. **Checkout.** Require a clean working tree. With a PR, require its head branch and verify its head is an ancestor of or equal to `HEAD`. For local remediation, require the target's recorded branch. If the target is a fast-lane note, require its `Branch:` to match the checkout even with a PR. Stop and ask if a check fails. Do not checkout, stash, or switch branches.

## Step 2 — Find the review

- **Local path.** Read the newest report by reviewed revision for the selected target, using its file pattern in `PLAN-FORMAT.md`, whose `branch` and repository match and whose `head` is `HEAD` or an ancestor. The file supplies the finding numbers and verdict.
- **Pull request.** List the PR's comments and reviews (the adapter's "View a PR with comments and reviews"). Address the latest review ending in a `plan-review` marker (`WORKFLOW.md` section 7), else the latest whose body starts with `## Plan review`. Keep its URL and reviewed SHA (from the marker, else the full SHA in its second line). Read the selected target's report at the reviewed short SHA for detail when present. The posted review governs finding numbers and the verdict. Report any mismatch. With no review comment, use the newest matching report from the local path and refer to its findings by text in Step 7. Honor findings closed by earlier replies ending in a `review-response` marker or starting with `## Review response` unless the user names them again.
- If no review is available, ask the user to run `/review-plan` first.

## Step 3 — Select the findings

Select findings in scope (see Arguments). Report unselected findings as **deferred**. Keep the review's finding numbers.

## Step 4 — Verify before touching code

The review described the code at its reviewed head. The branch may have moved. For each selected finding, at current `HEAD`:

- Re-read the cited lines and run the concrete case from the finding.
- The outcome is one of:
  - **confirmed** — still true; go to Step 5.
  - **already fixed** — a later commit closed it; record the commit, no new change.
  - **not reproducible** — the case does not produce the wrong result; record what was run and what happened.
  - **disagreed** — the case holds but the recommended fix is wrong, or the finding conflicts with the plan or the repository's rules; record the reason and the alternative, if any. Do not implement a fix you believe is wrong, and do not agree without checking.
- A finding with two recommended approaches: take the one the review marked as smaller, unless it fails the check above.

## Step 5 — Fix

For each confirmed finding, in the review's order:

1. A bug or a missing test: write the test first and watch it fail for the stated reason, then make it pass. A leftover or a lean finding: make the deletion, then run the tests that cover it.
2. Make the smallest change that works. Touch only what the finding names and what the change forces (callers, tests, docs the repository's rules make part of the change). When fixing a confirmed bug pattern, grep for sibling copies and fix every matching site in scope at once. After two unsuccessful fix attempts on the same finding, run `WORKFLOW.md` section 5's reassessment checkpoint (materially different evidence-backed hypothesis or escalate cleanly). Match local style.
3. Verify the fix preserves the reviewed change's intended behavior. If the fix removes behavior the finding did not ask to remove, discard that attempt and record `disagreed` with the reason and any alternative.
4. Run the targeted check in the required configuration, then the full gate once the last fix is in. Report results and blind spots per `WORKFLOW.md` section 5. Fix failures you introduce and report failures that predate the branch.
5. Commit each finding or inseparable group using local conventions. Name the finding in words, include required attribution, and omit the issue key.

With a PR, push new fix commits on top of the reviewed head once the gate passes. If the plain push is rejected, stop and report. If no finding was confirmed, skip to Step 7.

On the local path, commit locally when permitted. If Git writes are denied, leave the verified edits uncommitted and report the denial and affected files. Proceed to Step 6.

## Step 6 — Update the local review record

Skip when no review target was resolved. Update the selected target's report according to `PLAN-FORMAT.md`. If the review exists only on the PR, save its findings and reviewed head in the local report format first.

In the review file, add a `Status:` line under each addressed finding without rewriting it. Values are `fixed in <short sha>`, `verified in working tree (uncommitted)`, `already fixed in <short sha>`, `not reproducible`, `disagreed — <reason>`, or `deferred`. In `## Addressed`, record the date, head before and after, finding numbers, and verification commands.

With a fast-lane note, stop after updating the report and continue to Step 7. With a full plan, update the applicable plan files below.

- `GAPS.md` (create it if absent, and delete the README `Gaps: none` line when creating it) — add an entry when a finding showed that the plan or the tree differed from what the plan assumed, or when a fix deviates from the stage file. State the gap and its resolution.
- `OPEN-QUESTIONS.md` (create it if absent, and delete the README `Open questions: none` line when creating it) — add or close entries: a `disagreed` finding becomes a question with a recommended answer and a `blocking` or `non-blocking` mark.
- Stage file — update *Definition of done* and the verification evidence only where a fix changed what is true (a test added, a file now touched). Add any newly touched file to the ownership list. Keep the stage brief; do not paste code.
- `README.md` — change a stage's status only if the review changed it.

Keep plan updates out of fix commits.

## Step 7 — Reply on the pull request

Local path: skip to Step 8.

Post one comment per pass (the adapter's "Comment on an issue or PR"). A review posted as a plain review body has no thread to reply in, so the reply is a new comment that links the review it answers. It is **standalone**: a reader with only the repository on the forge understands all of it, and it obeys `WORKFLOW.md` section 6, including the lint before posting.

Sections, in this order:

1. `## Review response` — then, one line each: the review it answers (URL of the comment), the head the review covered (full SHA, linked to its commit page), and the new head after this pass (full SHA, linked), as `<reviewed>..<new head>` with the commit count. If nothing was pushed, say the head is unchanged.
2. One line of outcome: how many findings fixed, already fixed, not reproducible, disagreed, deferred; and whether any blocking finding is still open.
3. A table or list, one row per finding in the review, using the review's numbers and titles: status, and for a fix the commit (short SHA linked to its commit page) and one sentence on what changed with a permalink at the new head. For `not reproducible` the command and its result. For `disagreed` the reason and the alternative offered. For `deferred` the group it belongs to.
4. `Verified at <short sha>:` the commands that pass there, as commands a reader can run. Name anything not run or skipped.
5. A closing line: ready for re-review at the new head, or what blocks it.
6. The marker `<!-- review-response to=<review URL> head=<new full sha> -->`, last.

Do not edit, delete, minimize, or resolve earlier comments or review threads. If the PR has inline review threads from the plan review, answer each in its own thread with a one-line pointer to the commit that handles it (the adapter's "Reply in an inline thread"), and still post the one summary comment.

## Step 8 — Report at the end

Report finding outcomes, commit state, the updated report and any updated plan files, and the reply URL when posted. On the local path, state that push and reply were skipped. After remediation, hand off `/review-plan` at the resulting head to a separate reviewer. If verified edits remain uncommitted, report that a commit is pending before revision-linked re-review.

## Do not

- Fix a finding that was not selected, even a trivial one. List it as deferred.
- Implement a fix you have not verified, or agree with a finding you did not check.
- Change the plan's scope, a dependency version, a lockfile pin, a toolchain pin, CI configuration, or a design model without the finding naming it.
- Amend, rebase, squash, or force-push published commits.
- Merge, close, approve, request changes on, or resolve threads of the PR.
- Change a tracker issue's status or comments.
- Put anything only this machine has into the PR comment or a commit message.
- Post more than one summary comment per pass.
