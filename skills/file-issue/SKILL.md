---
name: file-issue
description: >
  Turn a free-text problem, need, or idea into tracker issues that carry the
  symptom and the underlying reason, a kind, a priority, and the repository's
  labels. Files on the repository's forge (GitHub or Gitea). Use for
  /file-issue, "file an issue", "log this", "capture this", or a described
  bug, friction, or idea the user wants tracked. Writes no code and changes no
  repository file.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# File an Issue from a Description

You take a loose description and produce forge issues that a planner can
consume. The description may be a bug report, a feature idea, a frustration, a
polish note, or a reference to existing content. Each issue has a symptom, a
reason, a user story, a priority, and the right labels.

The shared contract is `WORKFLOW.md` (in `engentic/contracts/` or `<plan-root>/WORKFLOW.md`, resolved per section 0): plan root, canonical repository plan paths (`WORKFLOW.md` section 3), issue references, the forge adapter, the overlay, upstream hygiene (`engentic validate lint-upstream`). Follow it; do not restate it. New issues always go to the forge. Linear is not used for filing.

The point of this skill is the **reason**, not the restatement. A user who
says "the cursor jumps when I scroll up" has described a symptom. The reason
is "anchor is not preserved across prepend in the list window." The issue
must carry both. An issue that only carries the symptom is a duplicate of the
next report; an issue that carries the reason is actionable.

## Step 0 — Orientation

Do the orientation in `WORKFLOW.md` section 5. From the overlay's `Tracker`
section take the label taxonomy, the priority mapping, the title style and any
status labels. Look for an issue template (`.github/ISSUE_TEMPLATE/`,
`.gitea/issue_template/`); if one exists, its fields come first and the body in
Step 8 follows them.

No overlay and no stated conventions: read the repository's labels
(`gh label list`) and its recent issue titles, and use what they show. Do not
invent a taxonomy.

## Step 1 — Resolve the target repository

- The user named one (`owner/repo`, a URL): use it.
- The working directory is a repository with a forge remote: use it.
- Otherwise ask once and remember it for the session.

Do not guess from the description alone.

## Step 2 — Parse the description into candidates

Decide whether the description holds one issue or several. "The app is slow
and the cursor is buggy and I want themes" holds three.

- Several candidates: two bugs in the same subsystem that would be fixed
  together are one issue; a bug and a feature request are two. Use judgment,
  and if the split is not obvious, propose one to the user before creating.
- Ambiguous description — a vague feeling without a concrete example: ask for
  one concrete example, or, if the user says "file it anyway," create a
  **spike** whose first acceptance criterion is "identify the concrete cause."
  Spikes are legitimate. Do not refuse them.

## Step 3 — For each candidate, find the reason

This is the load-bearing step. The reason is not a restatement of the symptom.
It is a statement of *why the symptom occurs* or *what capability is missing*,
in terms a planner can act on.

1. **Search the codebase.** If the symptom refers to existing behaviour, read
   the code paths involved. Cite file paths and line numbers in the issue body.
   - **bug**: the code path that produces the wrong behaviour.
   - **feature**: the code path that *would* handle it and does not, or the
     module that does not exist yet.
   - **polish**: the code path that produces the suboptimal behaviour.
2. **Cause cannot be determined** from the description and the codebase: do not
   guess. Ask for the missing context, or create the issue with the reason
   marked `unknown — needs triage` and make the first acceptance criterion
   "identify the reason."
3. **Forward-looking symptom** (a feature, a polish idea): the reason is still
   findable. It is the user-facing capability that does not exist. Name it.

Do not use vague reasons like "the UX is bad" or "the performance is
suboptimal." Name the mechanism.

## Step 4 — Classify the issue

- **bug** — existing behaviour is wrong
- **feature** — a capability does not exist
- **polish** — a capability exists but feels bad
- **refactor** — internal structure should change without user-visible effect
- **chore** — maintenance
- **docs** — documentation
- **test** — test coverage

Put the kind in the body as `**Kind:** <kind>`. It also becomes a label when
the repository has a matching kind label (`bug`, `enhancement`, …) or the
overlay says so. It informs the branch prefix the implementer chooses later.

## Step 5 — Assign labels

Match the issue to the labels that exist: the overlay's taxonomy, else
`gh label list`. Choose the best area or epic label and the matching kind
label.

- No label fits cleanly: pick the closest and say in the body that the label is
  approximate; or propose a new label to the user if the issue justifies one.
