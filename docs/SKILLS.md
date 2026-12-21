# Engentic Skills

Engentic ships 15 canonical `engentic-<verb>` skills and 13 deprecated compatibility aliases. All skills share the canonical contracts under `contracts/` (`WORKFLOW.md`, `PLAN-FORMAT.md`, `SOURCE-RESEARCH.md`, `APORIA-BRIDGE.md`, and `PROSE-LINT.md`).

Every canonical skill is independently invocable with explicit **Prerequisites**, **Responsibilities**, **Outputs**, **Completion criteria**, and **Do not** authorization boundaries. `engentic-engineer` composes the canonical skills rather than duplicating their rules.

## Canonical skills

| Skill | Purpose | Prerequisites | Primary outputs | Completion criteria |
| :--- | :--- | :--- | :--- | :--- |
| `engentic-engineer` | Orchestrate the complete lifecycle (intake, triage, conditional research, plan, wave execution, review, remediation, PR). | Task, issue, or Linear key in a repo with rules or `README.md`; build mode; valid `Repo-ID`. | Plan or `FASTLANE/` artifacts, decisions, commits, optional review report, PR URL, one exact outcome. | Verification evidence, decisions, commits/PR reported; on-disk state re-read per transition. |
| `engentic-plan` | Research, record architectural decisions, and write a stage-by-stage plan. Writes no code. | Rules or `README.md`; issue, `--slug`, Linear key, or top unblocked issue; valid `Repo-ID`. | Validated `PLAN-FORMAT.md` directory and decision log entries. | Every criterion maps to stages; `README.md` matches files; `check-plan --repo-root .` passes. |
| `engentic-implement` | Execute an established plan directory in dependency-ordered waves and open a PR. | Existing plan, clean tree, matching `Repo-ID`/`matches_remote`, zero blocking open questions. | Green commits, `BRANCH`, `DEPENDENCIES.md`, optional `HANDOFF.md`, `PR: #N`, PR URL. | Criteria verified, full gate passed, clean PR opened, decisions logged. |
| `engentic-review` | Read-only independent review in Mode A (planned/fast-lane) or Mode B (plan-free: working tree, PR, Git range, targeted files). | Rules or `README.md`; Mode A target when issue/orchestrator/plan applies, else Mode B scope. | Mode A per-head `REVIEW-<sha>.md` and optional PR comment; Mode B inline review (PR comment only when authorized). | Correct mode enforced, concrete verified cases, requirement vs inferred-intent provenance. |
| `engentic-remediate` | Verify and fix review findings in a separate writer session. | Existing review report or PR comment; clean tree on matching head branch; valid `Repo-ID`. | Minimal green fix commits, updated `Status:` / `## Addressed`, standalone `## Review response`. | Selected findings verified and resolved/classified; gate passed; upstream lint passed. |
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

Release execution stays exclusively in deterministic CI (`.github/workflows/release.yml`). `engentic-release` never bumps `VERSION`, creates tags, runs `gh release create`, or merges pull requests.

## Old-to-new skill mapping

All 13 legacy skill names remain installed as thin deprecated wrapper directories that forward verbatim to their canonical replacement.

| Legacy name (deprecated alias) | Canonical skill | Change summary |
| :--- | :--- | :--- |
| `engineer` | `engentic-engineer` | Refactored thin orchestrator (`<= 500` words) composing canonical skills. |
| `plan-from-issue` | `engentic-plan` | Expanded to cover research, decisions, and stage-by-stage planning. |
| `implement-from-plan` | `engentic-implement` | Migrated with explicit standalone contract. |
| `review-plan` | `engentic-review` | Expanded with Mode B plan-free review and provenance labeling. |
| `address-review` | `engentic-remediate` | Migrated with explicit standalone contract. |
| `quick-task` | `engentic-patch` | Migrated (kept separate from `engentic-implement` and `engentic-engineer`). |
| `file-issue` | `engentic-issue` | Migrated (kept separate read-only symptom-to-reason intake). |
| `research-feature` | `engentic-research` | Migrated with explicit standalone contract. |
| `project-init` | `engentic-init` | Migrated with explicit standalone contract. |
| `app-documentation` | `engentic-document` | Migrated; `rules/core.md` §6 routes here. |
| `state-audit` | `engentic-audit` | Migrated (kept separate forensic transition audit, CC BY 4.0). |
| `design-taste` | `engentic-curate` | Migrated (kept separate Aporia companion, MIT + CC BY 4.0). |
| `skill-eval` | `engentic-eval` | Migrated (kept separate privacy-gated backtesting). |
| *(none)* | `engentic-debug` | New read-only-by-default root-cause investigation skill. |
| *(none)* | `engentic-release` | New strictly read-only release readiness assessment skill. |

