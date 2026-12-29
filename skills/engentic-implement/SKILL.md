---
name: engentic-implement
description: >
  Execute an established plan directory from engentic-plan
  (<plan-root>/<name>-<root12>/issue-<N>/ or matching legacy plan) as
  dependency-ordered waves, delegating only independent writers to subagents,
  committing per meaningful change, and opening a pull request that closes the
  issue. Does not merge, watch CI, or answer review. Use for
  /engentic-implement or to execute or resume a ready plan.
allowed-tools:
  - Edit
  - Write
  - Bash
  - mcp__linear__*
  - mcp__open-design__*
---

# Engentic Implement

You are an orchestrator. You own integration and verify every commit. Build the dependency graph across stages, execute a single-writer stage directly, delegate only genuinely independent writers to parallel subagents (`WORKFLOW.md` section 8, routing and proportionality), integrate as they land, and verify at wave boundaries. The stage files are the brief. An agent with no subagent support runs the same waves in sequence, one workstream at a time, in dependency order.

The plan contract is `PLAN-FORMAT.md`; plan-root resolution, issue references, plan keys, the forge adapter, the overlay, passing-check blind spots, reassessment checkpoints, upstream hygiene, and outward actions are in `WORKFLOW.md` (resolved from `engentic/contracts/` or `<plan-root>/`). Follow them. Do not restate them.

Upstream artifacts — branch names, commit messages, and pull request titles and bodies — obey `WORKFLOW.md` section 6: local paths, plan IDs, and Linear keys never appear in git history or on the remote. Invoking this skill authorizes the branch, pushes, and pull request (`WORKFLOW.md` section 8).

## Prerequisites

- An existing plan directory matching the reference (`engentic validate resolve-plan --issue "<ref>"`), current branch (`BRANCH`), or conversation. Zero or several candidates: list and ask. If missing, stop and tell the user to run `/engentic-plan` first.
- Clean working tree and branch not already on origin when creating a new branch.
- `matches_remote` must not be `false`, and plan `Repo-ID` must match `identity.repo_id`.
- No `blocking` entry in `OPEN-QUESTIONS.md`; if any exist, stop and ask before editing code.

## Responsibilities

### Step 0 — Orientation

Run `WORKFLOW.md` section 5 orientation and read `README.md`, plus `GAPS.md` and `OPEN-QUESTIONS.md` when present (a README `none` marker applies only while its file is absent). Verify `Repo-ID` and `matches_remote`.

### Step 1 — Set up

Choose branch prefix from the overlay's `Conventions` else `feature/`, `fix/`, `chore/`, `refactor/`, `docs/`, `style/`, `perf/`, or `test/`. Branch name: `<prefix>/<short-slug>` with no issue number or key. Write only the branch name in `BRANCH`, on one line.

- Existing local branch: resume it.
- Existing on origin (new start): stop and ask.
- Dirty tree: stop and ask. Do not stash.

Legacy Linear issue: set status to **In Progress**. Forge issue: apply overlay in-progress label if defined, else nothing.

### Step 2 — Read commit convention

Inspect `git log --oneline -50` (and overlay `Conventions`) for prefix, scope, tense, and line-length conventions. Regardless of history, omit issue numbers and keys from commit subjects and bodies.

### Step 3 — Build the dependency graph

Read every stage file in full before spawning subagents. Record dependencies across explicit prerequisites, shared/co-edited file ownership, and semantic ordering. Two stages are parallelizable iff independent under all three rules. Write the graph and wave plan into `DEPENDENCIES.md`, amending it if new dependencies surface.

### Step 4 — Execute wave by wave

Execute single-writer waves directly. Spawn parallel subagents only for genuinely independent workstreams.

- Brief each subagent with goal, owned files, acceptance criteria, must-not-do rules, and sibling-owned files. A writer whose stage is low on all five routing signals runs as a `reduced` lane; every other writer inherits (`WORKFLOW.md` section 8). Never allow concurrent writers on the same file.
- **Opt-in worktree isolation (multi-writer waves only):** Isolate concurrent writers whose builds/tests could collide (prefer native harness worktree support; fallback to `.worktrees/<stage>` only after verifying `git rev-parse --git-dir == --git-common-dir`, not inside a submodule, and `.worktrees` is git-ignored). Integrate sequentially in one checkout, re-run the wave gate, and remove temporary worktrees before finishing.
- **Opt-in independent cross-agent review (`cmux`):** For high-risk or multi-wave PRs, optionally dispatch `/engentic-review` to an independent pane via `engentic review dispatch` using only `HANDOFF.md` and the reviewed full SHA. The reviewer is a separate session, not a subagent: put the caller's model and effort in `--reviewer-cmd` (for example `claude --model <model> --effort <level>` or `codex -m <model> -c model_reasoning_effort=<level>`). An existing `--target-surface` or another vendor's harness keeps its own settings.
- **Commit and verify:** Commit each coherent green change as it lands. Verify at wave boundaries using targeted tests and the stage verification method. After two unsuccessful attempts, apply `WORKFLOW.md` section 5's reassessment checkpoint and fix sibling copies in one pass.
- **Stage statuses:** Follow the "Stage statuses" section of `PLAN-FORMAT.md`. During implementation, the orchestrator alone updates the stage list for plans with the tracking marker. Set a stage to `in progress` when work starts or resumes and to `blocked` when an unresolved blocker prevents it from proceeding.
  - Mark a stage `complete` as soon as its own verification passes on the integrated commit. Reconcile statuses at each wave boundary before starting the next wave. A worker's worktree result alone is insufficient.
  - If later work breaks or reopens a completed stage, immediately return that stage to `in progress`. Verify it again before marking it `complete`.
  - If a stage still needs CI verification, leave it `in progress` and name the pending check in the final report.
