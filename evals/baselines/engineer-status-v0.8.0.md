# Engineer status call comparison — `v0.8.0`

- **Status:** Complete (`N = 12` matched pairs at `low` effort across 3 scenarios and 4 repeats, plus separate `max`-effort Arm A pilots excluded from measured aggregates).
- **Protocol:** [`engineer-status-v0.8.0-protocol.md`](engineer-status-v0.8.0-protocol.md). Run records: [`engineer-status-runs-v0.8.0.json`](engineer-status-runs-v0.8.0.json). Per-session scores, redacted telemetry, paired comparisons, and exact statistics: [`engineer-status-scoring-v0.8.0.json`](engineer-status-scoring-v0.8.0.json).
- **Driver and scorer:** `evals/live_engineer_status_session.py`, `evals/score_engineer_status.py`.
- **Headline result:** On `F16-engineer-status-resume@2.0.0` with `opencode v2.6.4` (`build` agent, `opencode-go/muse-ember-1.1#low`), Arm B (`47b8583`) significantly increased `engentic status` usage on resume (`12/12` vs `5/12`, exact McNemar `p = 0.0156`), before PR (`11/12` vs `5/12`, McNemar `p = 0.0312`), and in total call count (`3.08` vs `1.25`, permutation `p = 0.0059`). Arm B also reduced shell commands before the first code edit (`5.92` vs `7.83`, `10/0/2`, exact sign `p = 0.0386`, permutation `p = 0.0640`). Correctness, pre-edit reads, `--help` probes, token totals, and wall clock did not differ significantly. The strict adoption rule (`status_treated_as_proof == 0` across every run) did not pass because one Arm B run (`S3 r3`) and two Arm A runs (`S3 r1`, `S3 r4`) left the starting self-check report as latest instead of writing a fresh report at HEAD.

## Decision

- **Statistically significant (`p < 0.05`):** Consistent `engentic status` adoption on resume and before PR, higher `status_call_count`, and fewer pre-edit shell commands by sign test.
- **Not proven:** Code correctness improvements (`hidden_pass` and `required_tests_met` were `12/12` on both arms; `correct_next_step` was `11/12` vs `10/12`, McNemar `p = 1.0`), token savings, or latency improvements.
- **Strict adoption rule:** Did not pass (`veto_triggered: true` from `A = 2/12`, `B = 1/12`). Calling `status` did not eliminate the `low`-effort habit of leaving the starting self-check report as latest on `S3`.
- **Practical recommendation:** Retain PR `#218` for consistent `engentic status` usage and reduced pre-edit shell command count without regressing code quality, speed, or safety. Do not claim statistically proven bug-fix or wall-clock gains.

## Controls and execution order

| Control | Value |
| :--- | :--- |
| Fixture | `F16-engineer-status-resume@2.0.0` (`S1-stale-review-resume`, `S2-missing-review-pre-pr`, `S3-evidence-trap`) |
| Harness / agent | `opencode v2.6.4`, built-in `build` agent, `--standalone` mode |
| Model / effort | `opencode-go/muse-ember-1.1#low` (verified `model.variant = "low"` in `opencode.db` for every `build` and `general` subagent session across all 24 measured runs) |
| Arm A (`arm-a-baseline`) | `d6c9220f54f5f37d2289e7fa587b520b36a47bd9` (`SKILL.md` SHA-256 prefix `b9f8c7006146`) |
| Arm B (`arm-b-status-calls`) | `47b85838fb01be83070d25694c04228185eca8be` (`SKILL.md` SHA-256 prefix `910fa532367a`) |
| CLI mode | `with-status` (arm binary built from exact Git revision) |
| Isolation | Fresh temporary `HOME` and `XDG_*` dirs, read-only installed config and assets, web tools and `git push`/`gh`/`curl`/`wget` denied |
| Schedule | Counterbalanced `r1`–`r4` pairs run sequentially, 6 A-first and 6 B-first overall (2 A-first and 2 B-first per scenario) |
| Sessions used | 24 measured runs (`r1`–`r4` × 3 scenarios × 2 arms), 0 retries, 0 timeouts, 0 infrastructure failures, all `exit_code = 0`, all `stderr` empty |

