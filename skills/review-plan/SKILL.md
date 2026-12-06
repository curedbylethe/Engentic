---
name: review-plan
description: >
  Audit the implementation of a plan on the current branch: correctness,
  safety, scale, tests, leftover code, and every acceptance criterion with
  evidence. Writes REVIEW-<head-sha>.md beside the plan files in
  <plan-root>/<host>/<owner>/<repo>/PR-<N>/ (or matching legacy plan), then
  posts a standalone review comment on
  the branch's open pull request. Takes an optional issue reference (#123 or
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

You are a reviewer, not an implementer. The deliverables are one file — `REVIEW-<head-sha>.md` in the plan directory — and one comment on the pull request. Each finding is backed by a concrete case and carries a recommended approach marked blocking or non-blocking. You change no code, create no branch, commit nothing.

The shared contract is `WORKFLOW.md` (plan-root resolution, issue references, plan keys, the forge adapter, the overlay, passing-check blind spots, upstream hygiene, markers, outward actions) and `PLAN-FORMAT.md` (resolved from `agent-kit/contracts/` or `<plan-root>/`). Follow them; do not restate them.

The review method is the `ponytail-review` skill when it is installed: load it before any analysis and follow its method and its rules on what counts as a finding. If it is not installed, review in this order — correct, safe, holds under load, tested, fast, lean — and keep its two rules: every finding needs a concrete case ("this input leads to this wrong result"), and no finding is style taste or a vague worry. Explain in short sentences and plain words. This file adds the plan scope, the plan-specific judgments, and the report file.

The smallest fix that works wins; prefer fixes that delete code.

## Arguments

All optional, in any order: an issue reference (`#123`, `owner/repo#123`, issue URL, or a legacy Linear key such as `CUR-42`), a pull request (`PR #N` or URL), and—for revision-pinned detached worktrees such as `adapters/cmux/dispatch-review.py`—a target branch (`branch <name>`) and pinned commit (`commit <full-sha>`). Anything else in the prompt is context for the review, not an argument.

## Step 0 — Orientation

Do the orientation in `WORKFLOW.md` section 5: the rules file, `README.md`, the testing documentation, the overlay, and `PLAN-FORMAT.md`. They name the invariants, the verification surface, and the plan contract. If there is no rules file and no `README.md`, stop and report.

The verification surface this review judges against is whatever the repository declares: the overlay's `Verification`, the rules file, the build file, and the CI workflows. Establish, before judging:

- the gate: the one command CI runs;
- the test and lint commands, and any configuration (feature flag, matrix leg, platform) without which a run proves nothing about part of the code;
- the boundary or layering check, if any;
- what the repository places outside the gate (budget measurement, benchmarks, self-hosted or manual workflows). Those are not per-commit gates, and their absence from a pull request is not a finding. A check that skips or exits zero for lack of a baseline is a recording, not evidence.

## Step 1 — Resolve the plan

