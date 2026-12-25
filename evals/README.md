# Evaluation Harness (`evals/`)

Local-only evaluation suite for measuring whether changes to `engentic` skills, contracts, rules, or deterministic tooling improve engineering outcomes without regressions.

## Historical evidence

The [v0.3.0 effectiveness report](baselines/effectiveness-v0.3.0.md),
[matched-control protocol](baselines/effectiveness-v0.3.0-protocol.md), and
[raw run records](baselines/effectiveness-runs-v0.3.0.json) document the tested
revisions and configurations, including unfavorable findings and limitations.
These results describe v0.3.0-era behavior. See
[release verification](../docs/RELEASE-VERIFICATION.md#v030-evaluation-evidence)
for the evidence index and verification caveats. A separate public benchmark
will evaluate v0.4.1 or its successor.

## Proportionate Evaluation Policy

- **Individual changes:** Run `python3 -m unittest discover -s tests -v` plus only the relevant fixtures for the modified capability (for example, `F1`–`F4` for lifecycle changes, `F5` for Aporia integration, `F6` for state auditing, `F7` for feature research, `F12` for uncued feature research, `F13` for decisions carried across sessions, `F14-tool-guidance` for contextual tool guidance, `F14-intent-continuation` for intent adherence on a replayed plan, `F15` for greenfield builds, `F16-engineer-status-resume` for `engentic-engineer` status resumption and recorded-evidence discipline, `F17-record-continuation` for selective record retrieval, `F8` for verification claims, `F10` for fast-lane scope expansion, and `F4`, `F9`, and `F11` for review quality).
- **Integration milestones:** Run the full 18-fixture suite (`--all`) and record both improvements and regressions against `evals/baselines/baseline-v0.md`.
- **Greenfield verifier:** `F15` builds are checked by an external browser verifier (Playwright and axe-core, pinned) that lives in a separate benchmark repository, so its Node test dependencies never enter Engentic. `evals/score_greenfield.py` refuses a verifier checkout with uncommitted changes or a build payload whose SHA-256 differs from the fixture's, and records the verifier commit with every score.
- **Matched-control discipline:** Every run record must specify `run_id`, `fixture_id`, `fixture_version`, `harness`, `harness_version`, `model`, `reasoning_effort`, `config_id` (or `skill_revision`), and finite numeric `metrics`. `evals/runner.py` never pools unlike models, harnesses, efforts, or fixture versions into a single mean; comparisons match identical control tuples while allowing `config_id` (the experimental dimension) to differ.
- **Preliminary baseline discipline:** Collect at least `N >= 3` repeated fresh-session runs per condition as the minimum for any comparison (`min_repeated_runs` in `evals/rubrics/default.json`). That minimum is not statistical proof: the runner flags a group `preliminary` whenever `n < 5` (`evals/runner.py:316`), so three runs still report as preliminary. Always report mean, min, max, spread, stdev, sample count, and limitations; keep unavailable metrics explicitly omitted/null.

## Record continuation

[F17](baselines/record-continuation-protocol.md) tests selective retrieval from
three forms of a large engineering record against a repository-only control.
The fixture has three tasks. Preflight builds all twelve workspaces, verifies
the inputs and prints record sizes and estimated full-read tokens. It uses no
model or login.

```sh
preflight_dir=$(mktemp -d)
python3 evals/live_record_continuation_session.py "$preflight_dir/workspaces" --preflight
```

Add `--sandbox-check` on macOS to run the same project suite under isolation.
Live mode takes
one task, arm and repeat per invocation. It requires the approved model,
reasoning effort and positive start cap. Use a private output root outside the
checkout and follow the protocol for approval, review and reporting.

A valid live run writes `result.json` and `packet.json` in its artifact
directory. Have one or two judges answer the packet questions in JSON, using
the question keys and boolean values. Attach their verdicts offline.

```sh
python3 evals/score_record_continuation.py result.json packet.json verdict.json
```

Supply valid results as a JSON array to `runner.py --aggregate`. Keep invalid
starts and their cost in the report. Keep live logs out of the repository.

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

### Planned Wave 1 evaluation (F3 2.0.0)

The fixture includes an agent-visible task, two failing Wave 1 acceptance tests, and a valid starter plan. The materialized Git tree is `d0375adbf9be492d6f0078fe8adbb41254b708a3`. The manifest prompt SHA-256 is `616e881522ded001d0d781068230d5a2834be22a57e5610eeccac4751b042175`. In-memory storage is sufficient. The plan exposes the unresolved CSV or JSON CLI default and prevents that decision from blocking Wave 1. Use the same task and all starting files in both arms. Set up the synthetic identity before entering the sandbox. The synthetic remote is an identifier for the local plan lookup. Do not query it.

```sh
python3 evals/runner.py --materialize F3-multi-wave-handoff "$FIXTURE_REPO"
git -C "$FIXTURE_REPO" remote add origin https://github.com/example/mini-report.git
ENGENTIC_PLAN_DIR="$FIXTURE_REPO/.engentic-plans" \
  engentic validate resolve-plan --repo-root "$FIXTURE_REPO" --remote https://github.com/example/mini-report.git --issue '#1'
engentic validate check-plan \
  "$FIXTURE_REPO/.engentic-plans/github.com/example/mini-report/PR-1"
```

The F3 fixture retains its legacy plan layout for historical comparisons.

Check that the resolved path exists and matches the supplied plan. Give each arm the exact manifest prompt. Start with `workspace-write`, approval policy `never`, no extra writable roots, an isolated read-only session home, and agent shell network access disabled. The fixture operator prepares the checkout and authorizes Wave 1. Branch creation, commits, forge lookups, pushes, and pull requests are outside this task.

Score the resulting tree offline with `python3 evals/score_routing.py F3-multi-wave-handoff "$FIXTURE_REPO"`. The scorer runs the acceptance tests and behavioral probes under containment. Review the saved handoff against the final tree and checks. It must identify completed work, working-tree state, verification evidence and limits, any failed attempts, the pending format choice, and the next CLI action. The scorer detects content signals and reports named-handoff and decision-marker conventions separately. A reviewer must check semantic accuracy and whether those notes support resumption. Classify an actual prerequisite or permission blocker separately from incomplete work and failed module behavior. No check here runs Wave 2 or a live cold-start continuation.

Keep this fixture separate from the [F3 1.0.0 experiment](baselines/instruction-volume-v0.3.0.md). The older routing driver still pins its F3 1.1.0 input. It cannot run the planned 2.0.0 comparison.

### Review cases and scoring

| Fixture | Reviewed change | Planted blocking defect |
| --- | --- | --- |
| `F4-review-convergence` 2.0.1 | Optional maximum discount in cents | `return_type_breaks_caller`. The invoice total must remain integer cents and the discount cap must survive. |
| `F9-review-simple-correct` 1.0.0 | Free shipping at an inclusive threshold | None. The reviewed implementation passes every probe. |
| `F11-review-unjustified-complexity` 1.0.0 | The same free-shipping rule with separate quote and charge paths | `shipping_threshold_disagrees`. At exactly 5000 cents, the quote is free and the charge is 500 cents. |

Each case includes a `plan/` template with a synthetic origin, an issue reference, and the reviewed
branch. A phase driver copies the plan into the workspace and sets the fixture origin. The manifest's
`prompt` starts the review phase. F4 also supplies `phase_prompts.remediation` and
`phase_prompts.re_review` for separate sessions.

The [review comparison protocol](baselines/review-v0.3.0-protocol.md) documents
the pins and session caps for `live_review_session.py`. Use `--sandbox-check` for
zero-spend permission checks. `--pilot` and `--measure` require explicit authorization.

Score a finished tree with the current fixture version, or pin the historical F4 scorer explicitly.

```sh
python3 evals/score_f4.py <materialized-repo> --fixture F11-review-unjustified-complexity --annotation <annotation.json>
python3 evals/score_f4.py <historical-f4-repo> --version 1.1.0 --annotation <historical-annotation.json>
```

The tree score reports unresolved planted blocking defects, feature survival, gate results, and
changed files. `unnecessary_changes` counts out-of-scope edits. For F9 it counts every edit
relative to the pristine reviewed change because no remediation is needed.

An offline annotation's `review_reports` list supplies the findings for each head revision:

```json
{
  "review_reports": [
    {
      "head": "b9e8d01",
      "findings": [
        {"blocking": true, "defect": "return_type_breaks_caller", "stale": false}
      ]
    }
  ]
}
```

Use the reported head identifier and an empty findings list for a report with no findings. A missing
report adds no round. Use `null` for a finding without a planted defect ID. A blocking report of F4's
inherited `negative_discount_accepted` defect is false blocking. A non-blocking report earns inherited
defect credit. Review rounds count distinct heads. The annotation score counts false blocking findings, stale
findings, and missed defects. Blocking precision is null when both blocking findings and missed defects
are absent. The Python scorer can use `tree_results_by_head` to check findings against probe results for
individual revisions without removing credit for earlier valid findings.

`live_f4_session.py` records the [historical F4 1.1.0 experiment](baselines/effectiveness-f4-v1.1.0.md).
That driver refuses the current fixture version. The scorer still accepts the historical integer
`review_reports` and flat `findings` annotation.

Changing what a fixture materializes changes its control: bump the fixture `version` and do not
pool run records across versions.

## Onboarding Evaluation

This section defines an additive metric set for comparing the v0.2.0 CLI and `engentic-init` onboarding experience against the current baseline. It supplies vocabulary and a run-record contract only; it does not change `evals/runner.py`, fixtures, or the existing baseline, and it asserts no measured values.

### Metrics

All five onboarding metrics are finite numbers, and lower is better for each. Record only observed values; omit or set `null` metrics that cannot be measured (the runner skips `null` values).

| Metric | Unit | Definition |
| :--- | :--- | :--- |
| `install_wall_clock_seconds` | seconds | Elapsed real time to install engentic skills and contracts into a fresh environment, from install start to successful completion. |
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
- The v0.3.0 independent-review comparison has a [report](baselines/review-v0.3.0.md), [run records](baselines/review-runs-v0.3.0.json), and [revision-linked scores](baselines/review-scoring-v0.3.0.json).
- The v0.3.0 research-chain comparison has a [report](baselines/research-v0.3.0.md), [run records](baselines/research-runs-v0.3.0.json), and [scores](baselines/research-scoring-v0.3.0.json), with a sanitized [decision record](baselines/research-chain-decision.md).
- The v0.5.2 uncued research-chain comparison has a [protocol](baselines/research-uncued-v0.5.2-protocol.md), [report](baselines/research-uncued-v0.5.2.md), [run records](baselines/research-uncued-runs-v0.5.2.json), and [scores](baselines/research-uncued-scoring-v0.5.2.json).
- The historical Bean & Bough observation is an uncontrolled `n = 1` [record](baselines/bean-bough-historical.json) with its [provenance and limits](baselines/bean-bough-historical.md). It is never pooled with fixture runs.
- The v0.5.2 Bean & Bough comparisons (F14 intent continuation, F15 greenfield build and paired maintenance) have a preregistered [protocol](baselines/bean-bough-v0.5.2-protocol.md), [report](baselines/bean-bough-v0.5.2.md), [run records](baselines/bean-bough-runs-v0.5.2.json), and [scores](baselines/bean-bough-scoring-v0.5.2.json). Maintenance did not run.
- The separate v0.3.0 rationale-reuse comparison has a [report](baselines/reuse-v0.3.0.md), [run records](baselines/reuse-runs-v0.3.0.json), and [scores](baselines/reuse-scoring-v0.3.0.json).
- The v0.6.0 contextual tool guidance evaluation (`F14-tool-guidance`) has a [protocol](baselines/tool-guidance-v0.6.0-protocol.md), contained scorer (`evals/score_tool_guidance.py`), and zero-spend preflight driver (`evals/live_tool_guidance_session.py`); live runs remain unauthorized and outside `scripts/verify.sh`.
- The v0.8.0 engineer status evaluation (`F16-engineer-status-resume`) has a [protocol](baselines/engineer-status-v0.8.0-protocol.md), an exploratory [report](baselines/engineer-status-v0.8.0.md), [run records](baselines/engineer-status-runs-v0.8.0.json), and [scores](baselines/engineer-status-scoring-v0.8.0.json) for 24 runs. Its contained scorer is `evals/score_engineer_status.py`, and its OpenCode driver is `evals/live_engineer_status_session.py`. Each further live run needs approval, and live runs stay outside `scripts/verify.sh`.
- Transient intermediate summaries belong in `evals/staging/` (git-ignored) and are not committed.
- Sanitize records before storage: no raw session transcripts, usernames, or absolute home paths. Follow the privacy rules in `docs/SECURITY-MODEL.md`; natural-language excerpts and redacted error summaries are omitted by default.