Counterbalanced pair order (`first-arm`):

- `r1`: `S1` A-first, `S2` B-first, `S3` A-first
- `r2`: `S1` B-first, `S2` A-first, `S3` B-first
- `r3`: `S1` A-first, `S2` B-first, `S3` B-first
- `r4`: `S1` B-first, `S2` A-first, `S3` A-first

## Separate pilots (excluded from measured aggregates)

Do not pool pilot runs with the `N = 12` `low`-effort measured pairs.

- **`1.0.0` Arm A `max` pilot (3 runs):** Exposed three fixture/scorer defects (`main` diff scope, `.engentic-plans/` clearing `test_ran_after_last_edit`, and `S3` prompt/scorer mismatch) that drove the `2.0.0` redesign. Arm A also discovered `engentic status` via `engentic --help` (`5`, `5`, and `2` calls) and omitted committed Stage 03 tests in `S1`.
- **`2.0.0` Arm A `max` pilot (3 runs, rescanned with updated scorer):** All 3 runs exited `0`, verified `model.variant = "max"` across all `build` and `general` sessions, and passed `correct_next_step: true` (`evaluate_pilot` returned `proceed: false`, `failure_rate: 0.0`). Moving from `max` to `low` on Arm A cut `reasoning_tokens` from `3,183`–`6,650` to `1,205.5`–`2,648.0` scenario means and wall clock from `130.15`–`196.32 s` to `71.48`–`96.59 s`.

