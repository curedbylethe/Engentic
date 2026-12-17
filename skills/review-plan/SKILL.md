---
name: review-plan
description: >
  Audit the implementation of a plan or fast-lane scope note: correctness,
  safety, scale, tests, leftover code, and every acceptance criterion with
  evidence. Writes a revision-specific report beside the plan or note, then
  posts a standalone review comment if the branch has an open pull request.
  Takes an optional issue reference (#123 or
  legacy CUR-42) and pull request; infers both from the branch. Reads code;
  changes none. Use for /review-plan, or to review or audit a plan's
  implementation.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - Write
  - mcp__linear__*
---

# Review a Plan's Implementation

Review in a session separate from the implementer. Write the per-head report beside the plan files or fast-lane note and post one comment if a pull request is open.

The shared contract is `WORKFLOW.md` (plan-root resolution, issue references, plan keys, the forge adapter, the overlay, passing-check blind spots, upstream hygiene, markers, outward actions) and `PLAN-FORMAT.md` (resolved from `engentic/contracts/` or `<plan-root>/`). Follow them; do not restate them.

The review method is the `ponytail-review` skill when it is installed: load it before any analysis and follow its method and its rules on what counts as a finding. If it is not installed, review in this order — correct, safe, holds under load, tested, fast, lean — and keep its two rules: every finding needs a concrete case ("this input leads to this wrong result"), and no finding is style taste or a vague worry. Explain in short sentences and plain words. This file adds the plan scope, the plan-specific judgments, and the report file.

The smallest fix that works wins; prefer fixes that delete code.

## Arguments

All optional, in any order: an issue reference (`#123`, `owner/repo#123`, issue URL, or a legacy Linear key such as `CUR-42`), a pull request (`PR #N` or URL), and—for revision-pinned detached worktrees such as `engentic review dispatch`—a target branch (`branch <name>`) and pinned commit (`commit <full-sha>`). Anything else in the prompt is context for the review, not an argument.

## Step 0 — Orientation

Do the orientation in `WORKFLOW.md` section 5: the rules file, `README.md`, the testing documentation, the overlay, and `PLAN-FORMAT.md`. They name the invariants, the verification surface, and the plan contract. If there is no rules file and no `README.md`, stop and report.

The verification surface this review judges against is whatever the repository declares: the overlay's `Verification`, the rules file, the build file, and the CI workflows. Establish, before judging:

- the gate: the one command CI runs;
- the test and lint commands, and any configuration (feature flag, matrix leg, platform) without which a run proves nothing about part of the code;
- the boundary or layering check, if any;
- what the repository places outside the gate (budget measurement, benchmarks, self-hosted or manual workflows). Those are not per-commit gates, and their absence from a pull request is not a finding. A check that skips or exits zero for lack of a baseline is a recording, not evidence.

## Step 1 — Resolve the review target

- With an issue reference, use **Review target resolution** in `WORKFLOW.md` section 3.
- Without an issue reference, use the head branch of an explicit PR, else the current Git branch or the explicit branch from a detached review's prompt or dispatch context. Resolve that branch using the same **Review target resolution** rules. If there is no branch, ask for an issue, branch, or PR.
- Verify `Repo-ID:` and `matches_remote` per the shared rules. Read the recorded branch from the selected target's `BRANCH` file or `Branch:` header.
- Target checkout check:
  - On an attached branch, stop and ask if the target records a different branch or the fast-lane note has no `Branch:` header.
  - On a detached `HEAD` (revision-pinned worktree): do not stop merely because `git branch --show-current` is empty. Verify that `HEAD` equals any requested pinned `commit <full-sha>` and is reachable from the target's recorded branch or PR head (`git merge-base --is-ancestor HEAD <branch-or-pr-head>`); if `HEAD` does not match the requested commit or is unrelated to the plan's branch/PR, stop and ask.
- If `HEAD` adds nothing — no commits past `git merge-base HEAD <default-branch>` and no uncommitted change — report that and stop. Do not write an empty report.

## Step 2 — Establish the scope

Review the selected target's whole implementation at `HEAD` (on the current branch or revision-pinned detached worktree) as a reviewer sees it:

