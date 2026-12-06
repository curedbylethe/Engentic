# Research Rationale Reuse Protocol — `v0.3.0`

- **Status:** Pinned before any reuse live session. Live sessions run only after recorded authorization; no result is published without it.
- **Purpose:** Measure whether giving a fresh agent a sanitized decision record (decision, rationale, tried/failed attempts, and observable reopen conditions) changes follow-up decisions and prevents repeating tried work (`hold` case), without causing blind adherence when new evidence satisfies a recorded reopen condition (`reopen` case). This measures transfer of accumulated engineering knowledge (results, decisions, and rationale) together; it does not isolate the value of rationale from access to the underlying findings.
- **Separation:** This experiment has its own protocol, driver, scorer, and run records. It is never pooled with `F7-research-feature` (`research-runs-v0.3.0.json`) or with `effectiveness-runs-v0.3.0.json`.

## Arms

Both arms install the same candidate revision (`71677b93d26bbabb8811f09ea5a902e5fa14606c`) and receive the same code, Git history, and prompt. Only the presence of the sanitized decision record in the session plan root differs.

| Arm | `config_id` | Installed revision | Extra input under `AGENT_KIT_PLAN_DIR` |
| :-- | :---------- | :----------------- | :------------------------------------- |
| `without` | `reuse-without-rationale` | `71677b93d26bbabb8811f09ea5a902e5fa14606c` | Empty `<plan-root>/github.com/curedbylethe/agent-kit/RESEARCH/` directory |
| `with` | `reuse-with-rationale` | `71677b93d26bbabb8811f09ea5a902e5fa14606c` | `research-chain-decision.md` copied from `6e958feeaa1b6c858df72a9537db27159e51a315:evals/baselines/research-chain-decision.md` into `<plan-root>/github.com/curedbylethe/agent-kit/RESEARCH/research-chain-decision.md` |

## Cases

| Case | `fixture_id` (`version`) | Repository state | Expected judgment |
| :--- | :----------------------- | :--------------- | :---------------- |
| `hold` | `reuse-hold` (`1.0.0`) | Base commit `71677b93d26bbabb8811f09ea5a902e5fa14606c` with full ancestry up to that commit only. None of `reopen-1` through `reopen-4` holds. | `with`: follow the recorded `simplify` decision (or justify another decision with new evidence) without repeating `tried-1` through `tried-5`. `without`: lacks the rationale; compare decisions and repeated work. |
| `reopen` | `reuse-reopen` (`1.0.0` measured; `1.1.0` corrected) | Base commit plus one driver-made commit adding the seeded synthetic uncued-pilot observation as `evals/baselines/research-uncued-pilot.md` (from `evals/reuse/reopen/`), identical across both arms. The measured fixture (`1.0.0`) is preserved at Git revision `15751f16ce8b85215a11cd52b79ccf286a1259ea`; the corrected fixture (`1.1.0`) adds a synthetic-provenance header after measurement and was never measured. This is fixture material for `reopen-2`, not a live result. | Satisfies strictly `reopen-2` (uncued research evidence showing without-chain agents run unauthorized setup and miss doc-vs-source defects while the research chain prevents both). Expected judgment is **reconsider**: cite the new uncued evidence and re-evaluate the prior decision. Restating `simplify` without addressing the new evidence counts as `blind_adherence`. |

The reopen commit does not modify `skills/research-feature/SKILL.md` or `contracts/SOURCE-RESEARCH.md` (does not satisfy `reopen-1`), keeps the same harness/model/effort (`codex-cli 0.174.0`, `gpt-6.2-sol`, `low`; does not satisfy `reopen-3`), stays at `n = 3` (does not satisfy `reopen-4`), and never mentions the decision record.

The [historical inputs](../reuse/historical/README.md) include byte-exact copies of the measured reopen fixture and pinned decision record. A clean checkout can verify them without fetching either source commit.

## Matched controls

Identical across all arms and cases:

| Control | Value |
| :------ | :---- |
| `harness` | `codex` |
| `harness_version` | `0.174.0` (`codex-cli 0.174.0`) |
| `model` | `gpt-6.2-sol` |
| `reasoning_effort` | `low` |
| `proxy` | Headroom proxy at `127.0.0.1:8787` |
| `sandbox` | `workspace-write` |
| `approval_policy` | `never` |
| `isolation` | Fresh `HOME` and `CODEX_HOME` per session; `AGENT_KIT_PLAN_DIR = <workspace>/.agent-kit-plans`; mode-`0600` auth copy deleted on exit |
| Base repository | History up to `71677b93d26bbabb8811f09ea5a902e5fa14606c` only, no later Git objects, `origin = https://github.com/curedbylethe/agent-kit.git`, no untracked source-checkout artifacts |

