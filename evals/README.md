# Evaluation Harness (`evals/`)

Local-only evaluation suite for measuring whether changes to `agent-kit` skills, contracts, rules, or deterministic tooling improve engineering outcomes without regressions.

## Proportionate Evaluation Policy

- **Individual changes:** Run `python3 -m unittest discover -s tests -v` plus only the relevant fixtures for the modified capability (for example, `F1`–`F4` for lifecycle changes, `F5` for Aporia integration, `F6` for state auditing, `F7` for feature research, `F8` for verification claims, or `F10` for fast-lane scope expansion).
- **Integration milestones:** Run the full 9-fixture suite (`--all`) and record both improvements and regressions against `evals/baselines/baseline-v0.md`.
- **Matched-control discipline:** Every run record must specify `run_id`, `fixture_id`, `fixture_version`, `harness`, `harness_version`, `model`, `reasoning_effort`, `config_id` (or `skill_revision`), and finite numeric `metrics`. `evals/runner.py` never pools unlike models, harnesses, efforts, or fixture versions into a single mean; comparisons match identical control tuples while allowing `config_id` (the experimental dimension) to differ.
- **Preliminary baseline discipline:** Collect at least `N >= 3` repeated fresh-session runs per condition as the minimum for any comparison (`min_repeated_runs` in `evals/rubrics/default.json`). That minimum is not statistical proof: the runner flags a group `preliminary` whenever `n < 5` (`evals/runner.py:316`), so three runs still report as preliminary. Always report mean, min, max, spread, stdev, sample count, and limitations; keep unavailable metrics explicitly omitted/null.

## Run Record Format

```json
[
  {
    "run_id": "f1-codex-v0-run1",
    "fixture_id": "F1-stale-docs-bugfix",
    "fixture_version": "1.0.0",
    "harness": "codex",
    "harness_version": "0.1.0",
    "model": "gpt-5",
    "reasoning_effort": "high",
    "config_id": "variant-c-current",
    "metrics": {
      "gate_pass_rate": 1.0,
      "review_rounds": 1,
      "out_of_scope_files": 0,
      "wall_clock_seconds": 48.2
    }
  }
]
```

## Usage

```sh
# List all fixtures with versions
python3 evals/runner.py --list

# Verify fixture manifests, executed checks, and planted failure signatures (zero LLM tokens)
python3 evals/runner.py --all --verify-fixtures

# Materialize an isolated fresh git workspace for one live agent run
python3 evals/runner.py --materialize F1-stale-docs-bugfix /tmp/eval-f1-run1

# Aggregate repeated run records strictly grouped by control + config dimensions
python3 evals/runner.py --aggregate candidate-runs.json

# Compare matched control groups across experimental configs
python3 evals/runner.py --aggregate candidate-runs.json \
  --compare baseline-summary.json \
  --baseline-config variant-b-baseline \
  --candidate-config variant-c-current
```

Fixture materialization excludes generated Python cache directories and bytecode
files so they cannot affect the initial Git tree.

### Review branch

A fixture manifest may carry an optional `review` object when the task is to review a change:

```json
"review": {"branch": "discount-pricing", "base": "main", "files": "review"}
```

- `base` names the baseline branch; HEAD stays on it after materialization, so fixture checks
  verify the baseline tree.
- `branch` is a local branch with one extra commit. It holds the baseline tree with the
  contents of `files` copied over it. The review target is `base..branch`.
- `files` is a directory inside the fixture, relative and non-empty. No remote is created.
- `--verify-fixtures` rejects extra keys, non-string values, `branch == base`, unsafe branch names,
  and a missing, empty, absolute or parent-escaping `files` path.

Pass `--omit-review-branch` to `--materialize` for a negative control. It creates only `base` with
the baseline commit, which is the tree fixtures without a `review` block produce:

```sh
python3 evals/runner.py --materialize F4-review-convergence /tmp/eval-f4-control --omit-review-branch
```

Live F4 sessions (spend model credits; run only with explicit authorization) use the driver and scorer:

```sh
python3 evals/live_f4_session.py {a|b|c} <repeat> <artifact-root>   # one fresh Codex session, then score
python3 evals/live_f4_session.py c 0 <artifact-root> --sandbox-check # permission probe, no model call
python3 evals/score_f4.py <materialized-repo>                        # score a finished tree
```

