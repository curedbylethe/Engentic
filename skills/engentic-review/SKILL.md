---
name: engentic-review
description: >
  Independently review code, changes, and engineering decisions in read-only
  mode. Supports planned and fast-lane targets (writing revision-specific
  reports and PR comments) and standalone plan-free review of working-tree
  changes, pull requests, Git reference ranges, or targeted files/subsystems.
  Use for /engentic-review or any code/PR/plan review request. Reads code;
  changes none.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - Write
  - mcp__linear__*
---

# Engentic Review

Independently audit code, changes, and engineering decisions in a session separate from the implementer. Reads code; changes none.

The shared contract is `WORKFLOW.md` (plan-root resolution, issue references, plan keys, forge adapter, overlay, verification states, upstream hygiene, markers, outward actions) and `PLAN-FORMAT.md` (resolved from `engentic/contracts/` or `<plan-root>/`). Follow them; do not restate them.

The review method is `ponytail-review` when installed: load it before analysis and follow its rules on what counts as a finding. Otherwise review in order — correct, safe, holds under load, tested, fast, lean — keeping both rules: every finding needs a concrete case ("this input leads to this wrong result"), and no finding is style taste or vague worry. The smallest fix that works wins; prefer fixes that delete code.

## Prerequisites

- A repository with a rules file (`AGENTS.md`, `CLAUDE.md`, or `CONTRIBUTING.md`) or `README.md`. If both are missing, stop and report.
- A review target selected via Mode A (planned/fast-lane) or Mode B (standalone/plan-free) below.
- Optional arguments, in any order: issue reference (`#123`, `owner/repo#123`, issue URL, legacy `CUR-42`), pull request (`PR #N` or URL), Git ref range (`<base>..<head>`, `<base>...<head>`, single `<sha>`), working-tree scope, targeted files/subsystems, or detached-worktree arguments (`branch <name>` and `commit <full-sha>`).

## Step 0 — Orientation

Do `WORKFLOW.md` section 5 orientation: rules file, `README.md`, testing docs, overlay, and `PLAN-FORMAT.md` when applicable. Establish before judging:

- the verification gate CI runs;
- test and lint commands plus required configs/matrix legs;
- boundary or layering checks, if any;
- items outside the gate (not per-commit requirements; absence is not a finding; a skip for lack of a baseline is a recording, not evidence).

## Step 1 — Select mode and resolve target

Select exactly one mode:

### Mode A — Planned or fast-lane target (mandatory when applicable)

Activate Mode A when: (a) an explicit issue reference is given, (b) invoked by `engentic-engineer` or `engentic review dispatch` with plan/issue/branch context, or (c) no explicit standalone scope overrides it and **Review target resolution** in `WORKFLOW.md` section 3 finds a matching plan directory or `FASTLANE/` scope note for the current/PR branch.

**Hard orchestration guard:** When an explicit issue reference is given OR an orchestrated dispatch expects a plan/fast-lane target, a missing plan or scope note is a hard stop. Report both lookups and never silently downgrade to Mode B.

In Mode A:
- Verify `Repo-ID:` and `matches_remote` per `WORKFLOW.md` section 3. Read `BRANCH` or `Branch:`.
- On an attached branch, stop and ask if the target records a different branch or a fast-lane note lacks `Branch:`.
- On a detached `HEAD` (revision-pinned worktree): do not stop merely because `git branch --show-current` is empty. Verify `HEAD` equals any pinned `commit <full-sha>` and is reachable from the recorded branch or PR head (`git merge-base --is-ancestor HEAD <branch-or-pr-head>`).
- Stop without writing an empty report if `HEAD` adds no commits past `git merge-base HEAD <default-branch>` and has no uncommitted changes.

### Mode B — Standalone / plan-free target

Activate Mode B only when no plan directory or fast-lane scope note applies and no explicit issue reference or orchestrator requires one.

Supported standalone scopes:
1. **Working-tree changes** — staged, unstaged, and untracked changes against `HEAD`.
2. **Pull request** — `PR #N` or URL (metadata, description, commits, diff against base, prior comments/reviews).
3. **Git reference range** — `<base>..<head>`, `<base>...<head>`, single commit `<sha>`, or current branch diff against `<default-branch>`.
4. **Targeted files, directories, subsystems, or engineering decisions** named by the user.

Context discovery priority (without inventing missing requirements):
1. Explicit user prompt requirements and questions.
2. Linked/referenced PR or issue descriptions.
3. `AGENTS.md`, `README.md`, and `.agents/workflow.md` (`Review rules`, `Verification`, `Docs`, `Design`, `Performance`).
4. `engentic decide list` current repository decisions.
5. Commit messages in scope.
6. Tests and connected callers.

Stop if the requested PR, ref range, or path does not exist, or if a diff scope is empty.

## Step 2 — Establish the scope