`engentic-patch`, `engentic-remediate`, `engentic-issue`, `engentic-audit`, `engentic-curate`, and `engentic-eval` stay separate because each owns a distinct authorization boundary (read-only vs writer), privacy gate, upstream provenance, or evaluation fixture.

## Context-dependent review (`engentic-review`)

- **Mode A (planned or fast-lane target):** Mandatory when an issue reference is given, when invoked by `engentic-engineer` or `engentic review dispatch`, or when `WORKFLOW.md` §3 resolves a matching plan directory or `FASTLANE/` scope note. Missing targets are a hard stop when an issue or orchestrator expects one. Preserves `Repo-ID` and `matches_remote` checks, branch/detached SHA checks, conformance checks, per-head `REVIEW-<sha>.md` reports, and `<!-- plan-review head=<full sha> -->` PR comments.
- **Mode B (standalone plan-free target):** Runs when no plan/note applies and no issue/orchestrator requires one. Supports working-tree changes, pull requests, Git reference ranges, and targeted files or subsystems. Discovers context from prompt requirements, PR/issue descriptions, repo rules/overlay, `engentic decide list`, commit messages, and tests/callers. Every claim row is labeled `verified requirement`, `inferred intent`, or `agent assumption`. Unverified inferred intent is never blocking without a concrete defect.

## Cross-harness discovery and deprecated aliases

The Agent Skills specification and `engentic validate check-skills` require YAML `name` to match the parent directory name. Mismatched symlinks fail strict loaders, so each legacy name ships as a thin wrapper directory containing:

- `SKILL.md` with `disable-model-invocation: true`, `metadata.deprecated: "true"`, and `metadata.canonical: engentic-<verb>`.
- `agents/openai.yaml` with `policy.allow_implicit_invocation: false`.

`engentic validate check-skills` checks deprecated aliases declared in block or flow metadata. In block metadata, a plain or quoted alias value can start on its key line or on the next indented line. A flow mapping can start on the `metadata:` line or on the next indented line. Each alias must name an existing, non-deprecated `canonical` target distinct from itself.

| Harness | Skills root | Explicit canonical invocation | Explicit legacy alias | Implicit alias suppression |
| :--- | :--- | :--- | :--- | :--- |
| **Claude Code** | `~/.claude/skills/` | `/engentic-<verb>` | `/<legacy>` | Suppressed (`disable-model-invocation: true`). |
| **Codex** | `~/.agents/skills/` | `$engentic-<verb>` | `$<legacy>` | Suppressed (`agents/openai.yaml`: `allow_implicit_invocation: false`). |
| **OpenCode** | `~/.config/opencode/skills/` | Ask to use `engentic-<verb>` | Ask to use `<legacy>` | **Limitation:** no per-skill frontmatter suppression; OpenCode uses global `opencode.json` permissions, which Engentic never auto-edits. Short deprecation-framed descriptions steer matching to `engentic-<verb>`. |
| **Pi** | `~/.agents/skills/` (shared with Codex) | Ask to use `engentic-<verb>` | Ask to use `<legacy>` | **Limitation:** no per-skill frontmatter suppression verified; relies on deprecation-framed descriptions. |
| **Antigravity** | `~/.gemini/config/skills/` | `/engentic-<verb>` or ask | `/<legacy>` or ask | **Limitation:** no per-skill frontmatter suppression verified; relies on deprecation-framed descriptions. |
| **Muse Copilot** | `~/.copilot/skills/` | `/engentic-<verb>` or ask | `/<legacy>` or ask | Suppressed (`disable-model-invocation: true`). |
| **Cursor** | `~/.cursor/skills/` | `/engentic-<verb>` or ask | `/<legacy>` or ask | Suppressed (`disable-model-invocation: true`). |

## Migration path

1. Upgrade `engentic` and preview with `engentic install --dry-run`. Apply with `engentic install --apply` if there are no collisions. For unowned skill-directory collisions, follow the [reviewed migration procedure](CLI.md#existing-skill-migration) to preview the replacements and apply them with the current review token.
2. Run `engentic doctor` to verify all canonical and alias links resolve through `~/.agents/engentic/current/skills/`.
3. Replace `/<legacy>` and `$<legacy>` references in scripts, prompts, and repository instructions with `engentic-<verb>`.
4. Existing `FASTLANE/` notes carrying `Lane: quick-task` remain readable during `engentic-review` and `engentic-remediate`; new notes write `Lane: engentic-patch`.
5. Historical evaluation records, baselines, and fixtures under `evals/` stay pinned to their measured revisions and are not rewritten.
6. Deprecated alias directories remain installed during the transition period and will be removed in a future breaking release.
