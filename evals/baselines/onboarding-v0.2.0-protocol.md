# Onboarding Comparison Protocol — `v0.2.0` (definition only)

This document defines how the future `v0.2.0` command-line launcher and project
initializer will be compared with the measured `v0.1.0` onboarding observations.
It defines vocabulary, controls, and procedure only. It records no `v0.2.0`
values: the launcher and initializer are not implemented, so every measurement
they would produce is deferred until implementation lands.

Reference observations:

- Measured record: `evals/baselines/onboarding-v0.1.0.md`
- Sanitized run records: `evals/baselines/onboarding-runs-v0.1.0.json`

## Conditions

| Condition | `config_id` | Description |
| :--- | :--- | :--- |
| A | `variant-a-vanilla` | Native agent without `agent-kit` skills. No installer or initializer steps. |
| B | `variant-v0.1.0` | `v0.1.0` install-only experience. Data comes from the measured record named above; do not re-measure it. |
| C | `variant-v0.2.0` | `v0.2.0` command-line launcher plus project initializer. All commands are placeholders until implementation. |

Condition B is the existing reference. Conditions A and C are future live
trials. Condition A establishes the no-skills reference; C is the candidate.

## Controls

Capture these fields for every run record. Keep every field identical across
compared groups; only `config_id` may differ.

| Control | Capture method | Requirement |
| :--- | :--- | :--- |
| `harness` | Run-record field | Identical across compared groups. |
| `harness_version` | Harness `--version` output | Pin the binary version; do not use `n/a` for a live trial. |
| `model` | Run-record field | Identical model ID across compared groups. |
| `reasoning_effort` | Run-record field | Identical effort setting across compared groups. |
| OS | Host identity (for example, Darwin/macOS `arm64`) | Identical across compared groups. |
| Python version | `python3 --version` | Identical across compared groups. |
| Repository commit | `git rev-parse HEAD` | Identical checkout commit across compared groups. |
| `fixture_version` | Run-record field | Identical across compared groups. |

Condition B's existing record lists `model` and `reasoning_effort` as `none` and
`harness_version` as `n/a` because no live harness ran. That is why B's existing
observations are not directly comparable to live trials without an explicit
limitation note; do not silently treat those fields as matched controls.

No pooled means. The runner groups and compares only by its control fields
(`fixture_id`, `fixture_version`, `harness`, `harness_version`, `model`,
`reasoning_effort`) plus `config_id`. OS, Python version, and repository commit are
procedural controls: record them and keep them identical, but the runner does not
enforce them, so a mismatch there silently widens the comparison. Aggregate each
control group independently and compare only matched control groups. Do not combine
condition results into one overall mean.

## Metrics

Record the five onboarding metrics from `evals/README.md` under `metrics`. All
five are finite numbers; lower is better for each. Omit or set `null` metrics
that were not observed; the runner skips `null` values.

| Metric | Unit |
| :--- | :--- |
| `install_wall_clock_seconds` | seconds |
| `manual_config_steps` | count |
| `clarifications_required` | count |
| `setup_failures` | count |
| `time_to_first_task_seconds` | seconds |

`time_to_first_task_seconds` must be measured the same way as in
`evals/baselines/onboarding-v0.1.0.md`: from the start of onboarding in the
fresh environment to the first successful task execution there, stopping the
timer on first successful completion. That measurement is still pending in the
reference record; do not copy a value from elsewhere or estimate one.

Use the run-record shape unchanged from `evals/README.md`: `run_id`,
`fixture_id` set to `onboarding-v0.1.0`, `fixture_version`, `harness`,
`harness_version`, `model`, `reasoning_effort`, `config_id`, and `metrics`.
Sanitize records before storage: no raw transcripts, usernames, absolute home
paths, or local machine paths.

## Procedure

Use an isolated `--home` for every step; never write into real global
configuration. Use fresh temporary HOMEs and collect `N = 3` runs per condition.
Each run starts from a fresh environment and a fresh session.

For each of the three harnesses named in the reference record — `claude-code`,
`codex`, and `opencode` — run these steps in order. The first-task step may start
with one harness and expand later, but report which harness was covered.

1. Dry-run: `./install.sh --home <tmp>/home --dry-run`
2. Apply: `./install.sh --home <tmp>/home --apply --only <harness>`
3. Doctor: `./install.sh --home <tmp>/home --doctor --only <harness>`
4. Launcher version and help invocations: `<launcher> --version` and
   `<launcher> --help`
5. Project initializer in an empty directory: `<initializer> <project-dir>`
6. One first-task invocation in the newly configured project, timed as
   `time_to_first_task_seconds`: `<first-task-command>`

`<launcher>`, `<initializer>`, and `<first-task-command>` are placeholders.
The exact verbs, flags, and output semantics come at implementation time; do
not guess a command name or treat a placeholder as a runnable command. Steps 1–3
use the installer flags already exercised in the reference record. For condition
A, skip the launcher and initializer steps and record them as not applicable.

Condition B is not re-run: use the existing measured record. Conditions A and C
use the procedure above. Record exit codes, one-line summaries, and observed
metric values only; retain no raw logs.

## Aggregation and comparison

Collect run records in JSON, then aggregate and compare with the existing
runner:

```sh
python3 evals/runner.py --aggregate evals/baselines/onboarding-runs-v0.1.0.json \
  --compare <candidate>.json \
  --baseline-config variant-v0.1.0 \
  --candidate-config variant-v0.2.0
```

`<candidate>.json` stands for the candidate run records and becomes a real
relative path once those records exist. The `--aggregate` half of the command is
valid today against the existing records. Replace the `--compare` filename and
candidate `config_id` when evaluating condition A.

`N = 3` meets `min_repeated_runs` but stays `preliminary`: the runner flags any
group with `n < 5` as preliminary. Report spread instead of a point estimate,
and report mean, min, max, spread, standard deviation, sample count, and
limitations for every group. Unobserved metrics stay omitted or `null`; they
are not zeros.

Comparison is matched-control only. `--baseline-config` and `--candidate-config`
select one `config_id` per side; the runner then matches groups by control tuple.
It never pools unlike controls into a single mean. A missing group, an
incompatible control tuple, an ambiguous group, or a missing metric makes the
comparison incomplete.

## Decision rule

For every metric, report baseline and candidate mean, min, max, spread, and
delta with direction. Delta direction follows the rubric: all five onboarding
metrics are `lower_is_better`, so a decrease is favorable and an increase is
unfavorable.

Call a change **improved** only when both hold:

1. The matched control set is complete (`complete: true` from the comparison
   output): no missing, incompatible, or ambiguous groups, and no missing
   metrics.
2. The delta direction agrees with the rubric for that metric.

Otherwise call the change **inconclusive**. State the specific blocker: missing
or incompatible matched group, missing metric, preliminary `n < 5`, unmeasured
control field such as `model` set to `none` or `harness_version` set to `n/a`, or
a direction that disagrees with the rubric. An omitted or `null` metric is never
an improvement. An incomplete comparison never yields an improvement claim even
if some deltas are favorable.

## Deferred measurement

The project initializer has no implementation. Until the launcher and
initializer land, this file is a definition: conditions, controls, metrics,
procedure, aggregation, and decision rule are specified, but no `v0.2.0`
observation exists. Do not fabricate values, do not fill metric placeholders
with estimates, and do not present a comparison result before real run records
are collected and the matched control set is complete.