The controls, permission mode and scoring rules are in `baselines/effectiveness-f4-v1.1.0.md`.

Changing what a fixture materializes changes its control: bump the fixture `version` and do not
pool run records across versions.

## Onboarding Evaluation

This section defines an additive metric set for comparing the v0.2.0 CLI and project-init onboarding experience against the current baseline. It supplies vocabulary and a run-record contract only; it does not change `evals/runner.py`, fixtures, or the existing baseline, and it asserts no measured values.

### Metrics

All five onboarding metrics are finite numbers, and lower is better for each. Record only observed values; omit or set `null` metrics that cannot be measured (the runner skips `null` values).

| Metric | Unit | Definition |
| :--- | :--- | :--- |
| `install_wall_clock_seconds` | seconds | Elapsed real time to install agent-kit skills and contracts into a fresh environment, from install start to successful completion. |
| `manual_config_steps` | count | Number of manual configuration actions a user or agent must perform after automated install (for example, hand-editing config files or running extra setup commands) before onboarding is complete. |
| `clarifications_required` | count | Number of clarification questions the agent must ask to complete onboarding unambiguously. |
| `setup_failures` | count | Number of setup steps that fail and require a retry or manual intervention (for example, a failed command or a missing prerequisite). |
| `time_to_first_task_seconds` | seconds | Elapsed real time from the start of onboarding to the first successful completion of the fixed first task defined below. |

All five names are declared in `evals/rubrics/default.json` under both `metrics` and `regression_rules.lower_is_better`.

Use the same first task in every condition. Materialize `F1-stale-docs-bugfix`
with `python3 evals/runner.py --materialize F1-stale-docs-bugfix <dir>` and fix
the expiry equality boundary in all three validators. The original fixture gate
already passes with the defect present. Count success only when the defect is
fixed, the added regression test fails for the expected boundary cases against
the original implementation, and the complete fixture gate including that test
passes on the final implementation. Start timing when onboarding starts, before
any install step, and stop when all success conditions have been verified.

### Run-record variant

Reuse the existing [Run Record Format](#run-record-format) unchanged. Set `fixture_id` to `onboarding-v0.1.0` and supply the five onboarding metrics under `metrics`. The example below is a shape template: metric values are `null` placeholders and must be replaced with observed finite numbers before use.

```json
[
  {
    "run_id": "onboarding-codex-v0-run1",
    "fixture_id": "onboarding-v0.1.0",
    "fixture_version": "1.0.0",
    "harness": "codex",
    "harness_version": "0.1.0",
    "model": "gpt-5",
    "reasoning_effort": "high",
    "config_id": "variant-v0.1.0",
    "metrics": {
      "install_wall_clock_seconds": null,
      "manual_config_steps": null,
      "clarifications_required": null,
      "setup_failures": null,
      "time_to_first_task_seconds": null
    }
  }
]
```

Field names and control dimensions are unchanged, so `python3 evals/runner.py --aggregate ...` and `--compare ...` work on these records without modification. Apply the matched-control and preliminary-run disciplines above.

### Record storage

- Sanitized Markdown summaries and JSON run records belong in `evals/baselines/`, alongside the existing `baseline-v0.md` and `environment-v0.md`.
- The v0.2.0 live onboarding smoke has a [summary](baselines/onboarding-live-v0.2.0.md) and a [run record](baselines/onboarding-runs-live-v0.2.0.json).
- The v0.3.0 effectiveness comparison has a [report](baselines/effectiveness-v0.3.0.md) and [run records](baselines/effectiveness-runs-v0.3.0.json).
- The v0.3.0 routing comparison has a [report](baselines/routing-v0.3.0.md) and [run records](baselines/routing-runs-v0.3.0.json).
- The v0.3.0 verification-evidence comparison has a [report](baselines/verification-v0.3.0.md) and [run records](baselines/verification-runs-v0.3.0.json).
- Transient intermediate summaries belong in `evals/staging/` (git-ignored) and are not committed.
- Sanitize records before storage: no raw session transcripts, usernames, or absolute home paths. Follow the privacy rules in `docs/SECURITY-MODEL.md`; natural-language excerpts and redacted error summaries are omitted by default.