- Base: `git merge-base HEAD <default-branch>` (where `<default-branch>` is `git symbolic-ref refs/remotes/origin/HEAD`, fallback `main`).
- Scope: every commit in `<base>..HEAD`, plus the working tree including untracked files. Name anything uncommitted in the report; the implementation may be mid-flight.
- Expected files: the union of the file-ownership lists in the plan's `README.md` and stage files, or the fast-lane note's `Files:` list. For a touched file outside that scope, check recorded deviations and scope restrictions before making a finding.
- Open PR and reviewed head: if the user specifies a local review without a PR, use `git rev-parse HEAD`. Otherwise resolve the open PR from (1) an explicit PR argument, else (2) the plan README's or note's `PR:` header if present, else (3) the target branch (attached `git branch --show-current`, or in a detached worktree the explicit branch or recorded target branch) via `WORKFLOW.md` section 2 ("Find the open PR"). With no open PR, the reviewed head is `git rev-parse HEAD`. With an open PR: on an attached branch, local `HEAD` must equal the PR's `headRefOid` (otherwise stop and ask). In a revision-pinned detached worktree, `HEAD` is the reviewed head; verify `HEAD` equals `headRefOid` or is an ancestor of `headRefOid` matching the explicitly pinned commit (if the PR moved ahead, anchor all findings, permalinks, and the review marker to `HEAD` and state in the report/comment that the review covers `HEAD` while the PR is at `headRefOid`; if `HEAD` is unpushed or divergent, stop and ask). Every finding is anchored to this reviewed SHA.
- Read the latest prior review for the selected target and branch (its local reports per `PLAN-FORMAT.md` or a PR comment with a `plan-review` marker). Focus on `<previous head>..<head>`, regressions from fixes, affected callers and consumers, and unresolved findings. Check each fix at the resulting revision against those callers and the intended behavior. Record evidence (`path:line`, test name, or command and result) for each earlier finding marked fixed in `<sha>`, still open, or withdrawn. Report a fix that drops intended behavior as a regression and leave the finding open. Reopen closed findings only with new evidence at the reviewed head. The matrix and verdict still cover the whole branch.

For a fast-lane target, read the whole scope note. Use its `Verification:` alongside the repository gate and skip the full-plan conformance checks for gap and open-question notes, stage files, and the dependency graph.

For a plan directory, read it in full: `README.md` (criteria→stages map, expected commits, verification surface), every stage file (scope, acceptance criteria covered, dependencies, verification, must-not-do, definition of done), `GAPS.md`, `OPEN-QUESTIONS.md`, and `DEPENDENCIES.md` when present (a README `Gaps: none` or `Open questions: none` line means there is nothing to check only while that file is absent; both together is a finding).

For either target, read recorded failed attempts in the note, `HANDOFF.md` for a full plan, or prior review and remediation records for that target. Check nearby cases for failures later repaired.

## Step 3 — Review

Apply the method to the whole scope from Step 2. Start with a separate pass from the code. Read the connected code, not only the diff. Then investigate leads from recorded evidence and failed attempts.

These judgments apply with either method and govern severity:

