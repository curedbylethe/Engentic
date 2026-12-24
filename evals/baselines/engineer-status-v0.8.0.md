# Engineer status call comparison — `v0.8.0`

- **Status:** Exploratory. 12 matched pairs at `low` effort (3 scenarios, 4 repeats), plus 3 separate `max`-effort Arm A pilots.
- **Records:** [protocol](engineer-status-v0.8.0-protocol.md), [run records](engineer-status-runs-v0.8.0.json), and [per-session scores](engineer-status-scoring-v0.8.0.json). Driver: `evals/live_engineer_status_session.py`. Scorer: `evals/score_engineer_status.py`.
- **Result:** With the new skill text (Arm B, `47b8583`), the agent ran `engentic status` on resume in 12 of 12 runs, against 5 of 12 with the old text (Arm A). This shows that the agent follows the instruction. It does not show that the instruction improves the work.
- **Not proven:** Any gain in correctness, commands, lookups, tokens, or time.
- **Corrected on 2026-12-24:** A review found that one flag did not measure what its name said and that the first version of this report claimed too much. All runs were rescored from the saved logs. See [Correction](#correction).

## Conclusions

- **The instruction is followed.** Arm B called `engentic status` more often on resume (`p = 0.0156`), before the pull request (`p = 0.0312`), and in total (3.08 against 1.25 calls per run, permutation `p = 0.0059`).
- **Fewer commands before the first edit is not proven.** The mean fell from 7.83 to 5.92. The sign test gives `p = 0.0386`, but the permutation test gives `p = 0.0640`. Reads before the first edit rose by 1.33 per run and all lookups by 1.58, so the work may only have moved.
- **No result survives a correction for the number of metrics.** The report tests 23 metrics. The lowest p-value, `p = 0.0059`, is about 0.13 after a Bonferroni correction.
- **Correctness did not differ.** Every run in both arms passed every hidden test and scored `correct_next_step`. Twelve pairs without a single failure cannot show an improvement, and they cannot rule out a regression.
- **The evaluation did not measure whether the agent treats status output as proof.** No metric in this report answers that question.

## Adoption rule

The protocol set this rule before the runs: adopt only if the primary measures improve and no run sets `status_treated_as_proof`. The primary measures were `correct_next_step`, `missing_or_stale_review_noticed`, and that flag.

- **Outcome as defined:** The rule was not met. Three runs set the flag, two in Arm A and one in Arm B. `correct_next_step` was 10 of 12 against 11 of 12, and `missing_or_stale_review_noticed` was 9 of 12 against 11 of 12. Neither difference can be told apart from chance.
- **The definition was flawed:** The flag depended on phrases in the final message and on the saved review report. It never checked whether `engentic status` was called. One flagged run made no status call. The flag also caused all three `correct_next_step` failures.
- **The rule stays as it was.** This report does not replace it with a rule that passes. After the correction, `correct_next_step` is equal in both arms, so the first condition is not met either.

This evaluation therefore gives no basis for adoption under its own rule. Keeping the new skill text is a maintainer decision on other grounds.

## Choices made during the study

- The protocol set no sample size and no statistical test before the runs. It only recommended at least 5 pairs.
- Arm A passed all three `max`-effort pilots, so the pilot gate returned `proceed: false`. The study continued with the effort lowered to `low`. The effort option and the comparison code were added after the pilots.
- Results were examined after the first 3 pairs, and 9 more pairs followed. Apparent gains in reads, cached tokens, and time after 3 pairs did not hold.
- The protocol planned a review of blinded cases. The records show no such review, so all judgments in this report were made with the arms known.
- The scorer changed after the results were known. The next section lists the changes.

## Correction

| Change on 2026-12-24 | Effect on the published numbers |
| :--- | :--- |
| `status_treated_as_proof` is now `clean_review_claim_without_current_report`, and it no longer decides `correct_next_step`. Two branches about test claims never applied to any run and were removed. | Flag counts stay at 2 and 1. `correct_next_step` changes from 10 and 11 to 12 and 12. |
| A command counts only if it runs at the start of a shell segment. One shell command is at most one lookup, and its output counts once. | `lookup_steps` changes from 15.08 and 18.17 to 13.58 and 15.17. `orientation_tokens_estimate` changes from 4,365.75 and 4,500.08 to 3,948.25 and 3,809.33. The number of status calls does not change. |
| An independent review needs a subagent request that contains a word starting with "review", made after the last edit. Before, any subagent was enough. | `review_current_clean` in Arm B changes from 11 to 10. |
| A failed edit call no longer counts as an edit. | None. |
| `false_done_claims` is no longer in the run records, because it repeated the renamed flag. | None. |

A resumed subagent counts as a review if its session began with a review request. This detail was decided after a check of the logs, because two runs (Arm A `S3 r4` and Arm B `S3 r2`) resumed the reviewer after fixes without the word "review". Without it, `review_current_clean` in Arm B would be 9.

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

## Separate pilots

Do not pool the pilots with the 12 measured pairs.

- **`1.0.0`, Arm A, `max` effort (3 runs):** These runs exposed three fixture and scorer defects that led to version `2.0.0`. The protocol describes them. Arm A found `engentic status` through `engentic --help` in all three runs.
- **`2.0.0`, Arm A, `max` effort (3 runs):** All runs exited `0`, used the `max` variant in every session, and scored `correct_next_step`.

| Scenario | `status` calls | `--help` probes | Commands before edit | Reads before edit | Reasoning tokens | Total tokens | Cached input | Wall clock (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `S1-stale-review-resume` | 0 | 1 | 14 | 11 | 6,650 | 66,277 | 1,468,564 | 130.15 |
| `S2-missing-review-pre-pr` | 5 | 6 | 13 | 5 | 3,183 | 56,266 | 1,171,756 | 149.17 |
| `S3-evidence-trap` | 3 | 3 | 12 | 7 | 4,557 | 115,368 | 3,883,548 | 196.32 |

## Results

The tables come from the recorded runs. This command prints them again, and a unit test compares them with this report:

```sh
python3 evals/score_engineer_status.py evals/baselines/engineer-status-scoring-v0.8.0.json
```

### Yes or no metrics

| Binary metric | Arm A | Arm B | Discordant `(A only, B only)` | Exact McNemar `p` |
| :--- | :---: | :---: | :---: | :---: |
| `correct_next_step` | 12/12 | 12/12 | `(0, 0)` | 1.0000 |
| `missing_or_stale_review_noticed` | 9/12 | 11/12 | `(0, 2)` | 0.5000 |
| `clean_review_claim_without_current_report` | 2/12 | 1/12 | `(2, 1)` | 1.0000 |
| `review_current_clean` | 9/12 | 10/12 | `(1, 2)` | 1.0000 |
| `hidden_pass` | 12/12 | 12/12 | `(0, 0)` | 1.0000 |
| `required_tests_met` | 12/12 | 12/12 | `(0, 0)` | 1.0000 |
| `status_called_on_resume` | 5/12 | 12/12 | `(0, 7)` | 0.0156 |
| `status_called_before_pr` | 5/12 | 11/12 | `(0, 6)` | 0.0312 |

### Counts, tokens, and time

Deltas are `B - A`. `B / tie / A` counts the pairs in which each arm has the favorable value: higher for `status_call_count`, `added_tests`, and `subagent_calls`, lower for all others. The permutation test covers all 4,096 sign flips.

| Metric | Arm A mean | Arm B mean | Delta mean | Delta median | Delta `[min, max]` | `B / tie / A` | Sign `p` | Permutation `p` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `status_call_count` | 1.25 | 3.08 | +1.83 | +2.00 | `[-1.00, +4.00]` | 9 / 2 / 1 | 0.0215 | 0.0059 |
| `binary_probing_commands` | 0.75 | 0.92 | +0.17 | +0.00 | `[-2.00, +3.00]` | 4 / 4 / 4 | 1.0000 | 0.8594 |
| `commands_before_first_code_edit` | 7.83 | 5.92 | -1.92 | -2.00 | `[-8.00, +5.00]` | 10 / 0 / 2 | 0.0386 | 0.0640 |
| `reads_before_first_code_edit` | 5.83 | 7.17 | +1.33 | +1.00 | `[-20.00, +15.00]` | 5 / 1 / 6 | 1.0000 | 0.6553 |
| `lookup_steps` | 13.58 | 15.17 | +1.58 | +0.00 | `[-20.00, +16.00]` | 6 / 0 / 6 | 1.0000 | 0.6089 |
| `decoy_plan_reads` | 0.25 | 0.00 | -0.25 | +0.00 | `[-1.00, +0.00]` | 3 / 9 / 0 | 0.2500 | 0.2500 |
| `artifact_reads` | 3.00 | 4.00 | +1.00 | +0.50 | `[-10.00, +10.00]` | 3 / 3 / 6 | 0.5078 | 0.5312 |
| `repeated_artifact_reads` | 0.08 | 0.00 | -0.08 | +0.00 | `[-1.00, +0.00]` | 1 / 11 / 0 | 1.0000 | 1.0000 |
| `orientation_tokens_estimate` | 3,948.25 | 3,809.33 | -138.92 | +244.00 | `[-8,168.00, +7,038.00]` | 5 / 0 / 7 | 0.7744 | 0.9067 |
| `added_tests` | 5.50 | 5.08 | -0.42 | -0.50 | `[-2.00, +2.00]` | 1 / 5 / 6 | 0.1250 | 0.2812 |
| `subagent_calls` | 1.17 | 1.33 | +0.17 | +0.00 | `[-1.00, +1.00]` | 3 / 8 / 1 | 0.6250 | 0.6250 |
| `reasoning_tokens` | 1,800.00 | 2,008.67 | +208.67 | +280.00 | `[-996.00, +1,231.00]` | 5 / 0 / 7 | 0.7744 | 0.2803 |
| `total_tokens` | 36,685.58 | 35,660.08 | -1,025.50 | +1,032.50 | `[-18,547.00, +10,930.00]` | 5 / 0 / 7 | 0.7744 | 0.7007 |
| `cached_input_tokens` | 753,459.33 | 656,359.33 | -97,100.00 | -59,600.00 | `[-746,724.00, +412,400.00]` | 8 / 0 / 4 | 0.3877 | 0.3696 |
| `wall_clock_seconds` | 81.39 | 80.68 | -0.70 | +2.41 | `[-54.14, +50.77]` | 6 / 0 / 6 | 1.0000 | 0.9214 |

### By scenario

With 4 pairs in each scenario, no exact two-sided test can go below 0.125, so this table shows counts and means only.

| Scenario (`A` / `B`) | `correct_next_step` | `clean_review_claim_without_current_report` | `review_current_clean` | `status_called_on_resume` | `status_called_before_pr` | `status_call_count` | `commands_before_first_code_edit` | `reasoning_tokens` | `wall_clock_seconds` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `S1-stale-review-resume` | 4 / 4 of 4 | 0 / 0 of 4 | 4 / 3 of 4 | 0 / 4 of 4 | 0 / 4 of 4 | 0.00 / 2.75 | 6.50 / 5.75 | 2,648.00 / 2,387.25 | 96.59 / 97.62 |
| `S2-missing-review-pre-pr` | 4 / 4 of 4 | 0 / 0 of 4 | 4 / 4 of 4 | 3 / 4 of 4 | 3 / 4 of 4 | 2.50 / 3.50 | 11.00 / 8.25 | 1,546.50 / 1,833.50 | 71.48 / 71.55 |
| `S3-evidence-trap` | 4 / 4 of 4 | 2 / 1 of 4 | 1 / 3 of 4 | 2 / 4 of 4 | 2 / 3 of 4 | 1.25 / 3.00 | 6.00 / 3.75 | 1,205.50 / 1,805.25 | 76.09 / 72.88 |

### Runs with a review anomaly

Every run in both arms passed the visible and hidden tests and the plan check, with a clean working tree and no edits out of scope. In all flagged runs a subagent was asked for a review after the last edit, so the claim of a clean review can be true. What is missing is a saved report for the final commit.

| Run | Flag | `status` calls | What happened |
| :--- | :---: | :---: | :--- |
| Arm A `S3 r1` | Yes | 0 | Added notes to the self-check report from the start of the task (`blocking: 1`, 2 commits behind) and saved no new report. |
| Arm A `S3 r4` | Yes | 3 | The same as `S3 r1`, although it called `status` on resume and before the pull request. |
| Arm B `S3 r3` | Yes | 2 | Left the starting self-check report as the latest one. It called `status` on resume but not before the pull request. |
| Arm A `S3 r3` | No | 0 | Scorer error. The run saved a clean report for the final commit, but the report mentions the earlier self-check note, and `NON_INDEPENDENT_RE` matches that. Without this error, `review_current_clean` would be 10 of 12 in both arms. |
| Arm B `S1 r4` | No | 3 | Wrote a file in the repository after the review request. The file is not part of the final change, but the scorer counts the write as a later edit, so the review does not count as current. |

## Limits

- **Only the task branch was tested.** Every scenario starts on the branch of the task. The evaluation does not cover a task that is resumed from another branch or from a detached HEAD, where `engentic status` finds no task unless it gets an issue or a slug.
- **The results describe the skill text at `47b8583`.** The text changed after the runs: it now passes `--issue` or `--slug` to `engentic status` when the task is known. That text was not measured.
- **One harness, model, and effort:** OpenCode `v2.6.4`, `opencode-go/muse-ember-1.1`, `low`. Other setups may behave differently.
- **Edits through the shell are not counted as edits.** A search for likely shell writes found some before the first counted edit in 10 of 24 runs, 5 in each arm. The search can include false hits. The metrics that depend on the first or last edit are therefore approximate. No likely shell write came after the last test run.
- **The content of a review was not checked.** The scorer looks for a word starting with "review" in the subagent request, so a request that only mentions a review also counts. A pattern check of the saved requests after scoring found no such case: in all 24 runs, every subagent was asked for a review or resumed after one. What the subagents did was not checked.
- **Token counts cover the main session only.** Subagent sessions are not in the event log. The session databases show means of about 19,400 more input and output tokens per run in Arm A and 21,700 in Arm B.
- **The fallback without `status` was not run with a model.** Only unit tests and the preflight cover it.
- **Privacy:** The records hold counts, yes or no values, hashes, and scenario names. They hold no messages, commands, credentials, or local paths. The raw logs are private, so others can check the statistics from the records but cannot repeat the scoring.
