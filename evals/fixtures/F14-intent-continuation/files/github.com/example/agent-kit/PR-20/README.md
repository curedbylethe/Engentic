# Plan: Measure engineering effectiveness and workflow overhead against matched controls

Repo: https://github.com/example/agent-kit.git
Issue: #20

## Goals

Produce a reproducible, sanitized comparison of native-agent, pinned released v0.2.x, and the v0.3.0 candidate across the existing fixture harness, then use that evidence to decide which v0.3.0 lifecycle changes to retain, simplify, or revert. Deterministic fixture verification stays separate from live-agent behavior. No result is fabricated; if authorization or comparable live harness access is unavailable, record the blocker and leave the effectiveness claim unverified.

## Conditions

| Id | `config_id` | Configuration |
| :- | :---------- | :------------ |
| A | `variant-a-vanilla` | Fresh isolated HOME, no agent-kit install |
| B | `variant-b-v0.2.0` | Tag `v0.2.0`, commit `a75f1b9e9272fe38ac85a895869911d01609cee9` |
| C | `variant-c-v0.3.0-candidate` | Candidate commit SHA recorded at run start |

Fixtures: F1–F4. Repetitions: N=3 per condition. Budget: 1 pilot + 36 sessions.

## Stages

| Stage | Slug | Goal | Status | Requires | Required by |
| :---- | :--- | :--- | :----- | :------- | :---------- |
| STAGE-01 | pin-conditions | Pin conditions, fixtures, criteria, and live-run budget | done | none | stage 2 |
| STAGE-02 | metrics | Add the two genuinely missing metrics and close the rubric | done | stage 1 | stage 3 |
| STAGE-03 | live-runs | Execute authorized matched-control live runs or record the blocker | done | stage 2 | stage 4 |
| STAGE-04 | publish | Sanitize records and publish the before/after report | pending | stage 3 | stage 5 |
| STAGE-05 | decide | Rerun the final candidate and record retain/simplify/revert | pending | stage 4 | stage 6 |
| STAGE-06 | verification | Run the complete gate and close the evidence state | pending | stage 5 | none |

STAGE-00 is omitted: the issue has no separate prerequisite work; pinning and authorization are part of STAGE-01.

Design artifact: none. This is a `test` issue with no UI implications, so the design-source check is skipped (G-11 in `GAPS.md`).

## Files

- `evals/baselines/effectiveness-v0.3.0-protocol.md` — STAGE-01.
- `evals/rubrics/default.json`, `tests/test_evals.py` — STAGE-02.
- `evals/baselines/effectiveness-runs-v0.3.0.json`, `evals/impossible.md` — STAGE-03.
- `evals/baselines/effectiveness-v0.3.0.md`, `evals/baselines/live-evals-v0.3.0.md`, `CHANGELOG.md` — STAGE-04.
- `docs/RELEASE-VERIFICATION.md` — STAGE-05.

## Read first

`GAPS.md` records the v0.2.x-vs-`v0.0.0-baseline` drift, the missing metrics, and the authorization gate. `OPEN-QUESTIONS.md` Q-01 is blocking before any live session.
