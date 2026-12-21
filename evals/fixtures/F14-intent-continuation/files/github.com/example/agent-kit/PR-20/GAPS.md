# Gaps

Differences between issue #20 as written and the tree as it exists, with the resolution each stage applies.

## G-01 — Released v0.2.x condition is not what the existing baseline pins

**Gap.** Issue #20 asks to "pin the released v0.2.x revision". The existing authored matrix in `evals/baselines/baseline-v0.md:18-24` and `evals/baselines/live-evals-v0.3.0.md:26-33` defines `variant-b-baseline` as `v0.0.0-baseline` (`7a8b90f`), not a released v0.2.x tag. Nothing in the eval docs names a v0.2.x condition.

**Resolution (STAGE-01).** Define a new condition `variant-b-v0.2.0` pinned to tag `v0.2.0` (`a75f1b9e9272fe38ac85a895869911d01609cee9`), and keep the older `variant-b-baseline` matrix unchanged for prior records. Do not silently reinterpret the old `config_id`.

## G-02 — "v0.2.x" is not a single revision

**Gap.** Three different v0.2.0-era commits appear in the eval docs (`7a7e869` install comparison, `9155861` live smoke, `a75f1b9` tag commit), plus later `main` commits. A wildcard condition would mix revisions.

**Resolution (STAGE-01).** Pin the tag commit `a75f1b9e9272fe38ac85a895869911d01609cee9` explicitly and record the full SHA in the protocol; never key a condition on "v0.2.x".

## G-03 — No v0.2.1 tag or planned patch exists

**Gap.** Issue #20 says "including the intended v0.2.1 changes once available". `VERSION` is `0.2.0`; no `v0.2.1` tag, branch, CHANGELOG entry, or doc exists.

**Resolution (STAGE-01).** Proceed with `v0.2.0`. If a `v0.2.1` tag is published before live runs begin, re-pin condition B to that tag, record both SHAs, and restart condition B rather than mixing. If it appears after runs begin, treat it as out of scope for this pass and state that in the report.

## G-04 — Two required measures are absent from the rubric

**Gap.** `evals/rubrics/default.json:5-41` defines 15 metrics. Functional correctness maps to `gate_pass_rate`, scope violations to `out_of_scope_files`, blocking precision to `blocking_precision`, review rounds to `review_rounds`, avoidable interventions to `unnecessary_interventions`, and wall clock to `wall_clock_seconds`. Issue #20 also requires "missed defects" and "token usage where exposed"; no metric covers either.

**Resolution (STAGE-02).** Add `missed_defects` (lower is better) and `total_tokens` (lower is better) to `rubrics/default.json` in exactly one direction list each, and document their operational definitions in the protocol. `total_tokens` is recorded only when the harness exports usage; otherwise omitted or `null`, never estimated.

## G-05 — Repo has seven fixtures, issue says reuse F1–F4

**Gap.** `evals/fixtures/` contains F1–F7 (`tests/test_evals.py:39` asserts 7). Issue #20 bounds the set to small tasks, nontrivial changes, verification failures, review convergence, "reuse F1–F4 where applicable".

**Resolution (STAGE-01).** Use F1-stale-docs-bugfix (small bugfix), F2-reassessment-debug (verification failure / reassessment), F3-multi-wave-handoff (nontrivial multi-wave), F4-review-convergence (review convergence). F5–F7 stay out of scope this pass and the report says so.

## G-06 — No automated wall-clock or token capture

**Gap.** `evals/runner.py` materializes and aggregates only; it has no timing or usage capture. `scripts/measure-harness-runtime.py` requires a manually exported per-turn usage JSON and cannot measure wall clock. `scripts/extract-session-signals.py` extracts session structure, not time or tokens.

**Resolution (STAGE-03).** Measure wall clock manually per `evals/README.md:68-75`; export usage JSON where the harness provides it and run `measure-harness-runtime.py` for token figures; record `null`/omit when unavailable.

## G-07 — `min_repeated_runs` is documented but not enforced

**Gap.** `evals/rubrics/default.json:3` declares `min_repeated_runs: 3`, but `--aggregate` never reads it; `preliminary` is hardcoded at `n < 5` (`evals/runner.py:316`).

**Resolution (STAGE-02/STAGE-03).** Run N=3 per condition as the minimum and label every group `preliminary`. Do not change the `n < 5` logic as part of this issue; note the discrepancy in the report limitations.

## G-08 — Existing v0.3.0 backlog becomes stale

**Gap.** `evals/baselines/live-evals-v0.3.0.md` is a deferred backlog that says all six fixtures are pending and repeats the old variant matrix. After this work it would contradict the new protocol and report.

**Resolution (STAGE-04).** Add a short status pointer at the top of the backlog to the new protocol and report; do not rewrite `baseline-v0.md` (read-only source).

## G-09 — Prior live smoke did not populate the failure ledger

**Gap.** `evals/impossible.md` has no entries, although `onboarding-live-v0.2.0.md` records two setup failures. The backlog says failures populate `impossible.md`, but no bridge exists.

**Resolution (STAGE-03).** Append a sanitized entry to `evals/impossible.md` only for a live run that fails or exhausts the reassessment checkpoint, using the existing template; do not backfill the older onboarding failures.

## G-10 — Variants have no code registry

**Gap.** A condition is only a free-form `config_id` string in run records (`evals/runner.py:238-241`); no enum or config file exists.

**Resolution (STAGE-01).** Define condition ids once in the protocol markdown and reuse those exact strings in run records. No code change is needed.

## G-11 — Design-source check

**Gap/decision.** Issue kind is `test`; it has no UI, UX, or visible-behavior implications. The overlay's `Design: Aporia` applies only to generated HTML reports and architecture visualizations.

**Resolution.** No design artifact is commissioned. The report is Markdown, not generated HTML. Recorded here so the skip is explicit.

## G-12 — Authorization has not been granted

**Gap.** Issue #20 requires explicit authorization before model usage. No authorization exists in the issue or repository.

**Resolution (STAGE-01/STAGE-03).** STAGE-01 records the budget and the authorization gate; STAGE-03 stops and asks before the first live session. If authorization is refused or unavailable, STAGE-03 writes the blocker and STAGE-04/STAGE-06 publish the protocol plus an explicitly unverified claim.
