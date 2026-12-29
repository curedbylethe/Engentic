# Plan Format

The contract between the planning skill (`engentic-plan`), the implementation skill (`engentic-implement`), and the review skills (`engentic-review`, `engentic-remediate`). They follow this file. They do not restate it. `WORKFLOW.md`, beside this file, defines plan-root resolution, issue references, plan keys, the forge adapter, and upstream hygiene.

## Directory

One directory per issue under the Git-root namespace (`WORKFLOW.md`, sections 0 and 3):

    <plan-root>/<name>-<root12>/issue-<N>/

Issue-free plans use a slug. Linear plans retain `PR-<KEY>/`. Previous remote-keyed and flat layouts are discovered read-only; `migrate-plans` moves them only on explicit apply.

## Writing a concise plan

Keep the index to the required metadata, a short goal, and the stage map. Keep issue-to-tree gaps in `GAPS.md`, decisions in the repository decision log, and research in its report. Refer to the relevant entry from each affected stage and include the constraint it imposes on that stage.

Write each stage so an independently dispatched implementer has the paths, interfaces, file ownership, exact acceptance criteria, constraints, and observable pass conditions for its work. Name a verification command or observation once and refer to it where it proves a criterion. Cut issue restatements, repeated rationale, and generic testing prose. Read the index, supporting records used by implementation, and all stages together to spot repetition across files.

## Required files

- `README.md` — index. Header lines first: `Repo-ID: <40-hex identity>`, `Repo: <origin URL | none>`, `Issue: <reference>`, then goals, stage list with statuses and dependencies, design artifact identifier if one was commissioned, and one `Research: <slug>` line per report whose `Issues:` line names this issue, in stable order. Reports are referenced, never copied. `engentic-implement` adds `PR: #N` when it opens the pull request. A plan with no gaps writes a line that is exactly `Gaps: none`; a plan with no open questions writes a line that is exactly `Open questions: none` (case-insensitive; an optional trailing period is allowed). A paragraph or any other text on the line does not count. The artifact wins: when `GAPS.md` or `OPEN-QUESTIONS.md` exists, its README `none` line is deleted in the same change that creates the file, and `check-plan` fails while both exist. A `none` line never suppresses an entry, including a `blocking` question.
- `GAPS.md` *(required unless the README says `Gaps: none`)* — gaps between the issue as written and the tree as it exists, with the resolution each stage applies.
- `OPEN-QUESTIONS.md` *(required unless the README says `Open questions: none`)* — questions the plan could not resolve from the tree alone, each with a recommended answer, marked `blocking` or `non-blocking`.

A missing marker makes its file required; a present file needs no marker, so plans written before the markers existed still validate. A gap or question found later creates the file.
- `STAGE-00-<slug>.md` — prerequisites, only if they exist. If omitted, the index says so.
- `STAGE-01-<slug>.md` through `STAGE-MM-<slug>.md` — the issue's work. Each stage is independently verifiable and independently revertible.

