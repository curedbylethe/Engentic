# Evaluation Harness (`evals/`)

Local-only evaluation suite for measuring whether changes to `agent-kit` skills, contracts, rules, or deterministic tooling improve engineering outcomes without regressions.

## Proportionate Evaluation Policy

- **Individual changes:** Run `python3 -m unittest discover -s tests -v` plus only the relevant fixtures for the modified capability (for example, `F1`–`F4` for lifecycle changes, `F5` for Aporia integration, `F6` for state auditing).
- **Integration milestones:** Run the full 6-fixture suite (`--all`) and record both improvements and regressions against `evals/baselines/baseline-v0.md`.
- **Matched-control discipline:** Every run record must specify `run_id`, `fixture_id`, `fixture_version`, `harness`, `harness_version`, `model`, `reasoning_effort`, `config_id` (or `skill_revision`), and finite numeric `metrics`. `evals/runner.py` never pools unlike models, harnesses, efforts, or fixture versions into a single mean; comparisons match identical control tuples while allowing `config_id` (the experimental dimension) to differ.
- **Preliminary baseline discipline:** Three repeated fresh-session runs (`N = 3`) per condition constitute a **preliminary comparison**, not definitive statistical proof. Always report mean, min, max, spread, stdev, sample count, and limitations; keep unavailable metrics explicitly omitted/null.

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
