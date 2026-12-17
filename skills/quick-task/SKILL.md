---
name: quick-task
description: >
  Plan and implement a small task in one pass: a forge issue (#123), a legacy
  Linear key (CUR-231), or free text that fits one pull request and a bounded
  scope. Records the assumed scope under
  <plan-root>/<name>-<root12>/FASTLANE/ (or legacy FASTLANE/ for Linear
  and matching existing notes), does
  the work, runs the repository's gate, commits, and opens the pull request.
  Stops and hands off to plan-from-issue the moment the work grows past the
  size gate. Use for /quick-task, or when the user says a task is small,
  simple, or quick, "just do this", "small fix", or asks for an issue to be
  done without a full plan.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Edit
  - Write
  - Bash
  - mcp__linear__*
---

# Quick Task

Plan and implement in one invocation, for work that fits one PR and one sitting.

The thing you are protecting is the user's trust that "quick" means quick. A silent overrun that ships a half-designed API is worse than stopping at minute two. So the size gate comes before the first edit, and escalation is a normal successful outcome, not a failure.

The shared contract is `WORKFLOW.md` (plan-root resolution, issue references, plan keys, the forge adapter, the overlay, passing-check blind spots, reassessment checkpoints, upstream hygiene, outward actions; resolved from `engentic/contracts/` or `<plan-root>/`). Follow it; do not restate it. Invoking this skill authorizes the branch, the push and the pull request.

## Step 0 — Orientation

Do the orientation in `WORKFLOW.md` section 5: the rules file, `README.md`, the overlay, and the gate. The rules file is the real gate in a repository: it names the verification commands, the dependency discipline, the toolchain, and usually a rule that a change is not finished until the documents it made wrong agree with it. Read the testing documentation for what CI actually runs, and the architecture documentation only when the task crosses a module boundary. Read decision records, budgets, known-gaps and design documents only when the task touches them.

Resolve the canonical plan and fast-lane paths for the current repository via `WORKFLOW.md` sections 0 and 3 (`engentic validate resolve-plan`).

If a plan directory exists for the issue (canonical `<plan-root>/<name>-<root12>/issue-<N>/`, matching legacy flat plan, or `PR-<LINEAR-KEY>/`), stop: it already has a full plan or a finished attempt. Use `/implement-from-plan` instead.

If the fast-lane scope note already exists for this task, read it, run the Step 1 open-pull-request check for a forge issue, and resume from the step it stopped at instead of rewriting it.

## Step 1 — Resolve the task

- **Forge issue** (`#123`, `owner/repo#123`, a URL) — read it through the adapter. Record title, description, acceptance criteria, labels, and open dependency relations.
- **Linear key** (legacy, `CUR-231`) — read it through the Linear tools. Record the same things.
- **Free text** — use the user's words as given. Ask only if the goal is genuinely ambiguous. Otherwise state your reading in the scope note and proceed.

Resolve the scope-note path via `WORKFLOW.md` section 3 (`engentic validate resolve-plan --lane fastlane`): `issue-<N>.md` for a forge issue, `<kebab-slug>.md` for free text under `<plan-root>/<name>-<root12>/FASTLANE/`, or `<LINEAR-KEY>.md` for legacy Linear. Stop if `matches_remote` is `false`. When resuming, compare `Repo-ID` with `identity.repo_id`.

For a forge issue, search the open pull requests that reference it through the adapter (`WORKFLOW.md` section 2), and read their titles and bodies for the issue reference. Report every match and stop to ask before planning, editing, or branching. Free-text and legacy Linear tasks skip this check.

## Step 2 — Size gate (before any edit)

Explore just enough to estimate: grep the symbols the task names, read the modules you expect to touch, check `git log --oneline -20 -- <files>`. Then test the task against every line. The routing rule is the routing block in `WORKFLOW.md` section 8. A task fits this lane only if all hold:

- **One area.** One module, package or service, or the docs, or the build and CI tooling. A code change plus the doc lines that describe it, or its own test file, is still one change; two unrelated areas are not.
- **Bounded scope.** Every file the task touches can be named before editing, each in the scope note, and the change is one coherent edit. File count is a signal, not a threshold.
- **Nothing security-sensitive or irreversible.** Authentication, authorization, secrets, permissions, data deletion, migrations and deploys escalate.
- **No new contract.** No new public type or function that another module consumes across the repository's stated boundaries, no new command, key binding, config key, CLI flag, endpoint, event, schema or migration. Changing an existing public contract, including a documented default another module, test or API relies on, is the same stop.
- **No visual or interaction design decision** — a new screen, widget, layout, focus rule or key map someone must judge. If the repository keeps a design model, it is out.
- **No dependency or toolchain change.** No new dependency, no version edit in a manifest, no lockfile line, no toolchain or language-version pin. A pin the repository documents as load-bearing stays untouched.
- **No change to the repository's layering rules.** Whatever `AGENTS.md` says may not depend on what, still holds; the repository's boundary check is what proves it, and it only reports it.
- **Nothing CI cannot run**: not a self-hosted job, not a live-service suite, not a platform the repository has no CI leg for, not a manual check.
- **No performance- or memory-relevant change** where the repository declares a budget — startup, idle memory, latency, binary size. A regression there is not a fact this lane can establish.
- **No version bump and no release work**: not the manifest version, not a generated changelog, not a tag, not an install pin in the README.
- **A known verification target**: the gate, with the fast loop for iteration. If a change is only covered under a feature flag or a configuration matrix, the command that covers it is named.
- **Testable acceptance criteria**, with no open product decision.
- **Nothing on the overlay's `Escalate` list.**

If the repository's rules say a change is not finished until the documents it made wrong are corrected, that is not an exception: the documents belong in the scope note from the start.

If any line fails, **stop before touching the tree**. Report the evidence — the file, the grep hit, the missing decision — and name the lane: `/plan-from-issue <reference>` then `/implement-from-plan` for an issue, or a narrowed scope for free text. Do not implement the part that fits and leave the rest; a partial lane is worse than none.

If the estimate is borderline — at the edge of a bounded scope, or one area you could not read confidently — say so before starting, name what would trigger escalation, and get a go-ahead.

A gate line you judge acceptable anyway gets written in the scope note with the reason. Two exceptions is itself a signal to escalate. An exception never covers a hard stop: the stops in `WORKFLOW.md` section 8 and the overlay's `Escalate` list hold whatever the note says.

## Step 3 — Write the scope note

One file, at the resolved fast-lane path (`<plan-root>/<name>-<root12>/FASTLANE/<name>.md`, or matching legacy path per `WORKFLOW.md` section 3). Under a screen:

```md
# <task>
Repo-ID: <40-hex identity>
Repo: <origin URL | none>
Source: <resolver's issue_header for forge issues | Linear key | user request>
Assumed scope: <one paragraph — what changes, where>
Files: <named list>
Acceptance: <checkable statements>
Verification: <commands>
Gate exceptions: <none | line + why>
Lane: quick-task
```

The note is the definition of "small". Every file you later touch is already listed in it. An addition is an escalation trigger, not an edit to the note.

## Step 4 — Implement

Do the work yourself. This lane is too small to pay the coordination cost of subagents. If the work needs a designer, a new public API, or parallel writers, the gate was wrong — go to Step 6 instead of improvising.

Follow the rules file, the overlay's `Review rules`, and the surrounding code. Where the repository forbids a construct, pins a runtime policy, names a logging rule or documents a defect to route around, those rules apply to this change exactly as they would to a full plan.

Touch only the listed files. Match the surrounding naming, module docs and language-edition style; add no abstraction, option, or config the task did not ask for. A non-trivial branch, loop, or parser leaves one small test beside the code, in the layer the testing documentation describes for that module.

## Step 5 — Verify and ship

1. Run the verification from the scope note — targeted regression tests (including boundary/failure cases) and the fast loop while iterating, then the full gate before the first commit. If it fails, fix the cause (after two unsuccessful attempts, apply `WORKFLOW.md` section 5's reassessment checkpoint before continuing or escalating). If the fix needs files outside the note, go to Step 6. Report evidence per `WORKFLOW.md` section 5 (distinguishing `pass`, `fail`, `skip`, `not run`, and `unverifiable`, naming consequential unverified behavior only without low-risk boilerplate). Omit `HANDOFF.md` and `Decisions` on straightforward single-pass tasks; add a `Decisions:` note only when a non-trivial autonomous default was chosen.
2. Branch `<prefix>/<short-slug>`, no issue reference. Take the prefixes from the overlay or from the branches the repository already uses (`feature/`, `fix/`, `chore/`, `refactor/`, `docs/`, `perf/`, `test/`, `build/`, `ci/`). If the tree is dirty or the branch exists on origin, stop and ask. Write the branch name to the scope note's `Branch:` line.
3. Commit per meaningful change, in the convention `git log --oneline -50` shows. Body says what changed and why. No issue number or key in a commit.
4. Open the PR through the adapter: title in the commit convention's shape; body with Goal, What changed, Verification (commands and result), Acceptance criteria (checklist with evidence), Follow-ups, and `Closes #N` for a forge issue of this repository (never a Linear key or URL).
5. Status: a legacy Linear issue is **In Progress** when the branch is created and **In Review** when the PR is open. A forge issue gets the overlay's status labels if defined, and nothing otherwise. Free text skips both.

## Step 6 — Escalate when the task grows

This is the point of the skill. Stop at the first sign, wherever you are:

- A file outside the scope note must change.
- A shared hard stop appears: a security or permission boundary, a secret, data deletion, a migration, a deploy, or a change to an existing public contract or default.
- The gate fails on inspection mid-work: the "one handler" needs a new command and key binding, the fix reaches a public type another module consumes, the change needs the design model, or it lands on a path CI cannot run.
- Verification fails for a reason that needs a design call, a public-contract change, a dependency, or a measurement on a calibrated host.
- A materially better approach appears and the issue does not choose between them.

When it happens:

1. **Leave the tree legible.** Commit completed, green, coherent work on the branch; otherwise report the unstaged diff. Never leave a half-edited public API or a tree that no longer builds.
2. **Append** `## Escalated <date>` to the scope note: the trigger, evidence, completed and remaining work, and `Reason: scope-growth` for bounded growth without a hard stop or trade-off requiring approval under WORKFLOW.md section 8; otherwise `Reason: hard-stop`.
3. **Say it plainly**: the task is bigger than assumed, why, and what is already committed. Recommend `/plan-from-issue <reference>` then `/implement-from-plan` for an issue, or a narrower task for free text. Do not continue without a new instruction. When invoked by `/engineer`, a `Reason: scope-growth` handoff may proceed directly to planning with the scope note and green branch; `Reason: hard-stop` always stops and asks.

Do not widen the scope note to absorb the growth. Growing the note is how a "quick task" becomes an unreviewed feature branch.

## Step 7 — Do not

- Merge, watch CI, or answer review comments. The invocation ends at "PR open". A review pass is `/address-review`.
- Write a plan directory, `GAPS.md`, or stage files; that is the other lane.
- Hand-edit a generated changelog, bump a version, or cut a tag.
- Edit a lockfile to make a build pass. If a documented pin moved, restore it as the repository's rules say and report it.
- Close an issue or set a legacy issue to Done.
- Put a local path, a plan id, a Linear key or URL, or an issue reference other than `Closes #N` in the PR body into a branch, commit, or PR (`WORKFLOW.md` section 6).
- Spawn subagents in this lane.
- Start work before the gate passed and the scope note exists.

## Step 8 — Report

Before reporting, append to the decision log when the task chose between viable approaches, discovered a constraint, or changed something a current entry states (`WORKFLOW.md` section 3); a trivial task appends nothing.

Report what changed and where, the verification commands and result (and any skipped step), the commit count, the PR URL, whether the gate held, and any exception accepted. If you escalated, lead with that.