- Reference given → resolve the canonical namespaced plan directory (or matching legacy flat plan) via `WORKFLOW.md` section 3 (`scripts/validate-workflow.py resolve-plan --remote "$(git remote get-url origin)" --issue "<ref>"`). For forge references, verify `matches_remote` is `true` and the plan's `Repo:` matches the current checkout's `origin` remote before reviewing; on mismatch, stop and ask. If the plan directory does not exist, stop and tell the user to run `/plan-from-issue` first.
- No reference → determine the target branch: `git branch --show-current`, or when `HEAD` is detached (e.g. a revision-pinned review worktree), the explicit `branch <name>` from the prompt/dispatch context (else the head branch of an explicit PR argument via `WORKFLOW.md` section 2). Resolve the plan directory via `scripts/validate-workflow.py resolve-plan --remote "$(git remote get-url origin)" --branch <branch>` (matching each plan directory's `BRANCH` file under the canonical repository namespace and matching legacy flat plans, requiring `Repo:` to normalize to the exact same canonical identity as `origin`). Exactly one match: use it. Zero, several, or detached `HEAD` with no issue, no branch, and no PR: list the plan directories and ask.
- Target checkout check:
  - On an attached branch: if the plan records a different `BRANCH`, stop and ask — the implementation may live elsewhere.
  - On a detached `HEAD` (revision-pinned worktree): do not stop merely because `git branch --show-current` is empty. Verify that `HEAD` equals any requested pinned `commit <full-sha>` and is reachable from the plan's recorded branch or PR head (`git merge-base --is-ancestor HEAD <branch-or-pr-head>`); if `HEAD` does not match the requested commit or is unrelated to the plan's branch/PR, stop and ask.
- If `HEAD` adds nothing — no commits past `git merge-base HEAD <default-branch>` and no uncommitted change — report that and stop. Do not write an empty report.

## Step 2 — Establish the scope

The review target is the plan's whole implementation at `HEAD` (on the current branch or revision-pinned detached worktree) as a reviewer sees it:

- Base: `git merge-base HEAD <default-branch>` (where `<default-branch>` is `git symbolic-ref refs/remotes/origin/HEAD`, fallback `main`).
- Scope: every commit in `<base>..HEAD`, plus the working tree including untracked files. Name anything uncommitted in the report; the implementation may be mid-flight.
- Expected files: the union of the file-ownership lists in the plan's `README.md` and stage files. A touched file outside that union is a finding candidate, not automatically a problem — check whether a recorded deviation or a "must not do" section covers it.
- Open PR and reviewed head: resolve the open PR from (1) an explicit PR argument, else (2) the plan `README.md` `PR:` header, else (3) the target branch (attached `git branch --show-current`, or in a detached worktree the explicit branch or plan `BRANCH` file) via `WORKFLOW.md` section 2 ("Find the open PR"). With no open PR, the reviewed head is `git rev-parse HEAD`. With an open PR: on an attached branch, local `HEAD` must equal the PR's `headRefOid` (otherwise stop and ask). In a revision-pinned detached worktree, `HEAD` is the reviewed head; verify `HEAD` equals `headRefOid` or is an ancestor of `headRefOid` matching the explicitly pinned commit (if the PR moved ahead, anchor all findings, permalinks, and the review marker to `HEAD` and state in the report/comment that the review covers `HEAD` while the PR is at `headRefOid`; if `HEAD` is unpushed or divergent, stop and ask). Every finding is anchored to this reviewed SHA.
- A prior review exists (a `REVIEW-*.md` in the plan directory, or a comment ending in a `plan-review` marker on the PR): read it. Status each earlier finding first — fixed in `<sha>`, still open, or withdrawn. On subsequent review rounds, focus new review effort on `<previous head>..<head>`, **regressions introduced by the fixes**, **affected callers/consumers**, and **previously unresolved findings** — while avoiding re-raising already-closed findings or flagging untouched, unrelated legacy code. The criteria matrix and the verdict still cover the whole branch.

Read the plan directory in full: `README.md` (criteria→stages map, expected commits, verification surface), every stage file (scope, acceptance criteria covered, dependencies, verification, must-not-do, definition of done), `GAPS.md`, `OPEN-QUESTIONS.md`, and `DEPENDENCIES.md` when present (a README `Gaps: none` or `Open questions: none` line means there is nothing to check only while that file is absent; both together is a finding).

## Step 3 — Review

Apply the method to the whole scope from Step 2. When its first step asks what to review, the answer is this branch's whole implementation of the plan — not the last commit. Read the connected code, not only the diff.

These judgments apply with either method and govern severity:

- **Acceptance-criteria matching** — Step 4.
- **Complexity** — judge new abstractions, dependencies, configuration, indirection and process against demonstrated requirements and repository conventions. A finding needs a concrete maintenance, correctness, performance or usability consequence. Taste, line count and speculative future needs carry no blocking weight.
- **Leftovers** — dead code the plan passed over, code superseded by a later stage but left behind, the plan's own debug or scratch artifacts, commented-out code, stale TODOs, debug logging.
- **Comments** — leftover narration, comments that restate the code, comments the change made wrong. A `shortcut:` comment that names its limit is a decision, not a finding, unless the expected load already crosses it.
- **Conformance** — actual commits vs. the plan's expected meaningful changes; deviations not recorded (the plan's rule: an amendment is written back in the same commit that acts on it); blocking `OPEN-QUESTIONS.md` entries still unresolved; stage definitions of done unmet.
- **Repository rules** — every rule in the rules file and the overlay's `Review rules`, checked against the touched files. A violated rule is blocking. Typical rules to look for, if the repository states them: layering and dependency boundaries (and whether the boundary check still covers every module); constructs the linter or the rules forbid; error and panic policy; runtime or concurrency policy that a budget depends on; code that builds only under one configuration or feature flag; where logs may go; documented defects of a dependency that the code must route around, not depend on; pinned versions, lockfile and toolchain rules.
- **Docs** — the rules file makes documentation part of the change: a file the change makes wrong is updated in the same commit. The set is the overlay's `Docs` section, else the README, architecture, dependency, decision, testing, memory, known-gaps and design documents the repository has. A new decision is a new entry; earlier entries are not rewritten. A missing update is a finding, not a `Not checked:` item. If the changelog is generated from commit types, a user-visible change committed under a type the generator skips never reaches it — a finding when the plan claims the change is user-visible; a hand-written entry is not expected.
- **Design** — if the repository keeps a design model or spec (the overlay's `Design`): a visible-behaviour change whose screens changed and whose model did not is blocking, and so is an edit inside the model that was never synced as the overlay describes. Where the overlay declares `Design: Aporia` (opt-in only), verify against canonical upstream `aporia-design` via `contracts/APORIA-BRIDGE.md` (never imposing Aporia on unrelated repos); capture recurring manual corrections via `design-taste` without mutating Aporia. Where the overlay says which side wins a disagreement, follow it.
- **External research** — when the plan includes `RESEARCH.md` or a stage cites external sources, verify that the cited evidence supports the behavioral claims and that the project needs any abstractions drawn from those sources. Confirm that adaptations satisfy applicable license and attribution obligations.
- **Performance** — under the method's scale and speed checks, judged against the repository's declared targets, budget document, and threshold file (the overlay's `Performance`), not a guess. A rise past a declared threshold is blocking. Only measurements the repository's harness produces may be cited; if the measuring command is not part of the gate and you did not run it, say so.
- **Verification evidence and repeat mistakes** — check the PR's verification claims against `WORKFLOW.md` section 5; flag any check that gives false confidence or any `skip`, `not run`, or `unverifiable` claim reported as `pass`. When a defect pattern has recurred across two or more reviews (or project memory notes), recommend a follow-up helper and deterministic linter ban rule rather than adding more prose to `AGENTS.md`.

## Step 4 — Acceptance-criteria matrix

For each criterion, verbatim from the plan, one row: met / partly met / unmet / unverifiable, plus the evidence — a path and line, a test name, or a command and its result (the gate, a named test, a CI run). A criterion with no evidence in the tree is unverifiable, not met. If the plan files quote no criteria, read the issue through the adapter (or the Linear tools for a legacy key); if that fails, report and stop. Never paraphrase a criterion and never invent one.

## Step 5 — Verify every finding before it counts

The method's rule stands: every finding needs a concrete case — this input or situation leads to this wrong result. Re-read the lines and confirm the case; drop whatever does not survive. Each finding carries one or more recommended approaches, each marked:

- **`[blocking]`** — wrong result, security, data loss, breaks at the expected load, an unmet acceptance criterion, a leftover that ships, a violated plan invariant or repository rule, an unresolved blocking open question, a tree the branch leaves failing a gate.
- **`[non-blocking]`** — anything a follow-up issue can carry: polish, small speed-ups, lean-up, docs.

Complexity is blocking only if its consequence meets a blocking criterion above.

Approaches give the smallest fix that works, preferring deletion. Where two real approaches exist, give both and pick one — the smaller one. Do not propose frameworks or layers. A fix that would cross the plan's declared scope is a follow-up, not a blocking finding, unless the blocking mark above covers it.

## Step 6 — Write `REVIEW-<head-sha>.md`

Write one file, `REVIEW-<head-sha>.md`, in the plan directory, sibling to the plan files. `<head-sha>` is the short form of the reviewed head from Step 2. A new head gives a new file, so earlier reviews stay beside it. If the file exists, the same commit is being reviewed again: ask whether to overwrite it.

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
5. Acceptance criteria — the matrix from Step 4.
6. Findings, numbered across all groups (Must fix / Should fix / Nice to have). Each: what it is, the concrete case, recommended approach(es) with `[blocking]` or `[non-blocking]`, alternatives when they exist, what skipping it costs, and `path:line`. Numbers are stable across a pass; do not renumber after posting.
7. Plan conformance — expected commits vs. actual, out-of-scope files, deviations, unresolved blocking questions.
8. `Lean:` for demonstrated simplifications and `Not checked:` for review-wide limits.

This file is local: it may name local paths and plan ids.

## Step 7 — Post the review on the pull request

The file stays local. The pull request gets its own comment, written for a reader who has the repository on the forge and nothing else (`WORKFLOW.md` section 6).

1. Find the PR through the adapter using the Step 2 resolution order (explicit PR argument, plan `PR:` header, or target branch — including the explicit/plan branch when running in a detached worktree). No open PR: skip this step and say so in Step 8. Several: ask. On an attached branch, if the PR head is not local `HEAD`, stop and ask. Fetch the PR head once more just before posting; if the PR moved since the review began (or ahead of a revision-pinned detached `HEAD`), re-review, or state in the comment which exact commit SHA the review covers.
2. Read what is already there (the adapter's "View a PR with comments and reviews"). Earlier plan reviews end in a `plan-review` marker (`WORKFLOW.md` section 7).
3. Write the body to a scratch file, lint it (`WORKFLOW.md` section 6), and post it with the adapter's "Post a review comment". It is always a plain comment: never an approval or a request for changes unless the user asked.

Sections, in this order:

1. `## Plan review` — then the reviewed head as a full SHA linked to its commit page, and the base branch with the merge-base SHA, one line each. State that every finding is anchored to that head and that a fix lands as new commits on top of it, so a reader can tell where the fault was and where the fix arrives.
2. `What this change does:` and the verdict, with the blocking count.
3. Acceptance criteria table: criterion in full, status, evidence (permalink, test name, or a command anyone can run). Quote the criteria; do not point at a file that holds them.
4. Findings, numbered as in the file, each with its concrete case, the `[blocking]` / `[non-blocking]` fix, and a permalink pinned to the reviewed head SHA.
5. If an earlier plan review exists: `Since the previous review` — one line per earlier finding: fixed in `<sha>`, still open, or withdrawn, with a link to that review.
6. `Not checked:` — the closing line.
7. The marker `<!-- plan-review head=<full sha> -->`, last.

Post once per pass. Do not edit or delete earlier comments.

## Step 8 — Report at the end

Report: the path to the review file, the verdict, the count of blocking findings, the single next step (fix the blocking findings, then re-run `/review-plan`; or `/address-review` to have them fixed; or, if the verdict is ship, nothing), and the URL of the posted comment — or why none was posted. Do not paste the whole report into chat; the file is the deliverable.

## Do not

- Change any file except `REVIEW-<head-sha>.md`. No code, no tests, no plan files, no `GAPS.md` or `OPEN-QUESTIONS.md` amendments.
- Commit, branch, stash, or checkout. The one outward action is the PR comment in Step 7.
- Put anything only this machine has into the PR comment.
- Report a finding without a concrete case, or a "consider", or style taste.
- Mark a criterion met without evidence in the tree.
- Invent criteria, evidence, or measurements.
- Review code outside the plan's implementation. A whole-repo concern goes in `Not checked:` — or becomes a non-blocking finding only when the plan's change caused it.

## Scale to the input

Few stages, small diff: review in one pass.

Many stages or a large diff: split the review into lanes — by stage group or subsystem — and run each lane in a parallel read-only subagent briefed to apply the method to its slice and the stage files it covers. Spawn no lane that writes. Without subagent support, review the lanes in sequence. Reconcile everything into one review file. You verify every finding yourself (Step 5) before it lands; a lane's claim is a candidate, not a finding.
