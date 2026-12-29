# Engentic Skills

Engentic ships 15 canonical `engentic-<verb>` skills. All skills share the canonical contracts under `contracts/` (`WORKFLOW.md`, `PLAN-FORMAT.md`, `SOURCE-RESEARCH.md`, `APORIA-BRIDGE.md`, and `PROSE-LINT.md`).

Every canonical skill is independently invocable with explicit **Prerequisites**, **Responsibilities**, **Outputs**, **Completion criteria**, and **Do not** authorization boundaries. `engentic-engineer` composes the canonical skills rather than duplicating their rules.

## Canonical skills

| Skill | Purpose | Prerequisites | Primary outputs | Completion criteria |
| :--- | :--- | :--- | :--- | :--- |
| `engentic-engineer` | Orchestrate the complete lifecycle (intake, triage, conditional research, plan, wave execution, review, remediation, PR). | Task, issue, or Linear key in a repo with rules or `README.md`; build mode; valid `Repo-ID`. | Plan or `FASTLANE/` artifacts, decisions, commits, optional review report, PR URL, one exact outcome. | Verification evidence, decisions, commits/PR reported; on-disk state re-read per transition. |
| `engentic-plan` | Research, record architectural decisions, and write a stage-by-stage plan. Writes no code. | Rules or `README.md`; issue, `--slug`, Linear key, or top unblocked issue; valid `Repo-ID`. | Validated `PLAN-FORMAT.md` directory and decision log entries. | Every criterion maps to stages; `README.md` matches files; `check-plan --repo-root .` passes. |
| `engentic-implement` | Execute an established plan directory in dependency-ordered waves and open a PR. | Existing plan, clean tree, matching `Repo-ID`/`matches_remote`, zero blocking open questions. | Green commits, [stage status updates](../contracts/PLAN-FORMAT.md#stage-statuses), `BRANCH`, `DEPENDENCIES.md`, optional `HANDOFF.md`, `PR: #N`, PR URL. | Criteria verified, full gate passed, clean PR opened, decisions logged. |
| `engentic-review` | Read-only independent review in Mode A (planned/fast-lane) or Mode B (plan-free: working tree, PR, Git range, targeted files). | Rules or `README.md`; Mode A target when issue/orchestrator/plan applies, else Mode B scope. | Mode A per-head `REVIEW-<sha>.md` and optional PR comment; Mode B inline review (PR comment only when authorized). | Correct mode enforced, concrete verified cases, requirement vs inferred-intent provenance. |
| `engentic-remediate` | Verify and fix review findings in a separate writer session. | Existing review report or PR comment; clean tree on matching head branch; valid `Repo-ID`. | Minimal green fix commits, updated `Status:` / `## Addressed`, [stage status updates when verification no longer holds](../contracts/PLAN-FORMAT.md#stage-statuses), standalone `## Review response`, corrected review claims in the PR description. | Selected findings verified and resolved/classified; gate passed; upstream lint passed. |
| `engentic-patch` | Bounded single-PR fast lane with pre-edit size gate and `FASTLANE/` scope note. | Rules or `README.md`; bounded task; no existing full plan; valid `Repo-ID`. | `FASTLANE/` note, green commits, PR URL, verified-commit handoff, or escalation summary. | Size gate held and verification passed before opening a PR or handing off for independent review. Scope growth can complete with a clean escalation. |
| `engentic-issue` | Turn problem descriptions into deduplicated forge issues with symptom and codebase-backed reason. | Problem/report/candidates, target repository, authenticated `gh` or `tea`. | Forge issue(s) and updated `RESEARCH/` `Issues:` line when linked. | Symptom, mechanism/`unknown — needs triage`, kind, priority, duplicate check, `lint-upstream` pass. |
| `engentic-research` | Read-only evidence-first feature and technical research (`SOURCE-RESEARCH.md`). | Research question; authorization for non-public source or isolated experiments. | Short chat answer or `RESEARCH/<slug>.md` (or `issue-<N>/RESEARCH.md`). | Separate header reuse scan ran first; evidence status, pinned refs, licensing, target fit recorded. |
| `engentic-debug` | Read-only-by-default systematic defect investigation and sibling-copy sweep. | Observed failure/symptom in a repo with rules or `README.md`. | Reproducer, root cause (`path:line`), ruled-out hypotheses, sibling sites, next skill handoff. | Defect reproduced and traced (or marked unreproducible with missing evidence); repo untouched. |
| `engentic-init` | Initialize `.agents/workflow.md` via `engentic init` discovery, policy prep, and create-only apply. | Target repo without `.agents/workflow.md`; `engentic` on `PATH`. | Discovery groups, approved `overlay.text` + digests, `--apply` JSON result. | Exact approved bytes/digests applied create-only or cleanly declined; temp dir removed. |
| `engentic-release` | Strictly read-only release readiness assessment (GO / NO-GO). Never publishes. | Repo checkout with rules/`README.md`, manifest (`VERSION`), `CHANGELOG.md`, CI release workflow. | Verdict, revision-linked verification matrix, artifact/docs/license check, human checklist. | Every check uses `WORKFLOW.md` §5.4 states; zero files edited, tagged, or published. |
| `engentic-document` | Author, update, or review READMEs and technical docs with behavior verification and advisory Vale. | Repo checkout and documentation scope/review target. | Updated docs or actionable review findings plus advisory Vale results. | Claims trace to behavior; links resolve; 3–5 cold-reader questions checked. |
| `engentic-audit` | Read-only forensic state-machine transition audit across UI, API, and persistence layers. | Named stateful feature or subsystem. | State table, `/tmp` reproducers, optional HTML graph, `engentic-issue` candidates. | Defects carry `path:line` evidence and reproducible output; repo untouched. |
| `engentic-curate` | Capture manually supplied or SHA-256-approved design corrections as rules or Aporia proposals. | Explicit user corrections or `check-approval` exit 0 digest; `APORIA-BRIDGE.md`. | Dry-run project exceptions, enforcement misses, validated staged `aporia-proposal` JSON. | Privacy gate passed; proposals have `"approved": false` and pass schema check; no unapproved edits. |
| `engentic-eval` | Privacy-gated dry-run meta-evaluation of Engentic skills and rules. | `check-approval` exit 0 digest (structural stats default), reverts, `evals/impossible.md`. | Dry-run `keep`/`modify`/`add`/`remove` diffs and fresh-session fixture specs. | Privacy gate passed; `>= 2` session recurrence cited; zero files edited. |

The skills share one rule for [open review findings](../contracts/WORKFLOW.md#5-orientation-every-skill). A blocking finding stays blocking until a check shows it fixed or wrong, or the maintainer accepts or downgrades it. An issue number alone never closes it. Accepting closes the finding. Downgrading leaves it open as non-blocking. Each decision has its own `Status:` record, so a later session can tell them apart.

Before a pull request opens, each remaining non-blocking finding is fixed, linked to an issue, or dismissed as a minor improvement. If an issue is needed but filing is not possible, the finding stays open and the agent names it in its final report. `engentic-remediate` leaves recorded outcomes as they are.

Release execution stays exclusively in deterministic CI (`.github/workflows/release.yml`). `engentic-release` never bumps `VERSION`, creates tags, runs `gh release create`, or merges pull requests.



## Context-dependent review (`engentic-review`)

- **Mode A (planned or fast-lane target):** Mandatory when an issue reference is given, when invoked by `engentic-engineer` or `engentic review dispatch`, or when `WORKFLOW.md` §3 resolves a matching plan directory or `FASTLANE/` scope note. Missing targets are a hard stop when an issue or orchestrator expects one. Preserves `Repo-ID` and `matches_remote` checks, branch/detached SHA checks, conformance checks, per-head `REVIEW-<sha>.md` reports with a [blocking finding count](../contracts/PLAN-FORMAT.md#review-report-front-matter), and `<!-- plan-review head=<full sha> -->` PR comments.
- **Mode B (standalone plan-free target):** Runs when no plan/note applies and no issue/orchestrator requires one. Supports working-tree changes, pull requests, Git reference ranges, and targeted files or subsystems. Discovers context from prompt requirements, PR/issue descriptions, repo rules/overlay, `engentic decide list`, commit messages, and tests/callers. Every claim row is labeled `verified requirement`, `inferred intent`, or `agent assumption`. Unverified inferred intent is never blocking without a concrete defect.

## Invoke canonical skills

| Harness | Skill invocation |
| :--- | :--- |
| Claude Code | `/engentic-<verb>` |
| Codex | `$engentic-<verb>` |
| OpenCode | Ask to use `engentic-<verb>` |
| Pi | Ask to use `engentic-<verb>` |
| Antigravity | `/engentic-<verb>` or ask |
| Muse Copilot | `/engentic-<verb>` |
| Cursor | `/engentic-<verb>` |
