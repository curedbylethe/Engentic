# STAGE-02 — Confirm or add the required metrics

Goal: make the rubric and run-record schema able to record every measure issue #20 requires, adding only the two genuinely missing metrics.

requires: stage 1; required by: stage 3.

## Scope

Deliver a rubric that classifies every required measure:

- Existing and reused: `gate_pass_rate` (functional correctness), `out_of_scope_files` (scope violations), `blocking_precision`, `review_rounds`, `unnecessary_interventions`, `wall_clock_seconds`, `blind_spots_named`.
- Added: `missed_defects` (lower is better) and `total_tokens` (lower is better).
- Add a unit test that every metric in `evals/rubrics/default.json` appears in exactly one direction list, so a future metric cannot be silently dropped by `--aggregate`.
- Add one short operational-definition table to the protocol written in STAGE-01 for the two new metrics.

Does not deliver: any live run, any measurement value, or changes to the runner's control-matching logic.

File ownership: `evals/rubrics/default.json` is **exclusive to this stage**; `tests/test_evals.py` is **exclusive to this stage**; `evals/baselines/effectiveness-v0.3.0-protocol.md` is **shared** with STAGE-01 and STAGE-03 (serialized by the dependency chain).

## Acceptance criteria covered

- "Record functional correctness and missed defects, scope violations, blocking-finding precision, review rounds, avoidable interventions, wall-clock time, and token usage where exposed. Reuse existing rubric metrics; add only genuinely missing, operationally defined measures. Record unavailable metrics as unavailable, never estimates presented as observations."
  - This stage closes the "add only genuinely missing, operationally defined measures" part.
  - STAGE-03 closes the recording part.
- Supports AC2's "respect the existing minimum repeated runs per condition" by leaving `min_repeated_runs: 3` intact.

## Dependencies

- STAGE-01: condition ids and the metric mapping table, so the new metric definitions attach to named conditions.

Interface consumed: the protocol's metric section and the existing run-record field names.

## Gaps resolved here

- G-04: adds `missed_defects` and `total_tokens`, each in exactly one direction list.
- G-07: leaves `min_repeated_runs: 3` and the `n < 5` preliminary rule unchanged; documents the discrepancy rather than changing behavior.

## Context the implementing agent needs

- Rubric structure: `evals/rubrics/default.json:1-43`. `metrics` array (5-21), `higher_is_better` (23-30), `lower_is_better` (31-41), `min_repeated_runs: 3` (3), `version: "1.1.0"` (2). Bump `version` when changing the metric set.
- Aggregation only emits metrics listed in `rubric["metrics"]` (`evals/runner.py:295-308`); a metric absent from a direction list classifies every nonzero delta as regression (`evals/runner.py:424-429`).
- `null` metrics are skipped (`evals/runner.py:243-255`), so an unavailable `total_tokens` is omitted, not zero.
- Tests: `tests/test_evals.py` has 5 tests; `test_aggregate_separates_models_and_efforts_and_compares_matched_controls` (114-173) is the closest pattern. There is no `tests/__init__.py`; run one file with `discover -s tests -p`.
- Docs convention: update `evals/README.md` only if the metric list is duplicated there. It is not; `evals/README.md:64-76` documents the onboarding metrics only, so no README change is required.
- Stdlib-only, no network (`AGENTS.md:9`, `.agents/workflow.md:15`).

## Verification

```sh
python3 -m unittest discover -s tests -p 'test_evals.py' -v
python3 evals/runner.py --all --verify-fixtures
python3 -c "import json;r=json.load(open('evals/rubrics/default.json'));m=set(r['metrics']);h=set(r['higher_is_better']);l=set(r['lower_is_better']);assert m==h|l and not (h&l);print('metrics classified:',len(m))"
```

The new test must fail if a metric is added to `metrics` without a direction, and pass with the two additions.

## What the agent must not do

- Do not change the control-tuple matching logic or pool unlike controls.
- Do not change `n < 5` to `n < min_repeated_runs`; that is a separate behavior change.
- Do not record a placeholder numeric value for `total_tokens`; unavailable stays omitted/null.
- Do not add a metric that duplicates `gate_pass_rate` or `out_of_scope_files`.
- Do not add a third-party dependency or a network call.

## Definition of done

`evals/rubrics/default.json` lists 17 metrics, each in exactly one direction list; `missed_defects` and `total_tokens` are lower-is-better; the protocol has one-line operational definitions for both; the new unit test passes; `--verify-fixtures` still passes for all seven fixtures.

## Open questions carried

- Q-01 remains blocking for STAGE-03.
- Q-02 determines which harness can expose `total_tokens`.
