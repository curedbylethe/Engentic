---
name: implement-from-plan
description: >
  Execute a plan directory from plan-from-issue (<plan-root>/<host>/<owner>/<repo>/PR-<N>/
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

Own integration. Run single-writer stages directly. Delegate only independent writers and verify each wave.

Follow `WORKFLOW.md` for orientation, resolution, verification, routing and upstream actions. Follow `PLAN-FORMAT.md` for artifacts and commits. Resolve both from `agent-kit/contracts/` or the plan root.

## Step 0 — Orientation

Resolve the plan: the reference given (`WORKFLOW.md` sections 1 and 3, `scripts/validate-workflow.py resolve-plan --remote "$(git remote get-url origin)" --issue "<ref>"`); else the canonical or matching legacy plan whose `BRANCH` file names the current branch and whose `Repo:` normalizes to the canonical identity of `git remote get-url origin`; else the conversation. Zero or several candidates: list and ask. If the plan directory does not exist, stop and tell the user to run `/plan-from-issue` first.

Apply `WORKFLOW.md` section 5. Read the plan README, gaps and open questions under `PLAN-FORMAT.md` artifact precedence. For a forge issue, require `matches_remote: true` and a matching plan `Repo:` before editing. Stop and ask on any mismatch or blocking question.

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

Read `git log --oneline -50` for the prefix, scope, tense, and line length. Use the overlay to settle ambiguity, or use the most common form and note the choice in the pull request. Apply `WORKFLOW.md` section 6 to branch names, commits and the pull request.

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

**Brief each subagent** with the stage's goal, the files it owns, the acceptance criteria for its piece, the stage's "What the agent must not do," and the list of files other subagents in the wave own. Subagents must not edit files outside their ownership, and must not touch a file another wave-mate owns. If a subagent finishes early, it reports; do not reassign it mid-wave to work that would cross another subagent's files. Hold it for the next wave.

**Opt-in worktree isolation (multi-writer waves only).** Single-agent execution in the current checkout remains the default for single-writer waves. When a wave spawns two or more concurrent writers whose builds or test artifacts could collide, isolate each writer in its own worktree (prefer native harness worktree support; fallback to `.worktrees/<stage>` only after verifying `git rev-parse --git-dir == --git-common-dir`, confirming not inside a git submodule via `git rev-parse --show-superproject-working-tree`, and verifying `.worktrees` is ignored via `git check-ignore -q`). Integrate writer commits sequentially in one integration checkout, re-run the wave gate, and remove temporary worktrees before finishing.

**Opt-in independent cross-agent review (`cmux`).** For high-risk or multi-wave PRs, the orchestrator may optionally dispatch `/review-plan` to an independent model/harness pane via `adapters/cmux/dispatch-review.py` using only `HANDOFF.md` and the reviewed git commit SHA (never proprietary chat transcripts and never authorizing auto-merge).

**Wave gate.** Use targeted checks while iterating and run the wave's verification before its commits. Apply `WORKFLOW.md` section 5 to failures and evidence.

**Conditional persistence.** Write or update `HANDOFF.md` only when persistence provides real value (multi-wave plans, mid-wave pause/interruption, approaching compaction, or cross-agent handoff). Write `DECISIONS.md` (with `[confirm]` items first) only when non-trivial autonomous defaults or trade-offs occurred; omit both for straightforward single-pass plans.

**Do not checkpoint between stages or between waves.** The user invoked this skill to execute the plan; that is the mandate. Stop and ask only when something material has surfaced:

- A stage file's assumption is wrong in a way that changes a later stage's work.
- A blocking question appears.
- Verification fails and the fix is not obvious.
- A subagent diverges from its stage file in a way that affects files or stages it does not own.
- A newly discovered condition from the routing block in `WORKFLOW.md` section 8 appears: a security or permission boundary, a secret, data deletion, a migration, a deploy, a change to an existing public contract or default, or a repository-defined restriction.

The last one outranks the plan: no stage file, wave or already-started edit authorizes it.

When none of those hold, continue.

## Step 5 — Commit at every meaningful change

Follow `PLAN-FORMAT.md`. Commit each verified coherent change as it lands. If changes need each other to pass, commit them together and record the coupling. Keep partial parallel work out of commits. Preserve required attribution.

## Step 6 — Plan deviations

If the plan is wrong or incomplete, you may amend it. Amendments must be:

- Written back into the plan file in the same commit that acts on them. (Plan files are local, so the amendment lands in the plan directory when the commit is made, and its substance goes into the pull request.)
- Listed in the pull request description under "Plan deviations."
- Never silent. A subagent that diverges from the stage file reports the divergence to the orchestrator. The orchestrator decides, and if the divergence affects a later stage or a file another subagent owns, it amends the dependency graph in Step 3 before the next wave.

## Step 7 — Final verification, before opening the PR

- Run the repository gate and report evidence per `WORKFLOW.md` section 5.
- Check every issue acceptance criterion and stage definition of done.

- **Design reconciliation.** If the issue touched UI and the plan recorded a design source or artifact, compare the implementation against it. Resolve a discrepancy in the implementation and note it in the pull request as "design reconciliation," or raise it with the user as a blocking question when the plan did not anticipate the decision.

Do not open the PR if any criterion is unmet. Report instead.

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

Report: the PR URL, the number of stages completed, the number of waves executed and the width of the widest wave (how many stages ran truly in parallel), the number of subagents spawned, any plan deviations, the follow-up issues created, and the issue's current state. The report may name local paths and plan ids because it is local to the user's session; the branch, commits, and PR do not. Last line: `/review-plan` reviews the result.
