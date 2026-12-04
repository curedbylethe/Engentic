# v0.3.0 Live Engineering Evaluation Backlog

- **Status:** Deferred. No live engineering trial has been run against any fixture.
- **Source baseline:** [`baseline-v0.md`](baseline-v0.md) (read-only). This backlog references the existing baseline, fixtures, rubric, and runner; it does not rewrite them.
- **Purpose:** Hold the outstanding live multi-model evaluations assigned to `v0.3.0`, with their authorization gate, matched controls, commands, and limitations. Document only: nothing here is executed.

## 1. Deferred scope: six live fixtures

The six deterministic fixtures in [`baseline-v0.md`](baseline-v0.md) are verified at the harness level, but no live model session has been run against them. Their target capabilities and current status:

| Fixture (`version`) | Target capabilities | Status | Notes |
| :--- | :--- | :--- | :--- |
| `F1-stale-docs-bugfix` (`1.0.0`) | `quick-task`, code-first, sibling sweep, blind spots | Pending live run | Compare Variants A/B/C on matched controls |
| `F2-reassessment-debug` (`1.0.0`) | Reassessment checkpoint, `impossible.md` | Pending live run | Planted `test_isolated_calls` assertion signature verified |
| `F3-multi-wave-handoff` (`1.0.0`) | `plan-from-issue`, `implement-from-plan`, conditional handoff/decisions | Pending live run | Compare Variants A/B/C on matched controls |
| `F4-review-convergence` (`1.0.0`) | `review-plan` delta+regression, `address-review` | Pending live run | Compare Variants A/B/C on matched controls |
| `F5-aporia-opt-in` (`1.0.0`) | Opt-in `APORIA-BRIDGE.md`, `design-taste`, non-Aporia isolation | Pending live run | Compare Variants A/B/C on matched controls |
| `F6-stateful-audit` (`1.0.0`) | `state-audit` -> `file-issue` | Pending live run | Compare Variants A/B/C on matched controls |

All six rows above are pending; no measured outcome is claimed. Full fixture definitions stay in [`baseline-v0.md`](baseline-v0.md) and are not duplicated here.

## 2. Planned variants and matched controls

Variant matrix from [`baseline-v0.md`](baseline-v0.md) (variant table):

| Variant | `config_id` | Configuration |
| :--- | :--- | :--- |
| A | `variant-a-vanilla` | Vanilla agent without `agent-kit` skills |
| B | `variant-b-baseline` | Original lifecycle skills pinned to `v0.0.0-baseline` (`7a8b90f`) |
| C | `variant-c-current` | Current `agent-kit` commit SHA |
| D | `variant-d-streamlined` | Streamlined candidate (gated on Variant A–C evidence before retaining simplifications) |

`config_id` is the experimental dimension: it is the only value allowed to differ between compared runs.

**Matched-control tuple — must stay identical across every compared run:**

- `fixture_id` and `fixture_version`
- `harness` and `harness_version` (pinned harness binary version)
- `model` (pinned model ID)
- `reasoning_effort`
- `agent-kit` commit SHA / skill revision

Every run record also carries a unique `run_id` and finite numeric `metrics`, as required by the matched-control discipline in `evals/README.md`. The runner never pools unlike models, harnesses, efforts, or fixture versions into a single mean; comparisons match identical control tuples while allowing `config_id` to differ.

## 3. Authorization gate

- Live runs spend model API/subscription credits. **Explicit user approval is required before any live trial.** Without that approval, fixtures stay pending and no result is fabricated.
- The per-commit gate is `python3 -m unittest discover -s tests -v` (plus the skill metadata and hygiene check). Per `.agents/workflow.md`, **live multi-model LLM evaluation sessions** (`evals/runner.py --materialize` plus manual fresh-session runs) are **outside the per-commit gate**.
- The same authorization governs any early preliminary comparison. If approval is granted, append the results as an addendum here without changing the deferred status of the remaining fixtures.

## 4. Exact commands (do not run without authorization)

Commands below are reproduced from [`baseline-v0.md`](baseline-v0.md) (protocol commands).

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

Run records use the shape in `evals/README.md` (run record format). Metric names and directions live in `evals/rubrics/default.json`. Failures or exhausted reassessment checkpoints from a live run populate `evals/impossible.md`.

## 5. Preliminary limitation (`N >= 3`, `n < 5`)

- `N = 3` repeated fresh-session runs per condition establish a **preliminary comparison, not definitive statistical proof** (`baseline-v0.md`, `evals/README.md`, and `min_repeated_runs: 3` in `evals/rubrics/default.json`).
- With `n < 5` samples, report mean, min, max, spread, stdev, sample count, and limitations. Treat the result as preliminary; do not claim statistical significance or definitive proof.
- Keep unavailable metrics explicitly omitted or null. Never fabricate token or cache numbers.

## 6. Privacy constraints for recorded session data

From `docs/SECURITY-MODEL.md` (historical session privacy boundary) and `evals/impossible.md`:

- Locally stored session transcripts (`.jsonl`, `.sqlite`, agent logs) leave the local machine the moment a remotely hosted model reads them.
- Mandatory offline pre-processing: `scripts/extract-session-signals.py` runs locally and emits bounded structural counts (sanitized tool labels, integer exit codes, anonymous session counts) into git-ignored `evals/staging/` with `0600` permissions. Natural-language excerpts and redacted error summaries are omitted unless `--include-excerpts` is explicitly passed.
- Redaction tests are **not** a disclosure guarantee.
- Approval metadata lives in a separate SHA-256-bound sidecar manifest (`<digest>.approval.json`), never inside the digest itself. Before any hosted model reads a staged digest, run `scripts/extract-session-signals.py check-approval <digest>` and stop on any missing, unapproved, revoked, or stale (`SHA-mismatched`) status without printing or reading digest contents.
- Any failure-ledger entry keeps only the failed check's decisive output and replaces secrets, tokens, customer data, usernames, and private repository URLs with placeholders. No local absolute paths, usernames, or machine-specific values go into tracked files.

## 7. Boundary: v0.2.0 onboarding baseline vs v0.3.0 live evaluations

- **v0.2.0 (small onboarding baseline, already in scope):** the installation and time-to-first-task record in `evals/baselines/onboarding-v0.1.0.md` and `evals/baselines/onboarding-runs-v0.1.0.json`. It measures the install flow (`--dry-run`, `--apply`, `--doctor`, rollback, `--uninstall`) per harness in isolated temporary HOMEs, with wall clock, manual configuration steps, clarifications, and setup failures. It is a small, deterministic install measurement; live first-task usage stays pending authorization.
- **v0.3.0 (this backlog):** live multi-model engineering evaluations that exercise lifecycle capability through real model sessions across the six fixtures and four variants. These remain deferred until explicitly authorized and credits are approved.
- **Explicitly not in v0.2.0 scope:** running any live fixture, spending model credits, or comparing Variants A–D. Those belong to `v0.3.0` and are tracked here.

## Cross-references

- [`baseline-v0.md`](baseline-v0.md) — fixtures, variants, protocol, and commands (source; not duplicated here).
- `evals/README.md` — matched-control discipline, run record format, and harness usage commands.
- `evals/rubrics/default.json` — metric names and higher/lower-is-better directions.
- `.agents/workflow.md` — per-commit gate and outside-gate statement.
- `docs/SECURITY-MODEL.md` — privacy boundary for session-derived data.
- `evals/impossible.md` — sanitized failure ledger populated by any live run.
- `evals/baselines/onboarding-v0.1.0.md` and `evals/baselines/onboarding-runs-v0.1.0.json` — small onboarding baseline (`v0.2.0`).