- The repository has no labels: record `**Area:** <area>` in the body.
- Never create a label unless the user asks. Never leave a label gap silent.

## Step 6 — Determine priority

Use the overlay's priority mapping. Without one, use this scale:

- **P0** — blocks the primary user's daily use
- **P1** — needed for completeness, or a real user is blocked
- **P2** — meaningful polish
- **P3** — nice to have

Apply it as a label when the repository has priority labels; otherwise write it
in the body. Base the priority on the reason, not on the user's framing. A user
who says "this is urgent" about a cosmetic issue has a priority opinion the
skill should note, not obey blindly. When the skill's priority differs from the
user's, the body carries both:
`**Priority:** P2 (user suggested P0; reason: <the skill's reasoning>)`.

## Step 7 — Search for duplicates

Before creating, search open and closed issues whose title or body closely
matches the candidate (`WORKFLOW.md` section 2, "Search or list issues").

If a strong match exists:

- Report it to the user.
- Ask whether to (a) comment on the existing issue, (b) create a linked
  duplicate, or (c) create anyway.

Do not silently create a duplicate. Duplicate issues are the primary way a
tracker becomes useless.

## Step 8 — Draft the issue

The body, in this order:

```
## Reported
<a self-contained engineering description of what the user reported: rewrite
 their words, however informal or fragmentary, so the intent, scope and meaning
 survive without the original phrasing; add no fact they did not report and
 widen no requirement>

## Symptom
<one sentence: what goes wrong or what is missing>

## Reason
<one paragraph: why it happens, with file paths and line numbers when
 known, or "unknown — needs triage" if the reason could not be determined>

## Kind
<bug | feature | polish | refactor | chore | docs | test>

## User story
As a <reader | maintainer | user>, I want <capability>, so that <outcome>.

## Acceptance criteria
- <criterion 1>
- <criterion 2>
- <if reason was unknown: "Identify the reason this occurs.">

## Notes
<anything else: related issues (#N), proposed approach, open questions,
 stated dependencies, "Blocked by #N" where one exists>
```

The title is one line, imperative or descriptive, without a trailing period.
Match the title style of the repository's recent issues or the overlay.

The body follows `WORKFLOW.md` section 6: no local paths, no Linear keys, no
plan-file names. File paths and line numbers *inside the repository* are
expected.

## Step 9 — Create the issue

Write the body to a scratch file and create the issue through the adapter with:

- **Title** — Step 8.
- **Body** — Step 8.
- **Labels** — from Steps 4 to 6, plus the overlay's "suggested" status label if
  it defines one (the user described something ad hoc), or its "decided" label
  if the user says "this is decided."
- **Assignee** — none.

**Report linkage.** When the description comes from a saved research report, use its slug and verified target. After each successful create, normalize the returned reference to the report's forge repository and append it once to that report's `Issues:` line in the same namespace. A duplicate or a failed later create keeps earlier links. If the local write fails after a successful create, report the issue URL and the pending link; retry only the local link.

## Step 10 — Report

For each created issue: the number and URL, the title, the priority and why,
the labels, any duplicate found but not linked, any case where the priority
disagreed with the user's.

End with one line: the user can now run `/plan-from-issue #N` to plan it.

## Do not

- Modify the repository, create a branch, or write production code.
- Copy the user's report raw into `## Reported` or quote it. Rewrite it as a
  self-contained description, and keep every claim traceable to what the user
  said.
- Introduce assumptions the user did not report, or silently expand the
  requirement beyond what they asked for.
- Guess at the reason if the codebase does not support the guess.
  `unknown — needs triage` is a legitimate answer.
- Invent labels, priority mappings, or conventions the repository has not
  declared.
- Create a duplicate silently.
- Put a report path, or a report slug used as a local link, in an issue body.
- Create more than five issues from one invocation without asking. If the
  description produces more, split the work across sessions.
- File in Linear, or search it.

## Scale to the input

A short bug report: do the steps directly.

A large input — a multi-paragraph complaint, a thread, a document reference —
spawn read-only reconnaissance subagents, each a `reduced` lane
(`WORKFLOW.md` section 8), to read the codebase in parallel while
you draft the skeleton, using the briefs in `plan-from-issue` Step 3 (domain,
integration, UI, tests, conventions). Without subagent support, read the same
areas yourself in that order.

If the description refers to content rather than containing it — "file an issue
for what we discussed," "make this into a ticket" pointing at a file — read the
content first, then proceed.
