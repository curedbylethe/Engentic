# STAGE-03 — Execute matched-control live runs

Goal: run the authorized live sessions from the protocol and record one sanitized run record per session, or write the blocker if authorization is unavailable.

requires: stage 2; required by: stage 4.

## Scope

Deliver `evals/baselines/effectiveness-runs-v0.3.0.json`: 36 run records (3 conditions × 4 fixtures × 3 repeats), each carrying the matched controls and finite metrics from STAGE-02.

Procedure per session:

1. Record `harness`, `harness_version`, `model`, `reasoning_effort`, and the candidate SHA once, before the first run.
2. `python3 evals/runner.py --materialize <fixture-id> <fresh-dir>` for an isolated git repo.
3. Prepare an isolated HOME per condition:
   - A: empty HOME; no agent-kit install.
   - B: checkout tag `v0.2.0`; `./install.sh --home <home> --apply --only <harness>`.
   - C: checkout the candidate SHA; same install command.
4. Start the wall clock before setup for onboarding-style measurement only if the protocol says so; for task runs, start before the agent receives the fixture prompt and stop after the fixture checks finish.
5. Give the agent the fixture `prompt` from `evals/fixtures/<id>/fixture.json`; run the fixture `checks`; stop on the protocol's stop condition.
6. Export per-turn usage JSON where the harness provides it and run `python3 scripts/measure-harness-runtime.py --usage-json <file>`; omit `total_tokens` when no usage export exists.
7. Record the metrics exactly as defined in the protocol; omit any metric that cannot be observed.
8. Append a sanitized entry to `evals/impossible.md` if the run fails or exhausts the reassessment checkpoint.

If authorization is refused or the harness is unavailable, do not run sessions. Write a short `## Blocker` section in the protocol stating the missing authorization or access, and leave the run-records file absent. STAGE-04 then publishes the blocker instead of a result.

Does not deliver: the report, any change to skills or contracts, or a second candidate pass.

File ownership: `evals/baselines/effectiveness-runs-v0.3.0.json` is **exclusive to this stage**; `evals/impossible.md` is **exclusive to this stage**; `evals/baselines/effectiveness-v0.3.0-protocol.md` is **shared** with STAGE-01 and STAGE-02.

## Acceptance criteria covered

- "Reuse the current runner, isolated fresh sessions and matched-control protocol. At minimum compare native-agent, pinned v0.2.x and candidate conditions on a bounded representative set covering small tasks, nontrivial changes, verification failures and review convergence (reuse F1–F4 where applicable). Respect the existing minimum repeated runs per condition and label preliminary results; do not pool unlike controls."
  - Conditions A/B/C, F1–F4, N=3, `preliminary: true`, matched controls enforced by `--aggregate`.
- "Record functional correctness and missed defects, scope violations, blocking-finding precision, review rounds, avoidable interventions, wall-clock time, and token usage where exposed..."
  - One finite metric per measure per run, or omitted when unobservable.
- AC6's blocker clause: the no-authorization path produces a blocker, not a result.

## Dependencies

- STAGE-01: condition ids, fixture ids, success/failure criteria, stop condition, budget.
- STAGE-02: metric names, directions, and the `null`/omit rule.
- Existing runner contract: `evals/runner.py:229-262` (record validation), `:265-274` (control tuple).

## Gaps resolved here

- G-06: wall clock is manual; tokens come from exported usage JSON or are omitted.
- G-09: failed live runs get a sanitized `impossible.md` entry.
- G-12: the stage stops at the authorization gate.

## Context the implementing agent needs

- Materialize: `python3 evals/runner.py --materialize F1-stale-docs-bugfix <dir>`; refuses an existing destination (`evals/runner.py:64-76`).
- Installer: `./install.sh --home <home> --apply --only codex` (or the chosen harness); `--dry-run` is the default; `--doctor` verifies (`scripts/install.py:982-1002`).
- Isolated HOME pattern: `CONTRIBUTING.md:40-45` and `evals/baselines/onboarding-v0.2.0-protocol.md:92-100`.
- Run record fields: `evals/README.md:12-33`; `run_id` unique; all six controls non-empty; metrics finite numbers; `config_id` the only differing field.
- Aggregation: `python3 evals/runner.py --aggregate evals/baselines/effectiveness-runs-v0.3.0.json`; groups on fixture+harness+model+effort+config (`evals/runner.py:265-274`); `preliminary` when `n < 5` (`:316`).
- Failure ledger template: `evals/impossible.md:12-25`; privacy rules `evals/impossible.md:5-10` and `docs/SECURITY-MODEL.md:29-33`.
- Privacy: never store raw transcripts, secrets, usernames, private URLs, or absolute home paths; sanitize before storage (`evals/README.md:115-120`).
- Live sessions are outside the per-commit gate (`.agents/workflow.md:11`).

## Verification

```sh
python3 -c "import json;r=json.load(open('evals/baselines/effectiveness-runs-v0.3.0.json'));assert len(r)==36;print('records:',len(r))"
python3 evals/runner.py --aggregate evals/baselines/effectiveness-runs-v0.3.0.json > /tmp/effectiveness-summary.json
python3 -c "import json;s=json.load(open('/tmp/effectiveness-summary.json'));assert len(s['groups'])==12;assert all(g['preliminary'] for g in s['groups']);print('groups:',len(s['groups']))"
grep -nE '(~/|/Users/|/home/|gho_|sk-|Bearer )' evals/baselines/effectiveness-runs-v0.3.0.json || true
```

The last command must print nothing.

## What the agent must not do

- Do not run a session before authorization is recorded.
- Do not pool unlike harness, model, effort, or fixture-version runs; a changed control starts a new condition.
- Do not edit fixture manifests or their checks to make a run pass.
- Do not record an estimated token count or wall clock as an observation.
- Do not commit `evals/staging/` or raw session logs.
- Do not change `evals/runner.py` aggregation semantics.

## Definition of done

Either 36 records exist, aggregate to 12 groups of n=3, all `preliminary`, and pass the privacy grep; or the protocol contains a blocker section and no run-records file exists. Both are valid outcomes; neither is a fabricated result.

## Open questions carried

- Q-01 blocking: authorization must be resolved before the first session.
- Q-02: harness/model/effort choice.
- Q-04: candidate SHA identity.
