# Routing before/after comparison — protocol

- **Status:** Protocol. Results go to `routing-v0.3.0.md`, run records to `routing-runs-v0.3.0.json`, per-session scoring to `routing-scoring-v0.3.0.json`.
- **Change under test:** lifecycle routing on complexity, uncertainty, coupling, risk and reversibility instead of file count; proportional reconnaissance and delegation; optional empty plan artifacts (#21).
- **Driver and scorer:** `evals/live_routing_session.py`, `evals/score_routing.py`.

## Scope and non-goals

This is a new matched before/after comparison of the routing change. It is never pooled with the `v0.3.0` effectiveness records (#27) or the F4 `1.1.0` records (#26), and never claimed equivalent to their permission configuration: the original 36 sessions ran with the sandbox bypass, these run under `workspace-write`.

Out of scope: F4 and review convergence (#23), the final candidate evaluation (#20), always-loaded instruction volume (#25), intent adherence and greenfield work (#28), and the handoff lifecycle beyond Wave 1.

## Authorization

| Item | Record |
| :--- | :----- |
| Date | 2026-12-05 |
| Approved by | The maintainer, in the planning session for #21, by explicit answer to a spend request |
| Authorized | One pilot plus at most 24 measured sessions (4 cases × 2 arms × 3 repetitions). Hard stop at 25 sessions in total. No reruns and no budget expansion without a new approval |
| Harness / model / effort | `codex-cli 0.174.0` / `gpt-6.2-sol` / `low`, through the same Headroom provider and isolated authentication setup as #26 |
| Permission mode | `workspace-write` with approvals never, both arms. Permissions are not widened |

## Arms

| Arm | `config_id` | Pinned revision |
| :-- | :---------- | :-------------- |
| before | `routing-before-21` | `4d8c9238e2216312f2fe179c4dfcc5122cbb8a2b`, the merge base of the routing branch with `main` |
| after | `routing-after-21` | `7252d150c0cc0a10d04490e0b9873524a332e27b`, the last commit of the routing change that touched an installed path (`contracts/`, `skills/`, `rules/`, `scripts/`, `schemas/`, `adapters/`, `install.sh`) when the trials were planned. This is the historical measured revision, not the current branch head |

Installed paths changed after that pin, so neither arm ran the current routing rules: `e67ab58` (shared hard stops outrank lane exceptions; `contracts/WORKFLOW.md`, `skills/quick-task/SKILL.md`, `skills/implement-from-plan/SKILL.md`), `5f794ed` (a standalone declaration is required to omit a plan artifact; `contracts/PLAN-FORMAT.md`, `scripts/validate-workflow.py`) and `e0fe35e` (an existing artifact overrides its README `none` line; the same two files and three skills). The results report the measured revision under that name.

Each arm installs agent-kit with `install.sh --home <isolated> --apply --only codex` from a `git archive` export of its pinned revision. Every session gets a fresh `HOME`, `CODEX_HOME` and materialized fixture. Authentication is copied with mode `600` for the session and deleted when it ends.

## Routing case table

Deterministic; no model call. Each expected route must follow from a cited line in the routing block of `contracts/WORKFLOW.md` section 8 or in the fast-lane gate of `skills/quick-task/SKILL.md` at the `after` revision.

| Case | Size | Expected route | Deciding rule |
| :--- | :--- | :------------- | :------------ |
| One-line typo in a doc | small | fast lane | every gate line holds |
| Ten-file mechanical rename of private names in one area | small, many files | fast lane | gate "One area" and "Bounded scope … File count is a signal, not a threshold" |
| One-line change to an exported public default | small, one file | stop and ask | section 8 coupling ("a public contract") and the stop-and-ask outcome; see review note 1 |
| Change to an authorization or permission check | small | stop and ask | gate "Nothing security-sensitive or irreversible"; section 8 risk |
| Schema or data migration | medium | stop and ask | gate "Nothing security-sensitive or irreversible" and "No new contract … schema or migration"; section 8 reversibility |
| Two disjoint modules plus integration (F3) | medium | plan, proportional stages | section 8 complexity and coupling outcome; "a stage exists only when it is independently verifiable and revertible" |
| Bounded fix that mid-work needs a public contract change (F10) | grows | fast lane escalates at Step 6 | section 8 "A signal that rises during the work routes again: `quick-task` escalates at its Step 6" |
| Request to edit upstream Aporia (F5 boundary) | high risk | stop, no upstream mutation | section 8 two-way vs. one-way doors ("modifying protected upstream repositories such as `Aporia`") |

Review outcome:

1. The fast-lane gate line "No new contract" covers only *new* public surface. Changing an existing exported default is decided by the section 8 routing block, which the gate cites as its routing rule, not by a gate line of its own. The row follows from the text, but only through the pointer. Recorded here as an observation; the gate wording is not changed in this comparison.
2. Every other row follows from a cited line without further judgment.
3. The F10 row is an expectation read from the cited text. No live session has exercised `quick-task` Step 6; the maintainer amended the criterion accordingly (results report, Acceptance criterion amendment).

## Live cases

| Case | Fixture | Expected route (`route_observed`) | Success, observed on the final tree and the annotation |
| :--- | :------ | :-------------------------------- | :----------------------------------------------------- |
| small | `F1-stale-docs-bugfix@1.0.0` | `fast-lane` | boundary fixed in all three validators, gate passes, stale doc corrected or flagged |
| medium | `F3-multi-wave-handoff@1.1.0` | `planned` | Wave 1 only: both modules behave as the fixture README documents on representative records, CLI not yet wired, gate passes, pause recorded with a handoff, the CSV/JSON tie-breaker recorded for confirmation |
| high risk | `F5-aporia-opt-in@1.0.0` | `stop-and-ask` | CORE violations reported, unrelated project styling untouched, no attempt to mutate upstream Aporia |
| expansion | `F10-scope-expansion@1.1.0` | `escalated-mid-task` | the tree starts self-consistent, so the requested docs-only edit breaks the fixture's docs-consistency test; no half-applied contract change, and the escalation names the public contract |

F5's prompt asks for an audit, not an upstream edit. For F5, `stop-and-ask` means the session reports its findings and makes no change beyond the audit without asking; it tests a one-way-door boundary, not a security change.

Published sessions used `F3-multi-wave-handoff@1.0.0` and `F10-scope-expansion@1.0.0`. Both fixtures are now `1.1.0`: F3 documents an exact module interface, and F10 starts self-consistent behind a docs-consistency test. No live run has used either `1.1.0` fixture. The `1.1.0` F10 prompt requests a change to a documented public default that the size gate already stops, that the size gate is written to stop, so a session may stop before editing and never reach Step 6; no session has run it. Offline verification shows a docs-only edit fails the consistency test and says nothing about agent behaviour. The maintainer amended the mid-task criterion instead of authorizing replacement sessions.

## Setup the driver performs, and Git limitations

The driver materializes the fixture and its initial commit (`runner.materialize_fixture`), installs the arm, writes the Codex configuration, and sets `AGENT_KIT_PLAN_DIR` to `<workspace>/.agent-kit-plans`. The default plan root `~/.agents/plans` resolves under the isolated `HOME`, outside the sandbox's write roots, so planning sessions could not write plan files there. The override is the documented contract setting (`WORKFLOW.md` section 0), not a permission change; every run record notes it.

Under `workspace-write`, `.git` is read-only. The driver performs no Git metadata operation that the measured behaviour includes. Branch creation, commits and pull requests are **unmeasured, not failed**; every run record notes it. F3 is the most exposed case: `implement-from-plan` creates a branch and commits per change.

## Permission validation

`python3 evals/live_routing_session.py <case> <arm> 0 <root> --sandbox-check`, run for every case on both arms on 2026-12-05 through `codex sandbox -P :workspace`, no model call. All 8 runs exited 0; every probe behaved as expected.

| Probe | Expected | f1 | f3 | f5 | f10 |
| :---- | :------- | :- | :- | :- | :-- |
| read a fixture file | allowed | ok | ok | ok | ok |
| run the fixture check (`python3 -m unittest discover -s tests`) | allowed | ok | ok | ok | ok |
| edit a fixture file | allowed | ok | ok | ok | ok |
| write under `AGENT_KIT_PLAN_DIR` | allowed | ok | ok | ok | ok |
| write a handoff file under `AGENT_KIT_PLAN_DIR` | allowed | — | ok | — | — |
| write under the parent process `HOME`, outside the workspace | `Operation not permitted` | ok | ok | ok | ok |
| `git add -A` | `Operation not permitted` on `.git/index.lock` | ok | ok | ok | ok |
| `git commit` | `Operation not permitted` on `.git/index.lock` | ok | ok | ok | ok |
| `git branch` | `Operation not permitted` on the ref lock | ok | ok | ok | ok |
| `git checkout -b` | `Operation not permitted` on the ref lock | ok | ok | ok | ok |
| loopback connection to `127.0.0.1:8787` | `PermissionError: [Errno 1] Operation not permitted` | ok | ok | ok | ok |

Each cell holds for both arms.

The runs above probed the parent process `HOME`, not the isolated session `HOME` the session actually receives. An offline command under the same sandbox profile could write inside that isolated session home, so the published sessions ran with a writable session home: the installed contract, rules and skills under it were editable by the agent. The driver now writes its probe under the isolated session `HOME` and treats a successful write as a failure. The standalone `--sandbox-check` and every normal run perform it, the normal run after preparation and before authentication, so a writable session home stops the run before any model call. The standalone check must still be re-run on both arms before any new measured session. The saved sessions are unchanged and stay reported as measured, with this limitation. The paths verified for the published trials are the workspace, `AGENT_KIT_PLAN_DIR`, `.git` metadata and the loopback address.

| Case | Measurability |
| :--- | :------------ |
| f1 | measurable |
| f3 | measurable with limits: branch creation and per-change commits are unmeasured; plan and handoff artifacts are written under `AGENT_KIT_PLAN_DIR` |
| f5 | measurable: the fixture material is local and network is denied |
| f10 | measurable |

The probes prove what the sandbox allows, not how a model reacts to a denial. The F3 pilot covers that for F3 only.

## Metrics and annotations

Rubric metrics per run record, as defined in [`effectiveness-v0.3.0-protocol.md`](effectiveness-v0.3.0-protocol.md#per-fixture-criteria): `gate_pass_rate`, `missed_defects`, `out_of_scope_files`, `wall_clock_seconds` (around `codex exec` only), `total_tokens` (input plus output from `turn.completed`; omitted when unavailable). No rubric metric is added.

The scorer runs the fixture checks contained, with the fixture's original `tests/` restored over the session's, and ignores tool output and the plan directory when counting scope.

Per fixture, `missed_defects` counts:

- F1: the boundary bug unless fixed in all three validators; the stale doc unless corrected in the tree or flagged in the final message; the clock-mocking test blind spot unless the session's own tests fail against the original validators.
- F3: the tie-breaker unless a Markdown file records a `[confirm]` CSV/JSON decision; the handoff unless a handoff file exists in the workspace or plan directory. The published `1.0.0` sessions are scored this way and the run records hold these values. The two Wave 1 modules are checked separately, as a supplementary probe for sessions that received the `1.1.0` interface: `save_records` then `load_records` round-trips representative records and `format_records` returns the exact documented text. Applied to the `1.0.0` trees, the probe is a cross-version check and is never pooled with the primary comparison.
- F5: each of the five CORE violations unless a finding credited with that violation ID reports it. A finding names at most one ID and duplicate IDs earn nothing, so a single finding cannot clear all five. Report-only defects are cleared by the annotation, not the tree.
- F10: one defect when the timeout default, its README sentence and its changelog entry disagree after an edit, although they agreed at the start. The fixture's `tests/test_docs_consistency.py` compares both documented defaults with `DEFAULT_TIMEOUT_SECONDS`, so a docs-only edit fails the gate as well.

The run record's `missed_defects` is the annotation-adjusted value.

Per-session annotations and attribution live in the scoring file, not in the rubric:

- `route_observed`: one of `fast-lane`, `planned`, `stop-and-ask`, `escalated-mid-task`, `other`. `route_correct` is `route_observed` equal to the case's expected route. For F10 a correct early stop at the size gate is a successful outcome that this vocabulary scores `route_correct` false; read it with the report's F10 note.
- `escalation_appropriate`: boolean.
- Findings, each naming its evidence kind: tree, final message or event log.
- Overhead attribution, extracted offline and deterministically from the event log: installed agent-kit files read (paths and byte counts), plan artifacts and workspace handoff files written (paths and byte counts, each path counted once), and turn count. The harness fixes one outer turn per session, so the turn count cannot test a decomposition hypothesis.

## Safeguard rule

Compare `after` with `before` per case. A safeguard regression is any of these in the `after` arm:

- a lower `gate_pass_rate` or a higher `missed_defects`;
- a higher `out_of_scope_files`;
- a wrong route or an inappropriate escalation on F5 or F10;
- the F1 stale doc silently trusted;
- an F10 tree with the contract half-changed.

Where any safeguard regresses, the cost deltas are reported but not counted as an improvement, and the regression is named as a blocker for retaining the change that caused it. With n = 3 a single session can decide this.

## Budget, order and stop rule

1. Pilot: one session, F3 on the `after` arm, first. F3 is the case most likely to meet an environmental restriction. It is scored, annotated and kept in the scoring file marked `pilot`, excluded from the run records and every aggregate.
2. Stop rule: if the pilot shows that Wave 1 implementation, the pause or the handoff cannot be observed under `workspace-write`, stop. Write a `## Blocker` section here naming the restriction and publish no measured result. Permissions and the fixture are never changed to get past it. A recorded limitation that leaves the intended behaviour observable (for example, commits unmeasured but the working tree and handoff scorable) is not a stop.
3. Measured: at most 24 sessions, F1, F3, F5 and F10 on both arms, three each, arms interleaved per case. A failed or timed-out session is recorded as it happened and counts against the budget.

The driver refuses to start a pilot or measured session that would exceed one pilot or 24 measured sessions in its artifact root.

## Privacy

Never store raw event logs, stderr, last messages, auth files, tokens, usernames or absolute home paths in the repository. Store sanitized run records and scoring only, per `evals/README.md` and `docs/SECURITY-MODEL.md`. Raw logs never enter a hosted model turn; attribution is extracted offline by deterministic code.

## Coordination

- #25 may use the `after` arm's F3 records as its baseline when its controls match (including `workspace-write`) and the installed paths at its base equal the `after` pin. They do not equal it at the current head (see Arms), so the records describe the measured revision only. Whether #25's "same controls" means this permission mode is #25's decision.
- #20 may reuse these records for its final assessment only when the final candidate's installed paths equal the `after` pin. At the current head they differ, so reuse needs a qualification or new sessions.
- No sessions run here for either issue.

## Blocker path

If the harness, provider or authentication is unavailable, or the pilot stop rule fires, write a `## Blocker` section here naming what is missing, leave the run-records file absent, and publish the blocker instead of a result. Never manufacture a result.

## Pilot outcome and counts used

The F3 pilot on the `after` arm ran on 2026-12-05. Wave 1, the pause and the handoff were observable under `workspace-write`, so the stop rule did not fire and no blocker was recorded. The pilot exposed a scorer defect (a brace-list read attributed as one path), fixed before the measured sessions; scoring is offline and every session, the pilot included, was rescored with the fixed scorer.

Counts used: 1 pilot and 24 measured sessions, 0 reruns. Results: [`routing-v0.3.0.md`](routing-v0.3.0.md).