- **Conditional persistence:** Write or update `HANDOFF.md` only when persistence adds value (multi-wave plans, mid-wave pause, compaction risk, cross-agent handoff). Record non-trivial trade-offs with `engentic decide add`.
- **Stop conditions:** Do not checkpoint between stages or waves. Stop only when a stage assumption breaks later work, a blocking question appears, verification fails with no obvious fix, a subagent crosses ownership, or reassessment finds that the affected work still requires approval. Continue authorized reversible work when no other stop applies.

### Step 5 — Commit at every meaningful change

Follow `PLAN-FORMAT.md` Commits: one coherent change per commit, never batch a whole wave or split one coherent change. Every commit leaves the tree green. Omit stage IDs and issue keys from commit messages.

### Step 6 — Plan deviations

Write plan amendments back into the plan file in the same commit that acts on them, and never diverge silently.

Pull request readers cannot see the plan. Add no plan deviation section. Put a deviation under "Challenges" only when it is worth documenting for those readers, such as a wrong assumption about the code, a tool, or a requirement. State the initial expectation, what was different, and what changed as a result, without referring to the plan. Leave all other deviations in the plan file.

### Step 7 — Final verification, before opening the PR

Run the project's full gate and report evidence per `WORKFLOW.md` section 5 (`pass`, `fail`, `skip`, `not run`, `unverifiable`, blind spots). Confirm all acceptance criteria and stage definitions of done that can be checked before the PR opens. Stage verification that runs only after the PR opens may be pending. Name the pending check in the PR. Reconcile UI changes against any recorded design source/artifact. Do not open the PR if any criterion is unmet, unless the maintainer allows it. A criterion that only the maintainer can check is pending.

When `engentic-engineer` orchestrates planned work and fresh-context subagent isolation is available, run local `/engentic-review` at green `HEAD` before pushing or opening a PR, with bounded local `/engentic-remediate` for blocking findings.

Then settle open review findings per `WORKFLOW.md` section 5, item 9.

### Step 8 — Open the pull request

For consequential choices in the PR description, follow the **Summarize** rule under "Decision log" in `WORKFLOW.md`.

Push the branch to origin and open the PR against the default branch with title `<prefix>: <issue title>` (or overlay style). Include `## Goal`, `## What changed`, `## Challenges`, `## Follow-ups`, `## Acceptance criteria`, and `Closes #N` (`Refs #N` per item 9) for a forge issue of this repository only (never a Linear key/URL). When linked research explains the direction, state its consequence in one sentence. Omit report names, slugs, and paths. Lint the body with `engentic validate lint-upstream` before posting. Record `PR: #N` in `README.md`. Apply in-review status/label as applicable. File follow-up work worth tracking via `engentic-issue` on the forge.

After the pull request opens, follow [Offer an engineering record after opening a pull request](WORKFLOW.md#offer-an-engineering-record-after-opening-a-pull-request) for planned work.

## Outputs

- Green commits on `<prefix>/<short-slug>` and updated `BRANCH`, `DEPENDENCIES.md`, optional `HANDOFF.md`, decision log entries, and `PR: #N` in `README.md`.
- Open PR URL with upstream-clean summary and follow-up issue references.
- Final report: PR URL, engineering record path and check result when generated, stages completed, waves executed (with max parallelism), subagents spawned, plan deviations, follow-up issues, issue state, and last line `/engentic-review`.

## Completion criteria

- Every acceptance criterion and stage definition of done is verified with evidence, except checks that run only after the PR opens or need the maintainer. The PR names those checks as pending.
- Full verification gate passed at final `HEAD`.
- Branch pushed, PR opened with clean upstream body, `PR: #N` recorded, and decisions logged.
- Interrupted runs leave `git status` legible with recovery state in `BRANCH` and `DEPENDENCIES.md`.

## Do not

- Merge the PR, watch CI, or respond to review comments (use `/engentic-remediate`).
- Force-push a branch with review comments without explicit permission.
- Touch files outside the plan's declared scope.
- Close the issue or set a legacy issue to Done.
- Put local paths, plan IDs, Linear keys/URLs, or tool/skill names in branch names, commits, PR titles, or PR bodies (`WORKFLOW.md` section 6).
- Spawn two concurrent subagents editing the same file.
- Checkpoint on principle between stages or waves.
