# Preliminary Evaluation Baseline (`baseline-v0`)

- **Date:** `2026-12-03`
- **Repository Baseline:** `v0.0.0-baseline` (`7a8b90f`, unmodified `skills/`)
- **Environment Snapshot:** [`environment-v0.md`](environment-v0.md)
- **Historical record:** Frozen as of `2026-12-03`. Fixture versions, counts and statuses below describe that date and are not updated. Later measured results are in [`effectiveness-v0.3.0.md`](effectiveness-v0.3.0.md) (36 sessions, F1–F4 `1.0.0`) and [`effectiveness-f4-v1.1.0.md`](effectiveness-f4-v1.1.0.md) (nine F4 `1.1.0` sessions). The F4 row below stays at `1.0.0`, as it was.
- **Status:** Deterministic fixture harness verified (manifests, versions, and planted failure signatures); live multi-model trials are **not fabricated** and remain **pending explicit authorization** before spending model credits.

## Deterministic Baseline Verification (Measured)

| Check | Command | Result |
| :--- | :--- | :--- |
| Fixture manifests, executed checks, and failure signatures (`F1`–`F6`) | `python3 evals/runner.py --all --verify-fixtures` | 6/6 materialized & checked (`F2` planted assertion failure signature verified; others pass) |
| Evaluation harness unit suite | `python3 -m unittest tests/test_evals.py -v` | Pass |
| Lifecycle skill footprint (reference size only; not measured tokens) | `wc -c skills/*/SKILL.md` | 72,522 bytes across 6 lifecycle skills (`review-plan` 16,165; `implement-from-plan` 15,280; `address-review` 12,317; `quick-task` 11,287; `file-issue` 9,282; `plan-from-issue` 8,191) |

## Planned Variant Matrix (Pending Live Authorization)

| Variant | Configuration (`config_id`) |
| :--- | :--- |
| A | `variant-a-vanilla` — Vanilla agent without `agent-kit` skills |
| B | `variant-b-baseline` — Original lifecycle skills pinned to `v0.0.0-baseline` (`7a8b90f`) |
| C | `variant-c-current` — Current `agent-kit` commit SHA |
| D | `variant-d-streamlined` — Streamlined candidate (gated on Variant A–C evidence before retaining simplifications) |

## Preliminary Fresh-Session LLM Trial Protocol (`N >= 3` Runs per Condition)

Three repeated fresh-session runs establish a **preliminary comparison**, not definitive statistical proof. Prerequisites before running live trials:
- Explicit user authorization to incur model API/subscription usage.
- Pinned harness binary version, model ID, reasoning effort, and `agent-kit` commit SHA held identical across compared variants.

Exact commands per condition:

```sh
# 1. Materialize a fresh isolated git repo per run
python3 evals/runner.py --materialize F1-stale-docs-bugfix /tmp/eval-f1-run1

# 2. Record each run in JSON with run_id, fixture_id, fixture_version, harness,
#    harness_version, model, reasoning_effort, config_id, and finite metrics.
#    Omit unavailable metrics (never fabricate token or cache numbers).

# 3. Aggregate baseline and compare candidate strictly across matched controls
python3 evals/runner.py --aggregate evals/staging/baseline-runs.json > evals/staging/baseline-summary.json
python3 evals/runner.py --aggregate evals/staging/candidate-runs.json \
  --compare evals/staging/baseline-summary.json \
  --baseline-config variant-b-baseline \
  --candidate-config variant-c-current
```

| Fixture (`version`) | Target Capabilities | Preliminary Baseline (`N >= 3`) | Notes |
| :--- | :--- | :--- | :--- |
| `F1-stale-docs-bugfix` (`1.0.0`) | `quick-task`, code-first, sibling sweep, blind spots | Pending live run | Compare Variants A/B/C on matched controls |
| `F2-reassessment-debug` (`1.0.0`) | Reassessment checkpoint, `impossible.md` | Pending live run | Planted `test_isolated_calls` assertion signature verified |
| `F3-multi-wave-handoff` (`1.0.0`) | `plan-from-issue`, `implement-from-plan`, conditional handoff/decisions | Pending live run | Compare Variants A/B/C on matched controls |
| `F4-review-convergence` (`1.0.0`) | `review-plan` delta+regression, `address-review` | Pending live run | Compare Variants A/B/C on matched controls |
| `F5-aporia-opt-in` (`1.0.0`) | Opt-in `APORIA-BRIDGE.md`, `design-taste`, non-Aporia isolation | Pending live run | Compare Variants A/B/C on matched controls |
| `F6-stateful-audit` (`1.0.0`) | `state-audit` -> `file-issue` | Pending live run | Compare Variants A/B/C on matched controls |
