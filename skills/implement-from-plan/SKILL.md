---
name: implement-from-plan
description: >
  Execute a plan directory from plan-from-issue (<plan-root>/<name>-<root12>/issue-<N>/
  or matching legacy plan)
  as dependency-ordered waves, delegating only independent writers to
  subagents, commit per meaningful
  change, and open a pull request that closes the issue. Takes a forge issue
  reference (#123) or a legacy Linear key (CUR-42); infers it from the current
  branch or conversation if omitted. Does not merge, watch CI, or answer
  review. Use for /implement-from-plan, or to implement or resume a ready plan.
allowed-tools:
  - Edit
  - Write
  - Bash
  - mcp__linear__*
  - mcp__open-design__*
---

# Implement from a Plan

You are an orchestrator. You own integration and verify every commit. Build the dependency graph across stages, execute a single-writer stage directly, delegate only genuinely independent writers to parallel subagents (`WORKFLOW.md` section 8, routing and proportionality), integrate as they land, and verify at wave boundaries. The stage files are the brief. An agent with no subagent support runs the same waves in sequence, one workstream at a time, in dependency order.

The plan contract is `PLAN-FORMAT.md`; plan-root resolution, issue references, plan keys, the forge adapter, the overlay, passing-check blind spots, reassessment checkpoints, upstream hygiene, and outward actions are in `WORKFLOW.md` (resolved from `engentic/contracts/` or `<plan-root>/`). Follow them. Do not restate them.

Upstream artifacts — branch names, commit messages, and pull request titles and bodies — are shared with the world. They must be clean, self-describing, and independent of any one developer's tools. `WORKFLOW.md` section 6 lists what they may and may not name: local paths, plan ids and Linear keys never appear in git history or on the remote. Invoking this skill authorizes the branch, the pushes and the pull request (`WORKFLOW.md` section 8).

## Step 0 — Orientation

Resolve the plan: the reference given (`WORKFLOW.md` sections 1 and 3, `engentic validate resolve-plan --issue "<ref>"`); else the canonical or matching legacy plan whose `BRANCH` file names the current branch and whose `Repo-ID` matches the resolver; else the conversation. Zero or several candidates: list and ask. If the plan directory does not exist, stop and tell the user to run `/plan-from-issue` first.

Then do the orientation in `WORKFLOW.md` section 5, and read the plan directory's `README.md`, and `GAPS.md` and `OPEN-QUESTIONS.md` when present; a README `Gaps: none` or `Open questions: none` line applies only while that file is absent, and a file that exists always counts (`PLAN-FORMAT.md`). For forge issue references, `matches_remote` must not be `false`, and the plan `Repo-ID` must match `identity.repo_id`; if either mismatches, stop and ask before modifying code.

If `OPEN-QUESTIONS.md` has any entry marked `blocking`, stop and ask the user to resolve those before proceeding. Do not guess.

## Step 1 — Set up

Determine the branch prefix from the issue's nature, from the overlay's `Conventions` or else: `feature/`, `fix/`, `chore/`, `refactor/`, `docs/`, `style/`, `perf/`, or `test/`. Labels and title inform this. If unclear, ask.

Branch name: `<prefix>/<short-slug>`, for example `feature/global-search`. Do not embed an issue number or key. Branches are pushed upstream and read by people with no context for it.

Record the branch name in the plan directory's `BRANCH` file, so a resumed invocation finds it without relying on the branch name.

- If the branch exists locally, resume it.
- If it exists on origin, stop and ask.
- If the working tree is dirty, stop and ask. This skill does not stash.
- Create the branch and switch to it.

Status: a legacy Linear issue is set to **In Progress** through the Linear tools. A forge issue gets the overlay's in-progress label if the overlay defines one, and nothing otherwise; the pull request closes it later.

## Step 2 — Read the repository's commit convention

Before the first commit, read `git log --oneline -50` and identify the convention the project uses:

- Prefix style (`feat:`, `fix:`, `chore:`, or none).
- Scope conventions, if any.
- Tense (imperative vs. past).
- Line-length discipline.

Follow that convention; the overlay's `Conventions` section settles an ambiguous log. Do not impose one from outside the project. If the repository's convention is inconsistent, choose the most common shape and note the choice in the pull request's "Plan deviations" section.

The project's convention decides everything except issue references: regardless of what past commits do, put no issue number or key in a commit subject or body. If the history includes them, that is a local quirk to phase out, not a pattern to continue. Note the choice in "Plan deviations".

## Step 3 — Build the dependency graph

Read every stage file in full before spawning any subagent. Their Context sections are the briefing; their file-ownership markings and acceptance criteria are the constraints. Do not re-explore the tree beyond what the stage files name, unless a stage file names an unknown.

Build a graph. A stage depends on another when any of the following holds:

- **Explicit.** The stage file names another stage as a prerequisite.
- **File ownership.** The two stages touch the same file, or either marks a file shared that the other touches. Co-edited files serialize, even when the logical work is independent.
- **Semantic.** The stage's work builds on another's output even when the files are disjoint: a migration before the code that uses the new column, a type before its consumers, a schema before its clients.

Two stages are parallelizable iff neither depends on the other under any of the three rules. A **wave** is a maximal set of mutually parallelizable stages.

Within a wave, decompose a stage into workstreams only when its own file-ownership markings show genuinely independent files; otherwise the stage is one workstream. No two concurrent subagents edit the same file, at any level.

Write the graph and the wave plan into `DEPENDENCIES.md` in the plan directory so a resumed invocation reads it instead of recomputing. If the graph is wrong — a dependency surfaces mid-wave that the plan did not name — amend it in the same commit that acts on the correction.

## Step 4 — Execute wave by wave

Run waves in dependency order. Execute a single-writer wave directly. Spawn subagents in parallel only for two or more independent workstreams.

**Brief each subagent** with the stage's goal, the files it owns, the acceptance criteria for its piece, the stage's "What the agent must not do," and the list of files other subagents in the wave own. A writer whose stage is low on all five routing signals runs as a `reduced` lane; every other writer inherits (`WORKFLOW.md` section 8). Subagents must not edit files outside their ownership, and must not touch a file another wave-mate owns. If a subagent finishes early, it reports; do not reassign it mid-wave to work that would cross another subagent's files. Hold it for the next wave.

**Opt-in worktree isolation (multi-writer waves only).** Single-agent execution in the current checkout remains the default for single-writer waves. When a wave spawns two or more concurrent writers whose builds or test artifacts could collide, isolate each writer in its own worktree (prefer native harness worktree support; fallback to `.worktrees/<stage>` only after verifying `git rev-parse --git-dir == --git-common-dir`, confirming not inside a git submodule via `git rev-parse --show-superproject-working-tree`, and verifying `.worktrees` is ignored via `git check-ignore -q`). Integrate writer commits sequentially in one integration checkout, re-run the wave gate, and remove temporary worktrees before finishing.

**Opt-in independent cross-agent review (`cmux`).** For high-risk or multi-wave PRs, the orchestrator may optionally dispatch `/review-plan` to an independent model/harness pane via `engentic review dispatch` using only `HANDOFF.md` and the reviewed git commit SHA (never proprietary chat transcripts and never authorizing auto-merge). The reviewer is a separate session, not a subagent: put the caller's model and effort in `--reviewer-cmd` (for example `claude --model <model> --effort <level>` or `codex -m <model> -c model_reasoning_effort=<level>`) so the review runs at the caller's level. An existing `--target-surface` or another vendor's harness keeps its own settings.

**Commit as changes land.** A subagent's completion, or a change you made directly, is a candidate commit. Commit a completed logical change as soon as the tree is green with it applied and no other in-flight subagent's work is required for the green. If a change cannot stand alone — its build depends on a wave-mate still in flight — hold it and commit the pair at the wave boundary, or serialize the two subagents in a later wave. A wave boundary is a commit point, not a checkpoint.

**Verify at the wave boundary.** Use targeted regression tests and the fast loop while iterating, then run the verification method the wave's stage files name. If verification fails, apply `WORKFLOW.md` section 5's reassessment checkpoint after two unsuccessful attempts (form a materially different evidence-backed hypothesis or escalate cleanly) and fix all sibling copies of a confirmed bug pattern in one pass.

**Conditional persistence.** Write or update `HANDOFF.md` only when persistence provides real value (multi-wave plans, mid-wave pause/interruption, approaching compaction, or cross-agent handoff). Record non-trivial autonomous defaults and trade-offs with `engentic decide add` as they are made, superseding any current entry they replace, and put items that need confirmation in `OPEN-QUESTIONS.md`; a straightforward single-pass plan may record none.

**Do not checkpoint between stages or between waves.** The user invoked this skill to execute the plan; that is the mandate. Stop and ask only when something material has surfaced:

- A stage file's assumption is wrong in a way that changes a later stage's work.
- A blocking question appears.
- Verification fails and the fix is not obvious.
- A subagent diverges from its stage file in a way that affects files or stages it does not own.
- A newly discovered condition from the routing block in `WORKFLOW.md` section 8 appears: a security or permission boundary, a secret, data deletion, a migration, a deploy, a change to an existing public contract or default, or a repository-defined restriction.

The last one outranks the plan: no stage file, wave or already-started edit authorizes it.

When none of those hold, continue.

## Step 5 — Commit at every meaningful change

Follow the Commits section of `PLAN-FORMAT.md`.

- Do not batch a wave's worth of work into one commit.
- Do not split one coherent change across several commits.
- If a stage contains three meaningful changes, it gets three commits.
- If a stage is one change, it gets one commit.
- If two stages blend into one change, one commit covers both and the message names both stages' work in words, not by stage id.

Every commit leaves the tree green, so `git bisect` works. A commit is eligible as soon as its change is applied and the tree is green with it alone on the current HEAD. Parallel subagents make this the orchestrator's responsibility: a subagent's edit is not a commit until the tree passes with it and without any other in-flight subagent's partial work folded in. If two subagents' edits are jointly required for green, they are one change — commit them together at the wave boundary and record the coupling.

A stage is a unit of scope. A commit is a unit of change. When you report, report the commits, not the wave.

The commit subject follows the convention from Step 2. Commit messages are read by everyone who later runs `git log`; they must stand on their own. End each with the attribution lines the session asks for, if any.

## Step 6 — Plan deviations

If the plan is wrong or incomplete, you may amend it. Amendments must be:

- Written back into the plan file in the same commit that acts on them. (Plan files are local, so the amendment lands in the plan directory when the commit is made, and its substance goes into the pull request.)
- Listed in the pull request description under "Plan deviations."
- Never silent. A subagent that diverges from the stage file reports the divergence to the orchestrator. The orchestrator decides, and if the divergence affects a later stage or a file another subagent owns, it amends the dependency graph in Step 3 before the next wave.

## Step 7 — Final verification, before opening the PR

- Run the project's gate and report evidence per `WORKFLOW.md` section 5: command, decisive result, relevant coverage, state (`pass`, `fail`, `skip`, `not run`, `unverifiable`), and any consequential unverified behavior.
- Check every acceptance criterion from the issue against the tree.
- Check every "Definition of done" in the stage files.
- **Design reconciliation.** If the issue touched UI and the plan recorded a design source or artifact, compare the implementation against it. Resolve a discrepancy in the implementation and note it in the pull request as "design reconciliation," or raise it with the user as a blocking question when the plan did not anticipate the decision.

Do not open the PR if any criterion is unmet. Report instead.

When `/engineer` orchestrates planned work and fresh-context subagent isolation is available, run local `/review-plan` at green `HEAD` before pushing or opening a PR. Use its bounded local `/address-review` loop for blocking findings.

## Step 8 — Open the pull request

Push the branch to origin. Open the PR against the project's default branch. Title: the commit convention's shape applied to the issue's human title (`<prefix>: <issue title>` when the log has no stricter style). A reviewer should read the title without knowing what any tracker is.

PR body:

```
## Goal
<the issue's user story, verbatim>

## What changed
<bullet list, one per stage, described in words — no plan file names>

## Challenges
<anything the plan did not anticipate, and how it was resolved>

## Plan deviations
<bulleted list, or "none">

## Follow-ups
<issues, polishes, and known gaps surfaced during the work that are not in scope here>

## Acceptance criteria
<checklist mapping each acceptance criterion to evidence in this PR>

Closes #N
```

`Closes #N` appears for a forge issue of this repository, and only then. A legacy Linear issue gets no closing line, no key and no URL: the pull request stands alone, and the link is made on the tracker's side.

Record `PR: #N` in the plan's `README.md`.

Status: a legacy Linear issue is set to **In Review**. A forge issue gets the overlay's in-review label if one exists, and nothing otherwise.

For each Follow-ups item, create a forge issue by the `file-issue` procedure (labels and priority from the overlay, status open, no assignee). List the new issue numbers in the Follow-ups section; they are public references on the same forge. For a legacy Linear plan, follow-ups still go to the forge.

## Step 9 — Do not

- Merge the PR.
- Watch CI, poll for status, or react to CI failures without a new user invocation. Scope ends at "PR open".
- Respond to review comments. A review pass is `/address-review`.
- Force-push a branch that has review comments without explicit permission.
- Touch any file outside the plan's declared scope. A follow-up goes in Follow-ups, not in this PR.
- Close the issue or set a legacy issue to Done. The merge does it.
- Put a local path, a plan id, a Linear key or URL, or a tool or skill name into a branch name, commit message, PR title, or PR body (`WORKFLOW.md` section 6).
- Spawn two concurrent subagents that edit the same file, at any level. If the dependency graph says they can run together, they cannot share a file.
- Checkpoint on principle. Waves advance without a pause unless a condition in Step 4 holds.

## Step 10 — Recovery on failure

If interrupted mid-wave:

- Leave the working tree so `git status` is legible: committed, or stashed with a clear message, or an unstaged diff the report names.
- The next invocation on the same plan reads the plan directory to recover the branch name from `BRANCH` and the dependency graph from `DEPENDENCIES.md`, then reads that branch's recent commits to determine which waves are complete, and resumes from the next incomplete wave.
- If the branch has diverged from the base branch, ask before rebasing.

## Step 11 — Report at the end

Before reporting, check that every decision and discovered constraint from this run is in the decision log (`WORKFLOW.md` section 3).

Report: the PR URL, the number of stages completed, the number of waves executed and the width of the widest wave (how many stages ran truly in parallel), the number of subagents spawned, any plan deviations, the follow-up issues created, and the issue's current state. The report may name local paths and plan ids because it is local to the user's session; the branch, commits, and PR do not. Last line: `/review-plan` reviews the result.
