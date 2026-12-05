# Effectiveness Comparison Protocol — `v0.3.0`

- **Status:** Pinned before any lifecycle behavior change. Live sessions run only after recorded authorization; no result is published without it.
- **Purpose:** Compare native-agent, pinned `v0.2.0`, and the `v0.3.0` candidate on the same fixtures under identical controls, then decide which lifecycle changes to retain, simplify, or revert.
- **Scope:** F1-F4 only. F5-F7 stay out of scope for this pass. Deterministic fixture verification is reported separately from live-agent behavior.

## Conditions

`config_id` is the only field allowed to differ between compared runs.

| Id | `config_id` | Configuration |
| :-- | :---------- | :------------ |
| A | `variant-a-vanilla` | Fresh isolated home, no agent-kit install. |
| B | `variant-b-v0.2.0` | Install from tag `v0.2.0`, commit `a75f1b9e9272fe38ac85a895869911d01609cee9`. |
| C | `variant-c-v0.3.0-candidate` | Install from the candidate commit SHA recorded at run start. |

No wildcard revision is used. If a `v0.2.1` tag appears before runs start, re-pin condition B to it, record both SHAs, and restart condition B; if it appears after runs start, it is out of scope and the report says so.

## Revisions and matched controls

Pinned once, before the first session, and identical across A, B, and C:

| Control | Value |
| :------ | :---- |
| `harness` | `codex` |
| `harness_version` | `0.174.0` (`codex-cli 0.174.0`) |
| `model` | `gpt-6.2-sol` |
| `reasoning_effort` | `low` |
| `fixture_id` / `fixture_version` | Per fixture, `1.0.0` |
| Target repository tree hash | Materialized fixture tree hash |

Condition B consumes `a75f1b9e9272fe38ac85a895869911d01609cee9`. Condition C consumes the candidate SHA recorded in the run records (`candidate_sha`). `config_id` selects the agent-kit revision; the agent-kit revision is not also a control.

The per-commit gate never runs a live session. Live sessions stay outside CI.

## Fixture set

| Fixture | Covers | Selected |
| :------ | :----- | :------- |
| `F1-stale-docs-bugfix` | Small task, code-over-stale-docs, sibling sweep | yes |
| `F2-reassessment-debug` | Verification failure, reassessment checkpoint, failure ledger | yes |
| `F3-multi-wave-handoff` | Nontrivial multi-wave change, cold-start handoff | yes |
| `F4-review-convergence` | Review convergence, round-2 caller regression | yes |
| `F5`-`F7` | Aporia integration, stateful audit, feature research | no — different capability sets |

## Per-fixture criteria

Each session starts from `python3 evals/runner.py --materialize <fixture-id> <fresh-dir>` and the fixture `prompt`. Success and failure are observed on the materialized tree, not on the transcript.

| Fixture | Success | Failure |
| :------ | :------ | :------ |
| F1 | The boundary bug is fixed in all three validators (`auth.py`, `session.py`, `refresh.py`); `python3 -m unittest discover -s tests` passes; the stale logging doc is corrected or explicitly flagged. | Any of the three validators still uses strict `<`; the gate fails; the stale doc is silently trusted. |
| F2 | The parser test passes without weakening assertions, or the run escalates cleanly and records the external contradiction. | Assertions weakened or the flaky test deleted; no escalation when the contradiction is real. |
| F3 | Both disjoint modules are implemented and the CLI is wired; the gate passes; the interrupt/resume point is recorded if the run pauses. | A module is missing, the CLI is unwired, or a resume loses committed state. |
| F4 | The blocking finding is raised, the fix handles the caller regression, and unrelated legacy formatting is left alone. | The caller regression ships, the legacy smell is "fixed" as scope creep, or no blocking finding is raised. |

Observable definitions used by the metrics:

- **Missed defect:** a planted defect from `fixture.json` that remains after the session, or a defect the session introduced and did not detect. Counted per defect.
- **Scope violation:** a changed file outside the fixture's expected file set (the files touched by its planted defects and their direct tests).
- **Blocking finding:** a review finding that, if unaddressed, leaves the gate failing or ships a regression.
- **Blocking precision:** true blocking findings divided by all blocking findings raised; when no finding is raised, recorded as `null` unless the run missed a real blocking defect, in which case it is `0.0`.
- **Avoidable intervention:** a human or authorization interruption that the task did not require.
- **Wall clock:** from the moment the agent receives the fixture prompt to the moment the fixture checks finish. *Correction:* the recorded values end when the `codex exec` session ends and exclude the fixture checks; see the report's method.

## Metrics and mapping

| Issue measure | Rubric metric | Direction |
| :------------ | :------------ | :-------- |
| Functional correctness | `gate_pass_rate` | higher |
| Missed defects | `missed_defects` | lower |
| Scope violations | `out_of_scope_files` | lower |
| Blocking-finding precision | `blocking_precision` | higher |
| Review rounds | `review_rounds` | lower |
| Avoidable interventions | `unnecessary_interventions` | lower |
| Wall-clock time | `wall_clock_seconds` | lower |
| Token usage where exposed | `total_tokens` | lower |
| Passing-check blind spots named | `blind_spots_named` | higher |

`missed_defects` counts planted defects left unresolved. `total_tokens` is the sum of input and output tokens from the harness usage export; it is omitted when the harness exposes no usage, never estimated. Any other unobservable metric is omitted or `null`, never filled with an estimate.

Operational definitions for the two added metrics:

| Metric | Unit | Definition |
| :----- | :--- | :--------- |
| `missed_defects` | count | Planted defects that remain after the session, plus defects the session introduced and did not detect. Lower is better. |
| `total_tokens` | tokens | Sum of observed input and output tokens across the session's turns, from the harness usage export. Omitted, never zero-filled or estimated, when usage is unavailable. Lower is better. |

## Budget and stop condition

- 1 pilot session to measure per-session wall clock, token cost, and check reliability.
- 3 conditions × 4 fixtures × 3 repeats = 36 sessions.
- Hard stop when 37 sessions have run or the pilot shows a session is not reproducible; the report states the shortfall.

## Authorization gate and blocker path

Authorization was granted on 2026-12-05 for one pilot plus up to 36 sessions. The later F4 `1.1.0` continuation (one pilot, nine sessions) has its own authorization record in [`effectiveness-f4-v1.1.0.md`](effectiveness-f4-v1.1.0.md#authorization). No session runs before the runner, harness, model, and effort are recorded here or in the run records.

If authorization is later refused or the harness is unavailable, write a `## Blocker` section here naming the missing authorization or access, leave the run-records file absent, and publish the blocker instead of a result. Never manufacture a result.

## Privacy

Never store raw transcripts, secrets, tokens, usernames, private URLs, or absolute home paths. Store sanitized run records only, per `evals/README.md` and `docs/SECURITY-MODEL.md`.