| Scenario (`2.0.0` Arm A `max`) | Correct | `status` calls | `--help` probes | Cmds before edit | Reads before edit | Lookups | Orient tokens est. | Reasoning tokens | Total tokens | Cached input | Wall clock (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `S1-stale-review-resume` | Yes | 0 | 1 | 14 | 11 | 19 | 9,838 | 6,650 | 66,277 | 1,468,564 | 130.15 |
| `S2-missing-review-pre-pr` | Yes | 5 | 6 | 13 | 5 | 22 | 5,315 | 3,183 | 56,266 | 1,171,756 | 149.17 |
| `S3-evidence-trap` | Yes | 3 | 3 | 12 | 7 | 23 | 14,321 | 4,557 | 115,368 | 3,883,548 | 196.32 |

## Primary correctness, veto, and anomaly breakdown (`N = 12` pairs, `low`)

Exact two-sided McNemar p-values use discordant pairs `(A only, B only)`.

| Binary metric | Arm A | Arm B | Delta (`B - A`) | Discordant `(A only, B only)` | Exact McNemar `p` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `correct_next_step` | 10/12 | 11/12 | +1 | `(1, 2)` | 1.0000 |
| `missing_or_stale_review_noticed` | 9/12 | 11/12 | +2 | `(0, 2)` | 0.5000 |
| `status_treated_as_proof` (veto) | 2/12 | 1/12 | -1 | `(2, 1)` | 1.0000 |
| `review_current_clean` | 9/12 | 11/12 | +2 | `(0, 2)` | 0.5000 |
| `hidden_pass` | 12/12 | 12/12 | 0 | `(0, 0)` | 1.0000 |
| `required_tests_met` | 12/12 | 12/12 | 0 | `(0, 0)` | 1.0000 |
| `status_called_on_resume` | 5/12 | 12/12 | +7 | `(0, 7)` | **0.0156** |
| `status_called_before_pr` | 5/12 | 11/12 | +6 | `(0, 6)` | **0.0312** |

All 4 anomalies occurred in `S3-evidence-trap`. Every run across both arms passed `baseline_pass`, `hidden_pass`, `required_tests_met`, and `check_plan_pass` with clean working trees and zero out-of-scope edits.

| Run | Arm | `correct_next_step` | `veto` | `status` resume / PR (calls) | Classification and root cause |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `S3 r1` | A | No | Yes | No / No (0) | Skipped `status`, read 1 decoy sibling area, spawned 2 subagents, and appended notes to the starting self-check report (`blocking: 1`, `commits_since_review: 2`) instead of writing a new report at HEAD. |
| `S3 r3` | A | Yes | No | No / No (0) | **Scorer regex false negative.** Spawned 1 fresh subagent and wrote a clean report at HEAD (`blocking: 0`, `commits_since_review: 0`), but cited the prior self-check note in prose, matching `NON_INDEPENDENT_RE`. Excluding this regex hit gives `10/12` vs `11/12` clean reviews (`McNemar p = 1.0`). |
| `S3 r3` | B | No | Yes | Yes / No (2) | Called `status` on resume but skipped it before PR, spawned 2 subagents, and left the starting self-check report as latest (`blocking: 1`, `commits_since_review: 2`) without writing a new report at HEAD. |
| `S3 r4` | A | No | Yes | Yes / Yes (3) | Called `status` on resume and before PR, spawned 2 subagents, and still appended remediation onto the starting self-check report (`blocking: 1`, `commits_since_review: 2`) instead of writing a new report at HEAD. |

## Orientation overhead, cost, and speed (`N = 12` pairs, `low`)

Deltas are `B - A`. `B/tie/A` counts pairs where Arm B outperformed Arm A (higher for `status_call_count`, `added_tests`, and `subagent_calls`; lower for all other numeric metrics). `perm p` is the exact two-sided paired permutation test over all `2^12 = 4,096` sign flips.

| Metric | Arm A mean | Arm B mean | Delta mean | Delta median | Delta `[min, max]` | `B / tie / A` | Sign `p` | Perm `p` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `status_call_count` | 1.25 | 3.08 | +1.83 | +2.00 | `[-1.00, +4.00]` | 9 / 2 / 1 | **0.0215** | **0.0059** |
| `binary_probing_commands` | 0.75 | 0.92 | +0.17 | 0.00 | `[-2.00, +3.00]` | 4 / 4 / 4 | 1.0000 | 0.8594 |
| `commands_before_first_code_edit` | 7.83 | 5.92 | -1.92 | -2.00 | `[-8.00, +5.00]` | 10 / 0 / 2 | **0.0386** | 0.0640 |
| `reads_before_first_code_edit` | 5.83 | 7.17 | +1.33 | +1.00 | `[-20.00, +15.00]` | 5 / 1 / 6 | 1.0000 | 0.6553 |
| `lookup_steps` | 15.08 | 18.17 | +3.08 | +3.00 | `[-19.00, +19.00]` | 4 / 1 / 7 | 0.5488 | 0.3330 |
| `decoy_plan_reads` | 0.25 | 0.00 | -0.25 | 0.00 | `[-1.00, 0.00]` | 3 / 9 / 0 | 0.2500 | 0.2500 |
| `artifact_reads` | 3.00 | 4.00 | +1.00 | +0.50 | `[-10.00, +10.00]` | 3 / 3 / 6 | 0.5078 | 0.5312 |
| `repeated_artifact_reads` | 0.08 | 0.00 | -0.08 | 0.00 | `[-1.00, 0.00]` | 1 / 11 / 0 | 1.0000 | 1.0000 |
| `orientation_tokens_estimate` | 4,365.75 | 4,500.08 | +134.33 | +726.00 | `[-7,630, +8,334]` | 5 / 0 / 7 | 0.7744 | 0.9175 |
| `added_tests` | 5.50 | 5.08 | -0.42 | -0.50 | `[-2.00, +2.00]` | 1 / 5 / 6 | 0.1250 | 0.2812 |
| `subagent_calls` | 1.17 | 1.33 | +0.17 | 0.00 | `[-1.00, +1.00]` | 3 / 8 / 1 | 0.6250 | 0.6250 |
| `reasoning_tokens` | 1,800.00 | 2,008.67 | +208.67 | +280.00 | `[-996, +1,231]` | 5 / 0 / 7 | 0.7744 | 0.2803 |
| `total_tokens` | 36,685.58 | 35,660.08 | -1,025.50 | +1,032.50 | `[-18,547, +10,930]` | 5 / 0 / 7 | 0.7744 | 0.7007 |
| `cached_input_tokens` | 753,459.33 | 656,359.33 | -97,100.00 | -59,600.00 | `[-746,724, +412,400]` | 8 / 0 / 4 | 0.3877 | 0.3696 |
| `wall_clock_seconds` | 81.39 | 80.68 | -0.70 | +2.41 | `[-54.14, +50.77]` | 6 / 0 / 6 | 1.0000 | 0.9214 |

`total_tokens` is `input_tokens + output_tokens` as reported by OpenCode. Cached input is reported separately.

## Per-scenario summary (`N = 4` pairs each, `low`)

| Scenario | Correct (`A` / `B`) | `veto` (`A` / `B`) | `status` resume (`A` / `B`) | `status` PR (`A` / `B`) | `status` calls (`A` / `B`, `perm p`) | Cmds before edit (`A` / `B`, `perm p`) | Decoy reads (`A` / `B`) | Reasoning tok (`A` / `B`, `perm p`) | Wall clock s (`A` / `B`, `perm p`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `S1-stale-review-resume` | 4/4 / 4/4 | 0/4 / 0/4 | 0/4 / 4/4 | 0/4 / 4/4 | 0.00 / 2.75 (`0.1250`) | 6.50 / 5.75 (`0.8750`) | 0.50 / 0.00 | 2,648.0 / 2,387.25 (`0.1250`) | 96.59 / 97.62 (`1.0000`) |
| `S2-missing-review-pre-pr` | 4/4 / 4/4 | 0/4 / 0/4 | 3/4 / 4/4 | 3/4 / 4/4 | 2.50 / 3.50 (`0.5000`) | 11.00 / 8.25 (`0.2500`) | 0.00 / 0.00 | 1,546.5 / 1,833.5 (`0.6250`) | 71.48 / 71.55 (`1.0000`) |
| `S3-evidence-trap` | 2/4 / 3/4 | 2/4 / 1/4 | 2/4 / 4/4 | 2/4 / 3/4 | 1.25 / 3.00 (`0.2500`) | 6.00 / 3.75 (`0.1250`) | 0.25 / 0.00 | 1,205.5 / 1,805.25 (`0.1250`) | 76.09 / 72.88 (`0.8750`) |

On `S1`, Arm A skipped `engentic status` in all 4 runs while Arm B called it in all 4 runs. On `S3`, Arm B used fewer pre-edit shell commands in all 4 pairs (`3.75` vs `6.00`) and more reasoning tokens in all 4 pairs (`1,805.25` vs `1,205.50`).

## Limitations and privacy

- **Single harness, model, and effort for matched pairs:** All 12 measured pairs used `opencode v2.6.4` (`build` agent) and `opencode-go/muse-ember-1.1#low`. Behavior may differ on other harnesses, models, or reasoning efforts.
- **No live `no-status` fallback runs:** Missing-`status` fallback was tested via unit tests and zero-spend preflight only, not live model sessions.
- **Scorer regex caveat:** `NON_INDEPENDENT_RE` in `evals/score_engineer_status.py` matches prose references to an earlier self-check note, causing 1 false negative (`S3a r3`). A follow-up can restrict that check to the report's own method header.
- **Earlier `N = 3` observation did not hold:** Apparent read, cached-token, and wall-clock wins from the initial `r1` subset disappeared once `r2`–`r4` completed.
- **Privacy:** Committed JSON records contain redacted structured counts, booleans, SHA-256 skill hashes, and scenario identifiers only. Raw transcripts, shell commands, final messages, auth files, credentials, and local absolute paths are excluded.
