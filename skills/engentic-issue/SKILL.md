---
name: engentic-issue
description: >
  Turn a free-text problem, need, or idea into well-formed forge issues
  carrying symptom, codebase-backed reason, kind, priority, and repository
  labels. Files on GitHub or Gitea (never Linear). Writes no code and changes
  no repository file. Use for /engentic-issue or filing tracker issues.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Engentic Issue

Turn loose descriptions into actionable forge issues with both **symptom** and **reason** (why the symptom occurs or what capability is missing, citing file paths and line numbers).

The shared contract is `WORKFLOW.md` (in `engentic/contracts/` or `<plan-root>/WORKFLOW.md`): plan root, canonical repository plan paths (`WORKFLOW.md` section 3), issue references, forge adapter, overlay, and upstream hygiene (`engentic validate lint-upstream`). Follow it; do not restate it. New issues always go to the forge; never file in or search Linear.

## Prerequisites

- A problem, bug, feature idea, or reference content (such as a saved `RESEARCH/` report slug or `engentic-audit` / `engentic-debug` candidates).
- A known target repository (`owner/repo`, URL, or current checkout with forge remote). Otherwise ask once.
- Authenticated forge CLI (`gh` or `tea`) per `WORKFLOW.md` section 2.

## Responsibilities

### Step 0 — Orientation and parsing

Run `WORKFLOW.md` section 5 orientation. Take label taxonomy, priority mapping, title style, and status labels from overlay `Tracker` (else `gh label list` and recent issue titles). Follow `.github/ISSUE_TEMPLATE/` or `.gitea/issue_template/` fields first when present.

Split distinct issues (two bugs in one subsystem fixed together = one issue; bug + feature = two). For vague descriptions, ask for one concrete example or file a spike whose first criterion identifies the cause.

### Step 1 — Find the reason

Search the codebase (spawn read-only `reduced` lane (`WORKFLOW.md` section 8) subagents only for multiple large independent areas). Cite repository file paths and line numbers for the code path causing the bug, missing capability, or suboptimal behavior. If undetermined, write `unknown — needs triage` and add "Identify the reason this occurs." as the first acceptance criterion.

### Step 2 — Classify, label, prioritize, deduplicate

- Kind: `bug`, `feature`, `polish`, `refactor`, `chore`, `docs`, or `test` (`**Kind:** <kind>` plus matching kind label when available).
- Labels: match existing overlay/repo labels; never create labels unasked; note approximate matches or `**Area:** <area>`.
- Priority: overlay mapping else `P0`–`P3` based on reason; record both if disagreeing with user framing.
- Duplicate search: search open and closed issues via `WORKFLOW.md` section 2. On a strong match, report it and ask whether to comment, link as duplicate, or create anyway. Never silently create a duplicate.

### Step 3 — Draft, lint, create, and link

Draft body with `## Reported` (rewritten self-contained description), `## Symptom`, `## Reason`, `## Kind`, `## User story`, `## Acceptance criteria`, and `## Notes`. Title: one line, no trailing period. Lint body with `engentic validate lint-upstream` (`WORKFLOW.md` section 6 — no local paths, Linear keys, or plan IDs).

Create with no assignee and applicable labels.

**Report linkage.** When filing from a saved research report, use its slug and verified target. After each successful create, normalize the returned reference to the report's forge repository and append it once to that report's `Issues:` line in the same namespace. Follow **Report links** in `engentic/contracts/SOURCE-RESEARCH.md`. Keep earlier links on duplicate or later failure. Report pending links if a local write fails after create.

## Outputs

- Created forge issue number(s) and URL(s), title, priority and rationale, labels, duplicate notes, and updated `RESEARCH/<slug>.md` `Issues:` line when linked.
- Final line: `/engentic-plan #N` plans it.

## Completion criteria

- Every created issue carries symptom, verified mechanism or `unknown — needs triage`, kind, priority, and duplicate-check confirmation.
- Body passed `engentic validate lint-upstream`.
- No repository file was modified.

## Do not

- Modify the repository, create a branch, or write production code.
- Paste raw user text into `## Reported` or invent assumptions beyond what was reported.
- Guess causes, invent labels/priorities, create silent duplicates, or create more than five issues in one invocation without asking.
- Put local report paths or slugs as links in issue bodies.
- File in or search Linear.
