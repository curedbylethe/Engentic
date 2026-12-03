# Evaluation Harness (`evals/`)

Local-only evaluation suite for measuring whether changes to `agent-kit` skills, contracts, rules, or deterministic tooling improve engineering outcomes without regressions.

## Proportionate Evaluation Policy

- **Individual changes:** Run `python3 -m unittest discover -s tests -v` plus only the relevant fixtures for the modified capability (for example, `F1`–`F4` for lifecycle changes, `F5` for Aporia integration, `F6` for state auditing).
- **Integration milestones:** Run the full 6-fixture suite (`--all`) and record both improvements and regressions against `evals/baselines/baseline-v0.md`.
- **Preliminary baseline discipline:** Three repeated fresh-session runs (`N = 3`) per fixture under pinned harness, model ID, reasoning effort, and `agent-kit` commit SHA constitute a **preliminary baseline**, not definitive statistical proof. Always report min/max spread and run-to-run variability; never present targets or estimates as measured results.

## Usage

```sh
# List all fixtures
python3 evals/runner.py --list

# Verify fixture integrity deterministically (zero LLM tokens)
python3 evals/runner.py --all --verify-fixtures

# Materialize an isolated fresh git workspace for one live agent run
python3 evals/runner.py --materialize F1-stale-docs-bugfix /tmp/eval-f1-run1

# Aggregate repeated run records and compare against a baseline JSON
python3 evals/runner.py --aggregate results.json --compare evals/baselines/baseline-v0.json
```
