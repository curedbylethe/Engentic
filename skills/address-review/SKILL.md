---
name: address-review
description: >
  Address the findings of a plan review (the comment /review-plan posts on a
  pull request, and its REVIEW-<head-sha>.md): verify each selected finding on
  the current branch, fix it with the smallest change, commit and push to the
  PR branch, record the outcome in the local plan files, and reply on the pull
  request with a standalone comment. Takes an optional issue reference (#123
  or legacy CUR-42), pull request (#N or URL), scope words, and finding
  numbers; infers the rest. Blocking findings only unless told otherwise. Use
  for /address-review, or to fix or respond to a review.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - Write
  - Edit
---

# Address a Plan Review

Remediate in a session separate from the reviewer. The review says what is wrong at one commit. You check each point, fix what is true, say plainly what you will not fix and why, and leave a record in two places: the local plan files and the pull request.

The shared contract is `WORKFLOW.md` (plan-root resolution, issue references, plan keys, the forge adapter, the overlay, reassessment checkpoints, passing-check blind spots, upstream hygiene, markers, outward actions; resolved from `agent-kit/contracts/` or `<plan-root>/`). Follow it; do not restate it. Invoking this skill authorizes the commits, the push and the reply comment; it does not authorize merging, closing, approving, or resolving anything.

The smallest fix that works wins; prefer fixes that delete code. Do not widen scope to findings that were not selected.

## Arguments

All optional. Read them from the prompt, in any order.

| Argument | Forms | Meaning |
| :------- | :---- | :------ |
| Issue | `#123`, `owner/repo#123`, legacy `CUR-739` | Selects the plan directory (`WORKFLOW.md` section 3) |
| Pull request | `#106`, a PR URL | Selects the pull request |
| Scope | `should-fix`, `nice-to-have`, `all` | Adds those groups to the blocking ones |
| Findings | `fix 2 and 5`, `only 3` | Exactly those numbered findings, whatever their group |

A bare number is ambiguous between issue and pull request: read it as the pull request when a review comment exists on it, otherwise ask.

Default scope: **blocking findings only** — every finding with a `[blocking]` fix, which is the review's *Must fix* group plus any item marked blocking elsewhere. `should-fix` adds the *Should fix* group, `nice-to-have` adds *Nice to have*, `all` adds both. An explicit finding list overrides the scope words.

## Step 0 — Orientation

Do the orientation in `WORKFLOW.md` section 5: the rules file, `README.md`, the testing documentation, the overlay, and the gate. If there is no rules file and no `README.md`, stop and report. The rules file and the overlay's `Review rules` apply to every fix: boundaries, forbidden constructs, configuration matrices, docs updated in the same commit, the gate before every commit.

## Step 1 — Resolve the target

Settle three things: the pull request, the plan directory, and the review.

1. **Pull request.** Given → use it. Otherwise infer, in this order: a PR number or URL in the conversation (a `/review-plan` run, a posted comment); the open PR whose head branch is the current branch (the adapter's "Find the open PR of a branch").
2. **Plan directory.** Given an issue → resolve the canonical namespaced plan directory (or matching legacy flat plan) via `WORKFLOW.md` section 3 (`scripts/validate-workflow.py resolve-plan --remote "$(git remote get-url origin)" --issue "<ref>"`), and verify `matches_remote` is `true` and the plan's `Repo:` matches the current checkout's `origin` remote before modifying code (on mismatch, stop and ask). Otherwise infer: a reference in the conversation or the PR body, or the plan directory whose `BRANCH` file (or README) names the current branch and whose `Repo:` normalizes to the canonical identity of `git remote get-url origin`. No plan directory found: continue without local updates (Step 6 is skipped) and say so in the final report. Never invent a key.
3. Exactly one candidate for each: use it. None or several: list them and ask.
4. The current branch must be the PR's head branch, and `HEAD` must equal the PR's head or be ahead of it with the PR's head as ancestor. Otherwise stop and ask. Do not checkout, stash, or switch branches. A dirty tree: stop and ask.

## Step 2 — Find the review

1. List the PR's comments and reviews (the adapter's "View a PR with comments and reviews"). The review to address is the **latest** one ending in a `plan-review` marker (`WORKFLOW.md` section 7), else the latest whose body starts with `## Plan review`. Keep its URL and its reviewed head SHA (from the marker, else the full SHA in its second line).
2. If the plan directory has the review file for that head, `REVIEW-<reviewed-short-sha>.md` (with no comment to take the SHA from, the newest `REVIEW-*.md`), read it for the full detail. The posted review is the authority for finding numbers and verdicts; where the two disagree, the PR comment wins and the disagreement goes in the final report.
3. No review comment on the PR and no review file: stop and tell the user to run `/review-plan` first. A review file with no posted comment: address it from the file, and in Step 7 refer to the findings by their own text instead of a comment URL.
4. Note earlier replies to this review (comments ending in a `review-response` marker, else starting `## Review response`). Findings they closed are not reopened unless the user names them.

## Step 3 — Select the findings

From the review, take the findings in scope (see Arguments). Everything in the review not selected is **deferred**, not dropped: it is listed as such in the reply. Write the selection down as a numbered list using the review's own numbers; do not renumber.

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
4. Run the targeted check — with whatever configuration or feature flag the rules file says covers the code — then the full gate once the last fix is in. Include passing-check blind spots (`WORKFLOW.md` section 5). A failure caused by a fix is fixed; a failure that predates the branch is reported, not fixed. A gate step that skips is reported as skipped.
5. Commit per finding, or per group of findings that cannot be separated, in the commit convention `git log --oneline -50` shows. The body names the finding in words, not by a local reference: "Review finding 1: add the missing neighbour test". End with the attribution lines the session asks for, if any. No issue key in a commit.
6. Never amend, rebase, or force-push a commit the PR already shows. Fixes are new commits on top of the reviewed head.

When all fixes are in and the gate passes: `git push` to the PR branch, plain push only. If the push is rejected, stop and report.

If no finding was confirmed, there is nothing to push: skip to Step 7.

## Step 6 — Update the local plan files

Skip when no plan directory was resolved. Otherwise, in the plan directory, following `PLAN-FORMAT.md`:

- the review file — under each addressed finding add one `Status:` line: `fixed in <short sha>`, `already fixed in <short sha>`, `not reproducible`, `disagreed — <reason>`, or `deferred`. Add a closing `## Addressed` section: the date, the head SHA before and after, the finding numbers handled, and the verification commands run. Do not rewrite any finding's text.
- `GAPS.md` (create it if absent, and delete the README `Gaps: none` line when creating it) — add an entry when a finding showed that the plan or the tree differed from what the plan assumed, or when a fix deviates from the stage file. State the gap and its resolution.
- `OPEN-QUESTIONS.md` (create it if absent, and delete the README `Open questions: none` line when creating it) — add or close entries: a `disagreed` finding becomes a question with a recommended answer and a `blocking` or `non-blocking` mark.
- Stage file — update *Definition of done* and the verification evidence only where a fix changed what is true (a test added, a file now touched). Add any newly touched file to the ownership list. Keep the stage brief; do not paste code.
- `README.md` — change a stage's status only if the review changed it.

The plan directory is outside the repository, so these edits are not part of any commit. Say so in the final report; do not try to commit them.

## Step 7 — Reply on the pull request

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

Tell the user: the findings handled and their outcomes, the commits pushed (or that none were), the URL of the posted comment, the plan files updated, anything deferred or disagreed, and the single next step (hand off `/review-plan` at the resulting head to a separate reviewer, or answer a disagreed finding). Keep it short.

## Do not

- Fix a finding that was not selected, even a trivial one. List it as deferred.
- Implement a fix you have not verified, or agree with a finding you did not check.
- Change the plan's scope, a dependency version, a lockfile pin, a toolchain pin, CI configuration, or a design model without the finding naming it.
- Amend, rebase, squash, or force-push published commits.
- Merge, close, approve, request changes on, or resolve threads of the PR.
- Change a tracker issue's status or comments.
- Put anything only this machine has into the PR comment or a commit message.
- Post more than one summary comment per pass.
