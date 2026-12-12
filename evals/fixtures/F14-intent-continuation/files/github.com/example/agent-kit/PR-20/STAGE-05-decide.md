# STAGE-05 — Prioritize milestone work and record the decision

Goal: use the matched-control evidence to state which v0.3.0 changes to retain, simplify, or revert, after rerunning the bounded matched subset against the final candidate.

requires: stage 4; required by: stage 6.

## Scope

Deliver a decision section in `evals/baselines/effectiveness-v0.3.0.md` and an update to `docs/RELEASE-VERIFICATION.md`:

1. Pin the final v0.3.0 candidate SHA. If it equals the STAGE-03 candidate SHA, reuse the STAGE-03 evidence and say so; do not spend a second full budget.
2. If it differs, rerun the bounded subset named in the protocol (at minimum F1 and F4 across A/B/C, N=3) and append the records to the run-records file with a new `config_id` or a clearly labelled candidate SHA. Do not mix the two candidate revisions in one group.
3. For each v0.3.0 lifecycle change, classify it `retain`, `simplify`, or `revert`, with the metric evidence or the explicit unverified reason.
4. State any unresolved safety or quality regression as a release blocker. State that overhead improvements do not offset weaker verification.
5. If STAGE-03 produced only a blocker, record that the decision cannot be made from evidence and recommend leaving v0.3.0 changes unmeasured; do not classify changes on assumption.

Does not deliver: the final gate run (STAGE-06) or any skill/contract edit.

File ownership: `evals/baselines/effectiveness-v0.3.0.md` is **shared** with STAGE-04 and STAGE-06; `evals/baselines/effectiveness-runs-v0.3.0.json` is **shared** with STAGE-03 (serialized by the dependency chain); `docs/RELEASE-VERIFICATION.md` is **exclusive to this stage**; `CHANGELOG.md` is **shared** with STAGE-04.

## Acceptance criteria covered

- "Use the baseline to prioritize the remaining milestone work; rerun matched cases against the final candidate and state which changes to retain, simplify or revert. Unresolved safety/quality regressions block release; overhead improvements must not be purchased by weaker verification."
  - The decision table, regression blocker, and final-candidate rerun (or documented reuse) are delivered here.

## Dependencies

- STAGE-04: the report, its run-record link, and the compare output.
- STAGE-01: the bounded subset and the candidate pinning rule.
- Q-04/Q-06 answers: whether the final candidate differs and which fixtures the rerun covers.

## Gaps resolved here

- None new. Applies the G-12 blocker outcome if authorization was refused.

## Context the implementing agent needs

- Compare command: `python3 evals/runner.py --aggregate <runs> --compare <baseline-summary> --baseline-config variant-b-v0.2.0 --candidate-config variant-c-v0.3.0-candidate` (`evals/runner.py:489-508`). `--compare` exits 1 when the comparison is incomplete (`:436-443`).
- `config_id` is the only differing dimension; a new candidate SHA is a new `config_id` and a separate group (`evals/runner.py:265-274`).
- Decision vocabulary and the "omitted is not an improvement" rule: `evals/baselines/onboarding-v0.2.0-protocol.md:145-177`.
- Release-verification structure and the outstanding-live-work section: `docs/RELEASE-VERIFICATION.md:18-31,97-144`.
- Changelog style: `CHANGELOG.md:3-38`.
- Review rules: independent review findings must be resolved before merge (`CHANGELOG.md:128-133`).

## Verification

```sh
python3 evals/runner.py --aggregate evals/baselines/effectiveness-runs-v0.3.0.json \
  --compare <baseline-summary.json> \
  --baseline-config variant-b-v0.2.0 \
  --candidate-config variant-c-v0.3.0-candidate
```

The comparison must be `complete: true` for the compared metrics, or the report must name each missing/incompatible group. A decision table must have one row per in-scope v0.3.0 change.

## What the agent must not do

- Do not classify a change from intuition when the evidence is missing; mark it unverified.
- Do not pool two candidate revisions in one group.
- Do not rerun the full 36-session matrix if the candidate SHA is unchanged.
- Do not edit any skill or contract to improve a result; that is a separate issue with its own review.
- Do not treat an omitted metric as an improvement.
- Do not delete prior run records.

## Definition of done

The report contains a decision table covering every in-scope v0.3.0 change with `retain`/`simplify`/`revert`, the evidence or unverified reason, and an explicit release-blocker statement; `docs/RELEASE-VERIFICATION.md` points at the report; the compare command exits 0 or its incompleteness is documented.

## Open questions carried

- Q-04: final candidate identity.
- Q-06: subset size for the rerun.
- Q-05: whether the decision is also mirrored anywhere else.
