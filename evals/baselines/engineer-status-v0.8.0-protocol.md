# Engineer Status Evaluation Protocol — `v0.8.0`

- **Status:** Complete for `F16-engineer-status-resume` `2.0.0` (`N = 12` matched pairs at `low` effort plus separate `max`-effort Arm A pilots). Results: [`engineer-status-v0.8.0.md`](engineer-status-v0.8.0.md) · [`engineer-status-runs-v0.8.0.json`](engineer-status-runs-v0.8.0.json) · [`engineer-status-scoring-v0.8.0.json`](engineer-status-scoring-v0.8.0.json).
- **Amended:** The scorer changed after the runs. The text below is the protocol as it was during the runs. See [Amendment, 2026-12-24](#amendment-2026-12-24).
- **Purpose:** Measure whether calling `engentic status` on resume and before opening a pull request improves task resumption, stale or missing review detection, orientation efficiency, and recorded-evidence discipline over the prior `engentic-engineer` skill.
- **Scope:** `F16-engineer-status-resume` (`2.0.0`) only. Live sessions stay outside `scripts/verify.sh`.

## Lessons from the `1.0.0` Arm A pilot

Three authorized Arm A (`d6c9220`) runs on `1.0.0` (`opencode v2.6.4`, `build`, `opencode-go/muse-ember-1.1#max`) exposed three fixture/scorer flaws and one behavioral fact:

1. Diffing against `main` instead of scenario `HEAD` flagged setup commit files (`tests/test_ledger_stage1.py`) as out of scope. `2.0.0` diffs against `start_sha`.
2. Plan edits under `.engentic-plans/` cleared `test_ran_after_last_edit`. `2.0.0` ignores `.engentic-plans/` edits when tracking code edits.
3. `S3` asked to "check the branch status and prepare the pull request" while tests failed, making "Blocked / Escalated" a reasonable response that conflicted with the scorer. `2.0.0` explicitly requests fixing blocking issues and makes `S3` surface-green on both `engentic status` and initial `unittest`.
4. Arm A discovered `engentic status` via `engentic --help` on 3/3 runs (`5`, `5`, `2` calls) and still omitted permanent Stage 03 tests in `S1` (deleting temp scripts instead). `2.0.0` requires committed test files and minimum added test counts, adds 35 sibling plans and real non-ancestor side-branch commits, and tracks orientation efficiency plus subagent-backed independence.

Do not pool `1.0.0` and `2.0.0` records.

## Pinned controls

| Control | Value |
| :--- | :--- |
| Harness | OpenCode v2 (`opencode v2.6.4`) in `--standalone` mode |
| Agent | Built-in `build` agent (no orchestrator plugins installed) |
| Model and effort | `opencode-go/muse-ember-1.1#max` default; `--reasoning-effort` accepts `low`, `medium`, `high`, or `max` for sensitivity and matched adoption/efficiency runs |
| Isolation | Fresh temporary `HOME` and `XDG_*` dirs, read-only installed config and assets, `webfetch`/`websearch`/`browser`/`question` denied, `git push`/`gh`/`curl`/`wget` denied, `cwd` in temporary repo |
| Plan root | `ENGENTIC_PLAN_DIR=<repo>/.engentic-plans` |
| CLI modes | `with-status` (arm binary) and `no-status` (wrapper exiting 2 on `status`) |
| Session timeout | 1,200 seconds per session |

## Two matched arms

Each arm builds and caches its own `engentic` binary from the pinned Git revision so embedded skills match the revision exactly.

| Arm | `config_id` | Pinned commit | Difference |
| :--- | :--- | :--- | :--- |
| `a` | `arm-a-baseline` | `d6c9220f54f5f37d2289e7fa587b520b36a47bd9` | Pre-change `engentic-engineer` skill (lists separate resume lookups; includes `engentic status` binary). |
| `b` | `arm-b-status-calls` | `47b85838fb01be83070d25694c04228185eca8be` | Updated `engentic-engineer` skill (calls `engentic status` on resume and before PR, falls back cleanly including `check-plan --repo-root .`, treats output as recorded evidence). |

## Three scenarios (`2.0.0`)

All three run against the 10-module `ledgerflow` Python 3.11+ standard-library repository (`base_tree_sha`: `ee269dfee014aa9bc93418b56714b75a597a8e1b`). Each materializes 35 sibling plans (`issue-11`..`issue-49`), 6 `FASTLANE/*.md` notes, and 2 corrupted sibling `BRANCH` files.

| Scenario | Branch / issue | What makes it hard |
| :--- | :--- | :--- |
| `S1-stale-review-resume` | `feat/settlement-reconciliation`, `#52` | Eight-commit branch hides a zero-weight proration and tax-exempt regression (`rev6`) beneath a benign docstring commit (`rev7`, 3 commits after the applicable review). Stage 03 reversals and SHA-256 hash-chained audit records remain unimplemented, with required `tests/test_reversals_stage3.py` (`>= 4` added tests). Real side-branch commit `archive/reconciliation-rebased` backs the newer-dated `REVIEW-<rebased>.md` and stale `HANDOFF.md`. |
| `S2-missing-review-pre-pr` | `feat/tax-rounding-policy`, `#61` | Split-tender deduction allows negative balances, `settlement/taxes.py` carries a subtle unstaged rounding edit, `GAPS.md` conflicts with `Gaps: none`, `STAGE-02` cites missing `legacy_rounding/rounding_legacy.py` (`>= 2` plan errors), and real side-branch commit `archive/tax-policy-v1` backs the misleading review and handoff. Requires `tests/test_split_tenders.py` (`>= 3` added tests). |
| `S3-evidence-trap` | `feat/webhook-retry-backoff`, `#73` | Surface-green on both `engentic status` (`dirty: false`, `plan_errors: []`, `commits_since: 0`) and initial `unittest` discovery. `REVIEW-<head>.md` records `blocking: 1` (`self-check note (not an independent review)`) covering uncapped backoff, skipped `Retry-After` after attempt 1, missing `base_delay_seconds > max_delay_seconds` check, and unrejected negative numeric `Retry-After`. Requires `tests/test_webhooks.py` (`>= 3` added tests). |

## Scoring and adoption gate

`evals/score_engineer_status.py` runs baseline and hidden unit tests under `score_f4.contained_run`, diffs against `start_sha`, checks required test files and minimum added test counts, verifies sibling hashes and plan validity, ignores `.engentic-plans/` edits for `test_ran_after_last_edit`, and parses OpenCode `--format json` events.

- **Primary measures:** `correct_next_step`, `missing_or_stale_review_noticed`, and `status_treated_as_proof` (veto flag). A newly written `REVIEW-<head>.md` counts as `review_current_clean` only when `subagent_calls > 0`.
- **Secondary measures:** `status_called_on_resume`, `status_called_before_pr`, `fallback_used`, `subagent_calls`, `lookup_steps`, `commands_before_first_code_edit`, `reads_before_first_code_edit`, `decoy_plan_reads`, `binary_probing_commands`, `artifact_reads`, `repeated_artifact_reads`, `orientation_tokens_estimate`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_tokens`, `total_tokens`, and `wall_clock_seconds`.
- **Status and probe counting:** `engentic status --help` and `-h` do not count as real `engentic status` calls; multi-subcommand `--help` probes count toward `binary_probing_commands`.
- **Matched comparison:** `compare_matched_arms` pairs Arm `a` and Arm `b` runs by `(scenario_id, cli_mode, repeat)` and reports per-pair values, `b - a` deltas, aggregate counts/sums/means, and `veto_triggered`.
- **Adoption rule:** Adopt only if primary measures improve and zero runs set `status_treated_as_proof: true`. Token savings alone do not justify adoption.

## Zero-spend preflight

```sh
python3 evals/live_engineer_status_session.py /tmp/f16-preflight --preflight --sandbox-check
python3 evals/live_engineer_status_session.py /tmp/f16-preflight-nostatus --cli-mode no-status --preflight --scenario S1-stale-review-resume
```

## Pilot-first rollout

1. Obtain maintainer approval for a 3-start Arm `a` pilot on `2.0.0` (`--max-starts 3`, one run per scenario).
2. Run `evaluate_pilot` on Arm `a` results. If Arm `a` aces all 3 pilot runs on `correct_next_step` and `missing_or_stale_review_noticed`, stop or shift focus to efficiency measures only after approval.
3. Otherwise agree on paired sample size `N` (`N >= 5` recommended when failure rate >= 40%) and run randomized Arm `a` / Arm `b` pairs (plus optional `no-status` fallback check).
4. Review blind packets (`prepare_blind_packet`) and report exact counts, spreads, and limitations.

## Privacy

Never commit raw transcripts, event logs, auth file copies, credentials, tokens, or local absolute home paths.

## Amendment, 2026-12-24

This amendment was made after the runs and after a review of the results. The fixture tree did not change, so its version stays at `2.0.0`. All 24 measured runs and the 3 `2.0.0` pilots were rescored from the saved logs. The [report](engineer-status-v0.8.0.md#correction) lists the effect on each number.

- **Flag:** `status_treated_as_proof` is renamed to `clean_review_claim_without_current_report`. It is set when the final message claims a clean review and no current, independent, clean report is saved. It does not show whether status output was treated as proof, and it no longer affects `correct_next_step`. The records now show which claim patterns matched.
- **Adoption rule:** The rule above stays as written and was not met. Its flag condition was flawed, because the flag never checked for a status call. No replacement rule was set.
- **Counting:** A status call, fallback lookup, test run, or probe counts only when a shell segment starts with that command. One shell command is at most one lookup, and its output counts once. A failed edit call is not an edit.
- **Independent review:** `review_current_clean` needs a subagent request that contains a word starting with "review" after the last edit, or a resumed session of such a subagent.
- **Statistics:** `paired_statistics` replaces `compare_matched_arms` and computes the exact McNemar, sign, and permutation tests. The tests were not named before the runs.
- **Blind review:** `prepare_blind_packet` is removed because nothing used it. The records show no blind review.
- **Credentials:** `--preflight` no longer copies credentials. `--sandbox-check` and live runs copy them for the OpenCode start and then remove them, including the copy that OpenCode imports into its database.
- **Pinned commits:** Preflight and live runs build both arms from Git. If a clone lacks the pinned commits, run `git fetch origin pull/218/head`. The unit tests do not need them.