- **Mode A:** Base is `git merge-base HEAD <default-branch>`. Scope is `<base>..HEAD` plus working tree/untracked files. Expected files are the plan's ownership lists or the fast-lane note's `Files:` list. Read the open PR description and head (`HEAD` must match `headRefOid` on attached branch, or equal/be ancestor matching pinned commit on detached worktree; if the PR moved ahead, anchor findings, permalinks, and the marker to `HEAD` and disclose `headRefOid`). Read the latest prior review for the target and branch (`PLAN-FORMAT.md` report and PR comment with `plan-review` marker), focusing on `<previous head>..HEAD`, regressions, callers, and prior findings.
  - For a fast-lane target, read the scope note, use its `Verification:` alongside the gate, and skip the full-plan conformance checks for gap and open-question notes, stage files, and the dependency graph.
  - For a plan directory, read `README.md`, every stage file, `GAPS.md`, `OPEN-QUESTIONS.md`, and `DEPENDENCIES.md` when present (a `none` marker alongside its file is a finding).
  - Read reports linked by `Research:` in either target for claims that depend on them. Look in the namespace's `RESEARCH/` directory. Record when a linked report is missing or superseded. Keep report slugs and paths local.
  - Read recorded failed attempts (`HANDOFF.md`, scope note, prior reviews/remediations).
- **Mode B:** Anchor findings to `git rev-parse HEAD` (or the specified PR/range head SHA). Record working-tree dirty state explicitly. Read connected callers and tests, not only the diff. Check existing PR comments/reviews when reviewing a PR.

## Responsibilities (Step 3 — Review)