Standalone research reports live in the repository namespace's `RESEARCH/` directory, even when an issue is known.
A report can serve several issues. An issue can link to several reports.
See [Report links](SOURCE-RESEARCH.md#report-links) for reports linked later.
The same files remain required for each issue plan.

Written later, by the skills that own them:

- `BRANCH` — only the Git branch name, on one line. `engentic-implement` writes `BRANCH` when it creates the branch. Other skills match it against the current branch. `engentic-patch` writes the `Branch:` header in its fast-lane scope note.
- `DEPENDENCIES.md` — the stage graph and wave plan. Written by `engentic-implement`.
- `REVIEW-<head-sha>.md` — one per review pass, written by `engentic-review`. `engentic-remediate` and the skill that opens the pull request add `Status:` lines to it.
- `HANDOFF.md` *(conditional — omit for single-pass or trivial tasks)* — current-only execution state (`repo`, `branch`, `head_sha`, `active_stage`, `completed_commits`, `verification_status`, `failed_attempts`, `open_blockers`, `next_exact_step`). Written or updated in place only when persistence provides real value: multi-wave plans, mid-task pause/interruption, approaching context compaction, or cross-agent/cross-harness handoff.
- Decisions do not live in the plan directory. Non-trivial defaults, tie-breakers, scope trade-offs, and approved architectural, dependency, and build-versus-reuse choices go to the repository decision log (`WORKFLOW.md` section 3), with rejected alternatives and rationale. Items that need human confirmation go to `OPEN-QUESTIONS.md`. Do not reopen approved choices without material new evidence. Follow the **Summarize** rule under [Decision log](WORKFLOW.md#decision-log). A `DECISIONS.md` in an older plan directory is read-only history.
- `RESEARCH.md` *(optional)* — issue-specific research done during targeted investigation in `engentic-plan`. Record evidence, applicability, and open questions using [Source Research](SOURCE-RESEARCH.md).

## Engineering record files

`engentic record` optionally writes `<task>.eng.html` beside the plan or fast-lane scope note. Regenerate it from the Markdown sources. Review decisions for sharing are saved in `<task>.record-decisions.json` in the same folder. Both files stay outside Git. See [the post-PR workflow](WORKFLOW.md#offer-an-engineering-record-after-opening-a-pull-request).

## Review report front matter

In each new planned or fast-lane review report, write `blocking: <count>`.
Use one unquoted non-negative integer in decimal digits for the number of blocking findings at the reviewed commit.
An uncommitted change cannot add or clear a blocking finding at that commit.
Exclude findings that the maintainer accepted or downgraded.
`0` means the review found no blocking findings. Treat a missing or invalid value as "not recorded".
Existing reports remain valid without the field. Leave their front matter unchanged during remediation.
`Status:` lines show which blockers still need action.

In each new planned or fast-lane review report, also write `criteria_not_met: <count>`.
Use the same number format as `blocking`.
Count acceptance criteria at the reviewed commit with a verdict of `partly met`, `unmet`, or `unverifiable`.
Exclude repository rules and claims added by the reviewer.
Treat a missing or invalid count as "not recorded". Existing reports remain valid without this count.

## Stage statuses

Add the exact line `Stage status: tracked` after the required headers in the plan index for every new plan. Record each status next to its stage. Start every stage in a new plan at `pending`.

| Status | Meaning |
| --- | --- |
| `pending` | Work has yet to start. |
| `in progress` | Work or verification is underway, or the stage has reopened. |
| `complete` | The stage's own verification passed on the integrated commit and still applies. |
| `blocked` | An unresolved blocker prevents work or verification from proceeding. |

After planning, `engentic-implement` owns status updates for plans with the tracking marker. As an exception, `engentic-remediate` returns a completed stage to `in progress` as soon as a confirmed finding shows that its verification no longer holds. Restore `complete` only after that stage's own verification passes on the integrated commit.

A missing or unknown status means "not recorded". `check-plan` accepts both. Treat every status in a plan without the tracking marker as "not recorded". Keep older plans as written. Leave plans without the tracking marker out of status updates.

## Fast-lane reviews

The scope note is the review target (`Lane: engentic-patch`). Use its `Files:` for expected files and its `Acceptance:` statements for the criteria matrix. Review the whole branch against that scope. Full-plan conformance checks require a plan directory.

Like the plan index, the note header has one `Research: <slug>` line per matching report. Read linked reports for claims that rely on them.

For each reviewed head, write `<note-stem>.REVIEW-<head-sha>.md` next to the note, using the note filename without `.md` as `<note-stem>` and the reviewed head's short SHA as `<head-sha>`. For example, `FASTLANE/issue-7.md` gets `FASTLANE/issue-7.REVIEW-a1b2c3d.md`. For prior reports, consider only that note's `<note-stem>.REVIEW-*.md` files with matching branch and repository metadata. Use the same report format as for a full plan.

For both targets, `engentic-remediate` appends `Status:` under each addressed finding and records the pass in `## Addressed`. For a fast-lane target, the report holds the entire local remediation record. The note stays as written, and there are no plan files to create or update.

## Required sections per stage file

In this order:

1. Header (stage number, slug, one-sentence goal, dependency graph: `requires: <clause>; required by: <clause>.` Supported `<clause>` forms validated by `engentic validate check-plan`: `none`, `stage N`, `stages N, M`, `stages N and M`, or comma/`and`-separated `STAGE-NN` IDs. Every referenced stage must exist, stage IDs must be unique, self-dependencies are forbidden, and declared `required by:` clauses must be reciprocal with `requires:`.)
2. Scope — what this stage delivers, and what it does not. Cross-reference the stage that delivers anything adjacent. Name the meaningful changes this stage expects (see Commits).
3. Acceptance criteria covered — the exact criteria from the issue, with the stage's verification method for each. If a criterion is only partly closed, say which parts and which stage closes the rest. (Plans written before this scheme call this section "Linear acceptance criteria covered"; it is the same section.)
4. Dependencies — for each, the interface consumed: a type, a function, a fixture, a design artifact, a measurement.
5. Gaps resolved here — the `GAPS.md` entries this stage closes and the resolution it must apply in brief. `OPEN-QUESTIONS.md` entries this stage depends on, with the decision or an escalation marker.
6. Context the implementing agent needs — module paths, types, conventions, harnesses, docs, with file paths and line numbers. Enough to implement without re-exploring the tree.
7. Verification — test layer, file, command, or CI job from the project's own harness.
8. What the agent must not do — issue out-of-scope, and invariants from `AGENTS.md`, the overlay or docs this stage must preserve.
9. Definition of done — checkable tree state the project's own test and CI layers can verify.
10. Open questions carried — ones this stage leaves, with a pointer to `OPEN-QUESTIONS.md`.

A stage file is a brief, not a patch. Name modules and types by path. Do not write function bodies. Quote acceptance criteria verbatim. For a choice between implementations, give the stage the selected approach and point to the rationale when it is recorded elsewhere.

## Repository path check

`engentic validate check-plan <plan-dir> --repo-root <checkout>` also resolves the repository paths each stage cites and reports the ones that do not exist under `<checkout>`. The check is opt-in: without `--repo-root`, structural validation and its output are unchanged.

- Checked sources: the path on every file-ownership line, and every backticked path in the stage's `## Context` section, including its subsections up to the next heading at the same or a higher level. Both the short `Context` heading and `Context the implementing agent needs` are recognized.
- A path passes when it exists or when its immediate parent directory exists, so a stage may cite a file it will create. A missing basename whose parent still exists is not detected.
- Trailing `:line`, `:line-range`, or `#Lnn` locators are ignored. Fenced code blocks are skipped. URLs, `<placeholder>` values, glob patterns, absolute or home-relative paths, paths that normalize outside the checkout, and spans that are not path-shaped are not checked. Prefix a path containing spaces with `./`; a `./` command invocation such as `./install.sh --dry-run` is not checked.
- An unresolved citation or a `--repo-root` that is not a directory prints an `ERROR:` line and exits 1, like every other validation error. The diagnostic names the stage file, the Markdown line, and the original citation.

## File ownership

Each stage names the files it expects to change and marks each as **exclusive to this stage** or **shared**. The implementation orchestrator enforces: no two concurrent subagents edit the same file. Where two stages touch the same file, they are serialized.

## Both phases are orchestrated

Both the planning phase and the implementation phase are run by an orchestrator agent. The plan files are the interface between them. Neither phase serializes exploration or implementation when it can parallelize it, subject to the file-ownership rule. An agent with no subagent support runs the same work in sequence, in the same order.

## Commits

Commits are per meaningful change, not per stage. A meaningful change is one coherent edit a reviewer would want as one commit. Each stage file names the meaningful changes it expects. Commit messages follow the repository's existing convention, identified by reading the recent git log before the first commit. Every commit leaves the tree green.