- **Acceptance-criteria matching** — Step 4.
- **Complexity** — judge new abstractions, dependencies, configuration, indirection and process against demonstrated requirements and repository conventions. A finding needs a concrete maintenance, correctness, performance or usability consequence. Taste, line count and speculative future needs carry no blocking weight.
- **Leftovers** — dead code the plan passed over, code superseded by a later stage but left behind, the plan's own debug or scratch artifacts, commented-out code, stale TODOs, debug logging.
- **Comments** — leftover narration, comments that restate the code, comments the change made wrong. A `shortcut:` comment that names its limit is a decision, not a finding, unless the expected load already crosses it.
- **Conformance** — for a fast-lane target, check actual scope against the note's `Files:` and `Assumed scope:`. For a full plan, check actual commits vs. the plan's expected meaningful changes; deviations not recorded (the plan's rule: an amendment is written back in the same commit that acts on it); blocking `OPEN-QUESTIONS.md` entries still unresolved; stage definitions of done unmet.
- **Repository rules** — every rule in the rules file and the overlay's `Review rules`, checked against the touched files. A violated rule is blocking. Typical rules to look for, if the repository states them: layering and dependency boundaries (and whether the boundary check still covers every module); constructs the linter or the rules forbid; error and panic policy; runtime or concurrency policy that a budget depends on; code that builds only under one configuration or feature flag; where logs may go; documented defects of a dependency that the code must route around, not depend on; pinned versions, lockfile and toolchain rules.
- **Docs** — the rules file makes documentation part of the change: a file the change makes wrong is updated in the same commit. The set is the overlay's `Docs` section, else the README, architecture, dependency, decision, testing, memory, known-gaps and design documents the repository has. A new decision is a new entry; earlier entries are not rewritten. A missing update is a finding, not a `Not checked:` item. If the changelog is generated from commit types, a user-visible change committed under a type the generator skips never reaches it — a finding when the plan claims the change is user-visible; a hand-written entry is not expected.
- **Design** — if the repository keeps a design model or spec (the overlay's `Design`): a visible-behaviour change whose screens changed and whose model did not is blocking, and so is an edit inside the model that was never synced as the overlay describes. Where the overlay declares `Design: Aporia` (opt-in only), verify against canonical upstream `aporia-design` via `contracts/APORIA-BRIDGE.md` (never imposing Aporia on unrelated repos); capture recurring manual corrections via `design-taste` without mutating Aporia. Where the overlay says which side wins a disagreement, follow it.
- **External research** — when the plan includes `RESEARCH.md` or a stage cites external sources, verify that the cited evidence supports the behavioral claims and that the project needs any abstractions drawn from those sources. Confirm that adaptations satisfy applicable license and attribution obligations.
- **Performance** — under the method's scale and speed checks, judged against the repository's declared targets, budget document, and threshold file (the overlay's `Performance`), not a guess. A rise past a declared threshold is blocking. Only measurements the repository's harness produces may be cited; if the measuring command is not part of the gate and you did not run it, say so.
- **Verification evidence and repeat mistakes** — check the PR's verification claims against `WORKFLOW.md` section 5; flag any check that gives false confidence or any `skip`, `not run`, or `unverifiable` claim reported as `pass`. When a defect pattern has recurred across two or more reviews (or project memory notes), recommend a follow-up helper and deterministic linter ban rule rather than adding more prose to `AGENTS.md`.

## Step 4 — Acceptance-criteria matrix

Use one row per criterion, verbatim from the plan or the fast-lane note's `Acceptance:` line. If none are quoted, fetch the issue through the adapter or legacy Linear tools. Stop if that fails. Add rows for other claims the review judges. Give each row its origin (acceptance criterion, recorded decision, or agent assumption), verdict (met / partly met / unmet / unverifiable), and check evidence. An agent's statement about its own work supplies a claim only.

Record each check's result and revision, including source inspections with a path and line. Identify any working-tree changes the check included. Use the verification states in `WORKFLOW.md`. A check with an unknown revision cannot establish `met`. Show the new check or the verified impact of later changes when crediting stale evidence. Both `unrecorded` and `not run` leave the claim unproven.

## Step 5 — Verify every finding before it counts

The method's rule stands: every finding needs a concrete case — this input or situation leads to this wrong result. Re-read the lines and confirm the case. Keep at most eight investigated leads in the report, each with its evidence, code location, possible counterexample, check, and result. Only a confirmed concrete case becomes a finding. Each finding carries one or more recommended approaches, each marked:

- **`[blocking]`** — wrong result, security, data loss, breaks at the expected load, an unmet acceptance criterion, a leftover that ships, a violated plan invariant or repository rule, an unresolved blocking open question, a tree the branch leaves failing a gate.
- **`[non-blocking]`** — anything a follow-up issue can carry: polish, small speed-ups, lean-up, docs.

Complexity is blocking only if its consequence meets a blocking criterion above.

Approaches give the smallest fix that works, preferring deletion. Where two real approaches exist, give both and pick one — the smaller one. Do not propose frameworks or layers. A fix that would cross the plan's declared scope is a follow-up, not a blocking finding, unless the blocking mark above covers it.

## Step 6 — Write the per-head review report

Use the report location and filename for the selected target in `PLAN-FORMAT.md`. `<head-sha>` is the short form of the reviewed head from Step 2. A new head gives a new file, so earlier reviews stay beside it. If the file exists, the same commit is being reviewed again: ask whether to overwrite it.

It opens with machine-readable front matter, then the sections:

```
---
issue: <reference>
repo: <remote URL>
branch: <branch>
pr: <#N | none>
head: <full sha>
base: <merge-base full sha>
date: <YYYY-MM-DD>
---
```

1. Header — issue, branch, PR and its head at review time, base and merge-base SHA, reviewed state (commit range; dirty or clean), date, the method used.
2. `What this change does:` — two or three sentences.
3. Verdict — the method's, plus the reviewer's own: blocking-finding count and the single next step.
4. Since the previous review — only when one exists (Step 2).
5. Claims — the matrix from Step 4. Include investigated leads from Step 5.
6. Findings, numbered across all groups (Must fix / Should fix / Nice to have). Give the reviewed head, the affected behavior or reproducible failure, `path:line`, severity (`[blocking]` or `[non-blocking]`), the smallest viable fix, and what you did not verify for this finding. Keep numbers stable after posting.
7. Scope conformance — out-of-scope files and deviations for either target. Include expected commits vs. actual and unresolved blocking questions for a full plan.
8. `Lean:` for demonstrated simplifications and `Not checked:` for review-wide limits.

This file is local: it may name local paths and plan ids.

## Step 7 — Post the review on the pull request

The file stays local. The pull request gets its own comment, written for a reader who has the repository on the forge and nothing else (`WORKFLOW.md` section 6).

1. For a local review without a PR, skip to Step 8. Otherwise find the PR through the adapter using the Step 2 resolution order. No open PR: skip to Step 8. Several: ask. On an attached branch, if the PR head is not local `HEAD`, stop and ask. Fetch the PR head once more just before posting; if the PR moved since the review began (or ahead of a revision-pinned detached `HEAD`), re-review, or state in the comment which exact commit SHA the review covers.
2. Read what is already there (the adapter's "View a PR with comments and reviews"). Earlier plan reviews end in a `plan-review` marker (`WORKFLOW.md` section 7).
3. Write the body to a scratch file, lint it (`WORKFLOW.md` section 6), and post it with the adapter's "Post a review comment". It is always a plain comment: never an approval or a request for changes unless the user asked.

Sections, in this order:

1. `## Plan review` — then the reviewed head as a full SHA linked to its commit page, and the base branch with the merge-base SHA, one line each. State that every finding is anchored to that head and that a fix lands as new commits on top of it, so a reader can tell where the fault was and where the fix arrives.
2. `What this change does:` and the verdict, with the blocking count.
3. Claims table from Step 4. Quote each criterion in full. Include investigated leads from Step 5. Cite evidence the reader can access.
4. Findings, numbered as in the file, each with the affected behavior or reproducible failure, severity, smallest viable fix, verification limits, and a permalink pinned to the reviewed head SHA.
5. If an earlier plan review exists: `Since the previous review` — one line per earlier finding with its Step 2 status and evidence. Link the earlier comment when available.
6. `Not checked:` — the closing line.
7. The marker `<!-- plan-review head=<full sha> -->`, last.

Post once per pass. Do not edit or delete earlier comments.

## Step 8 — Report at the end

Report: the path to the review file, the verdict, the count of blocking findings, the single next step (fix the blocking findings, then re-run `/review-plan`; or `/address-review` to have them fixed; or, if the verdict is ship, nothing), and the URL of the posted comment — or why none was posted. Do not paste the whole report into chat; the file is the deliverable.

## Do not

- Change any file except the selected target's per-head review report. No code, no tests, no plan files, no `GAPS.md` or `OPEN-QUESTIONS.md` amendments.
- Commit, branch, stash, or checkout. The one outward action is the PR comment in Step 7.
- Put anything only this machine has into the PR comment.
- Report a finding without a concrete case, or a "consider", or style taste.
- Mark a criterion met without evidence in the tree.
- Invent criteria, evidence, or measurements.
- Review code outside the selected target's implementation. A whole-repo concern goes in `Not checked:` — or becomes a non-blocking finding only when the plan's change caused it.

## Route extra review by consequence

Grade each change with the existing `WORKFLOW.md` section 8 signals (complexity, uncertainty, coupling, risk and reversibility), not file count. Read the overlay's `Review rules` and `Verification` sections for repository rules and current checks. Keep review optional where it is optional today, and preserve approval stops, checks and reviewer limits. State the selected level and its reason briefly in the existing report; no new configuration system, mandatory report, trajectory capture or live experiment is needed.

- **Routine:** bounded callers, easy rollback and a relevant current passing check. Keep one independent requirements-aware review when review is due, and stop once its candidates are verified. File count alone never triggers duplication.
- **Important:** a shared consumer, changed default, cross-platform behavior or known verification gap. Focus one bounded second pass on the affected callers, invariant and missing boundary case, including relevant failed or skipped checks. Example: a CLI exit-code change consumed by CI with only happy-path coverage. Use available check evidence and stop once the gap is resolved or explicitly reported. If the uncertainty concerns only an existing finding, test its prediction against the strongest counterexample. Avoid another whole-change search solely to settle a dispute.
- **Critical:** broad or uncertain exposure, or plausible irreversible loss. Select independent whole-change searches and consolidate them per `## Two independent full reviews` when authorized and available. For a narrow destructive path, require concrete recovery evidence even if both reviewers agree. Example: overwriting an existing user configuration without a proven restore path. Reviewer agreement never downgrades a one-way door.

Reassess when new callers, stale checks or irreversible effects surface. Treat unknown reach as at least important and plausible irreversible loss as critical until bounded. Surface unresolved critical risks to the owner with the missing evidence. Never imply that an unavailable second review took place.

Deterministic examples (candidate input and expected outcome):

- Routine multi-file rename: ten files renamed with bounded callers, easy rollback and a relevant passing check keep one independent review; file count does not add a second.
- One-line destructive change: overwriting an existing user configuration without a proven restore path is critical and needs concrete recovery evidence even when both reviewers agree.
- Unrelated skipped check: a skipped test unrelated to the change does not raise severity; a stale, skipped or absent relevant check cannot count as passing.
- Important verification gap: a CLI exit-code change consumed by CI with only happy-path coverage gets one bounded focused pass on the affected caller and boundary case.
- Disputed finding: a disputed existing finding is tested against its strongest counterexample; no second whole-change search runs solely to settle the dispute.

## Two independent full reviews

Use this when the user or orchestrator selects a second full review, such as for broad, hard-to-reverse exposure or an explicit request.

- Give both reviewers the same requirements, base and reviewed revision. Start each in a fresh read-only context. Keep each reviewer's findings hidden until both finish.
- Preserve existing limits: plain comments only, at most one authorized PR comment for the reconciled report, no approvals or change requests, and review lanes stay `inherit` under `WORKFLOW.md` section 8.
- Reconcile candidates by trigger, cause and affected behavior. Combine duplicate descriptions across files while retaining distinct witnesses (`path:line` or a concrete input). Keep independently fixable causes separate even when they share a line.
- Verify every candidate against the reviewed code, including agreements. Retain a supported one-sided finding at its consequence-based severity. Neither votes nor a rejected remedy decide whether the defect exists.
- For conflicting predictions, trace the same concrete input through the affected caller and changed code. Use a focused check when permitted. Distinguish disproved claims from unresolved material risks, identify the missing evidence, and preserve the existing blocking rules.
- Produce one revision-specific report per `PLAN-FORMAT.md` and at most one authorized PR comment. Never silently combine different revisions. If a reviewer fails, state the coverage gap and do not claim full coverage.

Deterministic examples (candidate inputs and reconciled outcome):

- Duplicate causes: two reviewers describe the same missing guard in different files. One finding retains both witnesses.
- Same-line distinct defects: one line holds two independently fixable causes, such as an unsafe lookup and a swallowed error. Two findings remain.
- Valid one-sided blocker: only one reviewer reports a data-loss path and tracing confirms it. Retain it at its consequence-based blocking severity.
- Shared false alarm: both reviewers predict a crash, but the reviewed code guards the input. Drop the claim as disproved.
- Disputed fix: reviewers disagree on the remedy while the defect is confirmed. Keep the defect and record the smallest verified fix; a rejected remedy does not remove it.
- Incomplete review: the second reviewer fails. Report completed work and state the missing coverage; do not claim full coverage.

## Scale to the input

Few stages, small diff: review in one pass.

Many stages or a large diff: split the review into lanes — by stage group or subsystem — and run each lane in a parallel read-only subagent briefed to apply the method to its slice and the stage files it covers. Spawn no lane that writes. Without subagent support, review the lanes in sequence. Reconcile everything into one review file. You verify every finding yourself (Step 5) before it lands; a lane's claim is a candidate, not a finding.