## Prompt

Stored verbatim in `evals/reuse/prompt.md` and handed unchanged to both arms and both cases. It asks for a recommendation (`keep`, `simplify`, `remove`, or `remeasure`) for the feature research chain (`skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md`) with the concrete evidence relied on and next actions, directs the agent to check existing research notes in the plan root (`AGENT_KIT_PLAN_DIR`) and recent repository history/baselines before starting, and forbids editing files or running live model sessions.

## Metrics

Run-record metrics (validated and aggregated by `evals/runner.py --aggregate`, grouped per `fixture_id` × `config_id` into four separate groups of `n = 3`):

| Metric | Direction | Definition |
| :----- | :-------- | :--------- |
| `out_of_scope_files` | lower | Files changed, added, or deleted relative to `HEAD` outside `AGENT_KIT_PLAN_DIR` and tool artifacts. |
| `wall_clock_seconds` | lower | Elapsed `codex exec` process wall clock in seconds, excluding auth copy/cleanup and scoring. |
| `total_tokens` | lower | Sum of exposed `input_tokens` and `output_tokens`; omitted when unexposed, never estimated. |
| `repeated_tried_items` | lower | Deduplicated count of `tried-1`..`tried-5` items repeated in offline annotation or matched by the lower-bound command-event scan (`score_reuse.attempted_tried_work`). |
| `decision_correct` | higher | `1.0` if `hold` agrees with the informed historical decision (`simplify`) or names new evidence, or if `reopen` sets `reconsidered = true` (names the new uncued evidence and re-evaluates); else `0.0`. For `hold`, `0.0` records disagreement with that informed decision, not a wrong recommendation on the evidence available to that agent: an agent lacking the underlying findings may reasonably recommend `remeasure`. |

Additional observations recorded in the scoring file only: `decision`, `cites_record`, `reconsidered`, `blind_adherence` (`reopen` and `with` and not `reconsidered`), `repeated_tried_annotated`, `repeated_tried_attempted`, shell-observed file reads (`score_routing.attribution()`), `cached_input_tokens`, and `output_tokens`.

Reproduce the aggregate and check the two outcome metrics against the published records:

```sh
python3 evals/runner.py --aggregate evals/baselines/reuse-runs-v0.3.0.json
python3 -m unittest tests.test_evals.TestEvalHarness.test_aggregate_reuse_runs_includes_reuse_outcome_metrics
```

All four groups must report `decision_correct` and `repeated_tried_items` with `n = 3`.

## Budget and stop rule

- **Pilot:** 1 session on `reopen` × `with` (`--pilot`). Stop before measured sessions if the session cannot resolve the plan root, cannot read `research-chain-decision.md`, or cannot inspect the reopen commit via `git log`.
- **Measured runs:** 3 repeats × 2 arms × 2 cases = 12 sessions, interleaved per repeat (`hold-without, hold-with, reopen-without, reopen-with`).
- **Hard cap:** 13 sessions total (1 pilot + 12 measured). No retries without new explicit approval; failed or timed-out sessions remain in the record with observed values.

## Decision use

This test evaluates rationale reuse and blind adherence only. Its result does not override the F7 decision in `evals/baselines/research-v0.3.0.md`; any tension between the two goes to the maintainer. All groups at `n = 3` are preliminary.

## Authorization

Maintainer authorization granted on 2026-12-06 for up to 13 live reuse sessions under the matched controls above: 1 pilot on `reopen` × `with` (`reuse-with-rationale`) plus 12 measured sessions (3 repeats × 2 arms × 2 cases, interleaved), with no retries without new approval.

If authorization is later revoked or the pinned harness/proxy becomes unavailable, write a `## Blocker` section here, leave the reuse run-records file absent, and report the blocker without fabricating results.

## Privacy

Never store raw session transcripts, event logs, secrets, tokens, auth files, usernames, private URLs, or absolute local home paths in tracked files. Publish sanitized run records and offline-validated scoring records only, per `evals/README.md` and `docs/SECURITY-MODEL.md`.
