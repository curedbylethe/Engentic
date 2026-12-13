# STAGE-04 — Publish sanitized records and report

Goal: publish the before/after report and its run records with exact controls, sample sizes, spread, regressions, limitations, and cost/quality tradeoffs, keeping deterministic and live evidence separate.

requires: stage 3; required by: stage 5.

## Scope

Deliver:

- `evals/baselines/effectiveness-v0.3.0.md` — the report. Sections: status line, exact revisions and controls, task selection, deterministic fixture verification (from `--verify-fixtures`, separate from live behavior), per-metric results with n/mean/min/max/spread/stdev, deltas by condition, regressions, limitations, cost/quality tradeoffs, and a pointer to the run records.
- A status pointer at the top of `evals/baselines/live-evals-v0.3.0.md` to the new protocol and report.
- A `CHANGELOG.md` entry under the unreleased/next section describing the evaluation protocol and report.

If STAGE-03 produced a blocker instead of records, the report states the blocker, the unverified claim, and the exact missing authorization or access. No delta table is written.

Does not deliver: the retain/simplify/revert decision (STAGE-05) or the final gate run (STAGE-06).

File ownership: `evals/baselines/effectiveness-v0.3.0.md` is **exclusive to this stage**; `evals/baselines/live-evals-v0.3.0.md` is **exclusive to this stage**; `CHANGELOG.md` is **shared** with STAGE-05 (serialized by the dependency chain).

## Acceptance criteria covered

- "Publish sanitized run records and a concise before/after report with exact revisions, harness/model/effort controls, task selection, sample sizes, spread, regressions, limitations and any cost/quality tradeoffs. Separate deterministic fixture verification from live-agent behavior."
  - Report, controls, sample sizes, spread, regressions, limitations, and separation are delivered here.
  - The run records themselves were delivered by STAGE-03; this stage links them and confirms they are sanitized.

## Dependencies

- STAGE-03: `evals/baselines/effectiveness-runs-v0.3.0.json` or the blocker text.
- STAGE-01: exact revisions, conditions, fixture selection, and criteria.
- Existing aggregation output: JSON with `groups[].metrics.{n,mean,min,max,spread,stdev}` (`evals/runner.py:295-324`).

## Gaps resolved here

- G-08: the stale v0.3.0 backlog gets a one-line pointer; `baseline-v0.md` stays untouched.
- G-07: the report limitations state that N=3 is preliminary and that `min_repeated_runs` is not enforced by the runner.

## Context the implementing agent needs

- Aggregation output schema: `evals/runner.py:295-324`; per-metric `n`, `mean`, `min`, `max`, `spread` (4dp), `stdev` when n≥2.
- Compare output: `evals/runner.py:355-456`; `delta`, `improvement`/`regression`, `missing_metrics`, `incompatible_groups`, `ambiguous_groups`, `complete`.
- Report conventions: status line and limitations as in `evals/baselines/onboarding-v0.2.0.md:3-10,104-113` and `evals/baselines/onboarding-live-v0.2.0.md:73-112`. Decision vocabulary `improved`/`regressed`/`unchanged`/`inconclusive`, prefix `preliminary:` (`evals/baselines/onboarding-v0.2.0-protocol.md:145-177`).
- Sanitization: `evals/README.md:115-120`; `docs/SECURITY-MODEL.md:29-33`; tests in `tests/test_session_sanitizer.py`.
- Changelog style: `CHANGELOG.md:3-38`, Conventional-commit-derived entries; no issue numbers in commit messages (`.agents/workflow.md:32`).
- Docs rule: update `CHANGELOG.md` when a change affects users (`.agents/workflow.md:23`).

## Verification

```sh
python3 -m unittest discover -s tests -p 'test_session_sanitizer.py' -v
grep -nE '(~/|/Users/|/home/|gho_|sk-|Bearer )' evals/baselines/effectiveness-v0.3.0.md evals/baselines/effectiveness-runs-v0.3.0.json || true
python3 evals/runner.py --aggregate evals/baselines/effectiveness-runs-v0.3.0.json > /dev/null
```

The grep must print nothing. The aggregate must exit 0 (or the file is absent on the blocker path).

## What the agent must not do

- Do not present deterministic `--verify-fixtures` results as live-agent behavior.
- Do not report a metric delta without its n, spread, and control tuple.
- Do not claim statistical significance from N=3.
- Do not rewrite `evals/baselines/baseline-v0.md`.
- Do not include raw transcripts, usernames, private URLs, absolute paths, or secrets.
- Do not state a token or cost figure that was not observed.

## Definition of done

The report exists with a status line, exact revisions/controls, task selection, deterministic-vs-live separation, a results table with sample sizes and spread, regressions, limitations, and cost/quality discussion; the run records are linked; the backlog has a pointer; the sanitizer tests pass; the privacy grep is clean.

## Open questions carried

- Q-05: whether the decision belongs in the report and `docs/RELEASE-VERIFICATION.md`.
