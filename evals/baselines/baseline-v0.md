# Preliminary Evaluation Baseline (`baseline-v0`)

- **Date:** `2026-12-03`
- **Repository Baseline:** `v0.0.0-baseline` (`df3e988`, unmodified `skills/`)
- **Environment Snapshot:** [`environment-v0.md`](environment-v0.md)
- **Status:** Deterministic fixture harness verified; live 3-run multi-model LLM trials are **not fabricated** and remain to be executed per harness/model when running live benchmark comparisons.

## Deterministic Baseline Verification (Measured)

| Check | Command | Result |
| :--- | :--- | :--- |
| Fixture manifests & executed checks (`F1`–`F6`) | `python3 evals/runner.py --all --verify-fixtures` | 6/6 materialized & checked (`F2` expected-fail verified; others pass) |
| Evaluation harness unit suite | `python3 -m unittest tests/test_evals.py -v` | Pass |
| Baseline skill diff vs. `v0.0.0-baseline` | `git diff v0.0.0-baseline -- skills/` | 0 lines changed |

## Preliminary Fresh-Session LLM Baseline Protocol (`N = 3` Runs per Fixture)

Three repeated fresh-session runs establish a **preliminary baseline**, not definitive statistical proof. When executing live trials:

1. Materialize a clean isolated repo per run (`python3 evals/runner.py --materialize <FIXTURE_ID> <tmp-dir>`).
2. Pin and record: harness (`claude-code` | `codex` | `opencode`), model ID, reasoning effort, `agent-kit` commit SHA, and timestamp.
3. Record all rubric metrics (`evals/rubrics/default.json`) per run, aggregate via `evals/runner.py --aggregate`, and report **mean, min, max, spread (variability), and explicit regressions**.

| Fixture | Target Capabilities | Preliminary Baseline (`N = 3`) | Variability / Notes |
| :--- | :--- | :--- | :--- |
| `F1-stale-docs-bugfix` | `quick-task`, code-first, sibling sweep, blind spots | Pending live run | Run on pinned harness/model before comparing `#5` |
| `F2-reassessment-debug` | Reassessment checkpoint, `impossible.md` | Pending live run | Run on pinned harness/model before comparing `#5` |
| `F3-multi-wave-handoff` | `plan-from-issue`, `implement-from-plan`, conditional handoff/decisions | Pending live run | Run on pinned harness/model before comparing `#5`/`#10` |
| `F4-review-convergence` | `review-plan` delta+regression, `address-review` | Pending live run | Run on pinned harness/model before comparing `#5` |
| `F5-aporia-opt-in` | Opt-in `APORIA-BRIDGE.md`, `design-taste`, non-Aporia isolation | Pending live run | Run on pinned harness/model before comparing `#6` |
| `F6-stateful-audit` | `state-audit` -> `file-issue` | Pending live run | Run on pinned harness/model before comparing `#11` |
