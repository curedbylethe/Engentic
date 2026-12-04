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

Condition B is a deterministic install-only record: `model` and
`reasoning_effort` are `none`, and `harness_version` is `n/a`, because no live
harness ran. Conditions A and C are live trials with real control values. The
runner matches groups by `model` and `harness_version`, so B cannot match A or C.
Run two separate pairings:

- **Install comparison.** B against a `v0.2.0` install record captured the same
  deterministic way, with `model: none`, `reasoning_effort: none`, and
  `harness_version: n/a`. Compare the four install metrics only:
  `install_wall_clock_seconds`, `manual_config_steps`,
  `clarifications_required`, and `setup_failures`.
- **Live comparison.** A against C with real matched controls. Compare all five
  metrics, including `time_to_first_task_seconds`. B is an unmatchable reference
  for live metrics: report it as a limitation, never as a baseline group.

## Controls

Capture these fields for every run record. The matched-control rule is defined in
`evals/README.md`; `config_id` is the only value allowed to differ.

| Control | Capture method | Requirement |
| :--- | :--- | :--- |
| `harness` | Run-record field | Identical across compared groups. |
| `harness_version` | Harness `--version` output | Pin the binary version for live trials; `n/a` only in deterministic install records. |
| `model` | Run-record field | Identical model ID across compared groups; `none` only in deterministic install records. |
| `reasoning_effort` | Run-record field | Identical effort setting across compared groups; `none` only in deterministic install records. |
| OS | Host identity (for example, Darwin/macOS `arm64`) | Identical across compared groups. |
| Python version | `python3 --version` | Identical across compared groups. |
| Repository commit | `git rev-parse HEAD` | Identical checkout commit across compared groups. |
| `fixture_version` | Run-record field | Identical across compared groups. |

The runner groups by `fixture_id`, `fixture_version`, `harness`,
`harness_version`, `model`, and `reasoning_effort`, plus `config_id`. OS, Python
version, and repository commit are procedural controls: record them and keep them
identical, but the runner does not enforce them, so a mismatch silently widens the
comparison.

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

`--aggregate` reads run records; `--compare` reads a summary produced by
`--aggregate`. The files are not interchangeable. The runner treats the
`--aggregate` file as the candidate and the `--compare` file as the baseline.

```sh
# once: turn the v0.1.0 records into a baseline summary
python3 evals/runner.py --aggregate evals/baselines/onboarding-runs-v0.1.0.json > <baseline-summary>.json

# per comparison: candidate records to --aggregate, baseline summary to --compare
python3 evals/runner.py --aggregate <candidate-runs>.json --compare <baseline-summary>.json \
  --baseline-config variant-v0.1.0 --candidate-config variant-v0.2.0
```

`<candidate-runs>.json` holds the candidate run records. For the live A–C pairing,
aggregate A's records into the baseline summary and use
`--baseline-config variant-a-vanilla --candidate-config variant-v0.2.0`. For the
install B–`v0.2.0` pairing, keep the candidate's `model` and `harness_version`
identical to B's `none` and `n/a` values, or the groups do not match.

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
delta with direction. All five onboarding metrics are `lower_is_better`, so a
decrease is favorable.

Map every metric to one of four outcomes:

| Outcome | Condition |
| :--- | :--- |
| **improved** | The comparison is complete, every gating condition below holds, and the delta favors the candidate. |
| **regressed** | The comparison is complete and the delta opposes the candidate (the runner's `regressions` list). |
| **unchanged** | The comparison is complete and the delta is zero (the runner's `unchanged` list). |
| **inconclusive** | Any gating condition fails, or the delta is not evaluable. |

A complete comparison requires all of these. The runner's `complete: true` checks
only group matching and a non-zero `compared_metrics` count, so verify the rest
yourself:

1. No missing, incompatible, or ambiguous groups.
2. At least five samples per compared group; fewer is preliminary
   (`evals/README.md`).
3. Every metric expected for the pairing is present on both sides.
4. For a live pairing, `model` and `harness_version` carry real values, not
   `none` or `n/a`; the deterministic install pairing uses `none` and `n/a` on
   both sides.
5. OS, Python version, and repository commit match across the compared groups.

Name the specific blocker for any `inconclusive` result. An omitted or `null`
metric is never an improvement, and an incomplete comparison never yields an
`improved` or `regressed` claim even when some deltas are favorable.

## Deferred measurement

The project initializer has no implementation. Until the launcher and
initializer land, this file is a definition: conditions, controls, metrics,
procedure, aggregation, and decision rule are specified, but no `v0.2.0`
observation exists. Do not fabricate values, do not fill metric placeholders
with estimates, and do not present a comparison result before real run records
are collected and the matched control set is complete.