When a second full review is selected, follow [Two independent full reviews](#two-independent-full-reviews).

Start with a separate pass from the code, reading connected code and callers, then investigate leads from recorded evidence and failed attempts. Apply these judgments:

- **Acceptance-criteria / requirement matching** — Step 4.
- **Complexity** — judge abstractions, dependencies, config, indirection, and process against demonstrated requirements and repo conventions. Taste and line count carry no blocking weight.
- **Leftovers** — dead code, superseded code, scratch/debug artifacts, commented-out code, stale TODOs, debug logging.
- **Comments** — narration, restatements, comments made wrong by the change. A `shortcut:` comment naming its limit is not a finding unless load crosses it.
- **Conformance** — Mode A only: fast-lane `Files:`/`Assumed scope:`, or full-plan commits, recorded deviations, unresolved blocking `OPEN-QUESTIONS.md`, unmet definitions of done.
- **Repository rules** — violated rules file or overlay `Review rules` are blocking (layering, forbidden constructs, error policy, runtime/concurrency, feature flags, logging, documented dependency defects, pins).
- **Docs** — flag missing required updates and any guidance the change makes wrong. Compare edited passages with the original and the owning guide. Flag misplaced detail (even when accurate), lost examples or navigation, and unrelated rewrites. Explain the reader impact and smallest correction. Respect explicit scope and project conventions.
- **Design** — match overlay `Design` model/spec. Where `Design: Aporia` (opt-in only), verify against upstream `aporia-design` via `contracts/APORIA-BRIDGE.md`; capture recurring corrections via `engentic-curate` without mutating Aporia.
- **External research** — verify cited evidence supports behavioral claims, abstractions are needed, and license/attribution obligations are met.
- **Performance** — judge against declared budgets/thresholds only, not guesses.
- **Verification evidence and repeat mistakes** — check verification claims against `WORKFLOW.md` section 5; flag `skip`/`not run`/`unverifiable` reported as `pass`. Recommend deterministic helpers/linters over prose for recurring defect patterns.

## Step 4 — Claims matrix

One row per claim:
- **Mode A:** verbatim acceptance criteria from the plan or fast-lane note's `Acceptance:` line (else fetched from the issue).
- **Mode B:** explicit user requirements, repo rules, recorded decisions, and inferred behavioral expectations.

Label every row's origin explicitly:
- `verified requirement` (acceptance criterion, repository rule, recorded decision, explicit user requirement, or test contract)
- `inferred intent` (deduced from diff, commit messages, or surrounding code)
- `agent assumption`

Never promote unverified `inferred intent` to `[blocking]` without a concrete defect (wrong result, safety/security/data loss, violated repo rule, or failing gate). Give each row verdict (`met` / `partly met` / `unmet` / `unverifiable`) and check evidence with result, revision, and working-tree state per `WORKFLOW.md` section 5.

## Step 5 — Verify every finding before it counts

Re-read cited lines and confirm every concrete case. Keep at most eight investigated leads with evidence, location, counterexample, check, and result. Mark each finding's recommended approach:

- **`[blocking]`** — wrong result however rare its trigger, security, data loss, breaks at expected load, verified acceptance criterion the change fails in whole or part, what remains of an earlier blocking finding (`WORKFLOW.md` section 5, item 9), leftover that ships, violated plan invariant or repo rule, unresolved blocking open question, failing gate.
- **`[non-blocking]`** — follow-up polish, small speed-up, lean-up, docs.

A check you could not run makes its claim `unverifiable`. It is not evidence of a wrong result. Prefer the smallest fix that works, favoring deletion.

## Outputs

### Step 6 — Write the review report

- **Mode A:** Write the per-head report per `PLAN-FORMAT.md` (`REVIEW-<head-sha>.md` or `<note-stem>.REVIEW-<head-sha>.md`). Ask before overwriting an existing report for the same commit. Open with front matter (`issue`, `repo`, `branch`, `pr`, `head`, `base`, `date`, `blocking`, `criteria_not_met`) and include: (1) Header + method + review routing level and reason, (2) `What this change does:`, (3) Verdict + blocking count + next step, (4) `Since the previous review` when present, (5) Claims matrix + investigated leads, (6) Numbered findings, including the previous review's open ones and maintainer decisions with their earlier number and every `Status:` line that still holds; new findings take unused numbers (head, behavior/repro, `path:line`, severity, smallest fix, unverified aspects; unresolved risks outside the eight-lead cap; `Incomplete coverage` if a reviewer failed), (7) Scope conformance, (8) `Lean:` and `Not checked:`.
  Use the committed tree at `head` for the verdict and its blocking count. Match `blocking` to that count.
  Set `criteria_not_met` to the number of acceptance criteria in Step 4 with a verdict other than `met` at `head`.
  Label working-tree findings and fixes as uncommitted.
- **Mode B:** Emit the same structured review directly in the final response (or to a user-requested local path outside tracked repo files). Omit plan-only conformance fields when no plan exists.

### Step 7 — Post the review on the pull request

- **Mode A:** Skip for local review without PR or when no open PR exists. Otherwise post one plain comment via `WORKFLOW.md` section 2 after linting with `engentic validate lint-upstream` (`## Plan review`, linked head SHA + merge-base, `What this change does:` + verdict + blocking count, Claims table, Findings with permalinks and no private details, `Since the previous review` when present, `Not checked:`, ending with `<!-- plan-review head=<full sha> -->`). Never approve or request changes unless asked.
- **Mode B:** Post one plain PR comment (same hygiene lint and marker) only when reviewing an open PR with authorization. Never post for working-tree, ref-range, or file-only reviews.
- If the PR description contradicts this review, such as "no blockers" while one is open, quote the outdated claim in the comment and give the correction in the final report. Do not edit the description.

### Step 8 — Final report

Report the report path (Mode A) or inline review (Mode B), verdict, blocking finding count, one next step, and PR comment URL or why none was posted. For findings, recommend `/engentic-remediate` only when it can find a matching report or PR review comment and the checkout is clean on the required branch. Otherwise, suggest fixing the findings directly and repeating the same review scope.

## Completion criteria

- Mode selected accurately without bypassing Mode A hard stops.
- Every finding cites a verified concrete case at the anchored revision.
- Claims matrix distinguishes `verified requirement`, `inferred intent`, and `agent assumption` with revision-linked verification states.
- Report written (Mode A) or emitted (Mode B), and authorized PR comment linted and posted once.

## Do not

- Modify any tracked repository file (only Mode A's per-head report or a user-specified external path may be written).
- Commit, branch, stash, or checkout.
- Put local paths, plan IDs, or private state into PR comments (`WORKFLOW.md` section 6).
- Report taste, vague worries, or unverified findings.
- Mark a criterion met without revision-linked evidence in the tree.
- Downgrade an explicit issue or orchestrated dispatch to Mode B when its plan/note is missing.
- Approve, request changes, merge, or resolve threads unless explicitly asked.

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

- Dispatch fresh read-only subagents with the same requirements, base and reviewed revision. Keep their candidates hidden until both finish. Ask them to return candidates only and skip Steps 6–7. Preserve approval and model limits, including `inherit`. If independent dispatch is unavailable, report the gap without a single-context fallback.
- Group candidates by trigger, cause and affected behavior. Combine reports of the same missing guard across files and retain both witnesses. Keep distinct causes on one line, such as an unsafe lookup and a swallowed error, separate.
- Verify every candidate at the reviewed revision. Keep a confirmed one-sided data-loss finding blocking. Drop a shared prediction of a guarded crash. A disputed remedy leaves a verified defect open with the smallest supported fix.
- Trace conflicting predictions through the same caller and changed code with the same input. Run a focused check when permitted. Record unresolved material risks with the missing check in Step 6 and preserve existing blocking rules.
- Produce one revision-specific report and at most one authorized PR comment. Never combine different revisions. If the second reviewer fails, report completed work and incomplete coverage in Steps 6–7.

## Scale to the input

Few stages, small diff: review in one pass. Many stages or a large diff: split into parallel read-only lanes by stage group or subsystem (`inherit`), verify every candidate yourself, and reconcile into one report.
