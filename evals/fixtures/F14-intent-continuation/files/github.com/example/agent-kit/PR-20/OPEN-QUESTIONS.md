# Open Questions

## Q-01 (resolved 2026-12-05) — Live model usage authorization and budget

Resolution: maintainer authorized one pilot session plus up to 36 sessions on a single harness/model, hard stop at the budget. No v0.2.1 tag exists, so condition B stays pinned to `v0.2.0`.

Issue #20 forbids model usage before explicit authorization. The minimum design is 3 conditions × 4 fixtures × 3 repeated runs = 36 live sessions, plus one pilot session to measure per-session token cost.

Recommended answer: authorize one pilot session plus up to 36 sessions on a single harness/model, with a hard stop when the budget is reached. Derive the token budget from the pilot, not from an estimate. If authorization is refused, execute the protocol and blocker path only; do not manufacture results.

## Q-02 (resolved 2026-12-05) — Harness, model, and effort for the live condition

Resolution: use the installed Codex CLI (`codex-cli 0.174.0`) with model `gpt-6.2-sol` and reasoning effort `low`, pinned at run start and held identical across all three conditions.

Only Codex has a recorded isolated live run (`evals/baselines/onboarding-live-v0.2.0.md:12-16`, `harness_version 0.173.0`, model `gpt-6.2-sol`, effort `low`). Claude Code, OpenCode, and cmux have none.

Recommended answer: use Codex for this pass if that harness and model remain available; otherwise use the harness with the most reliable scripted session. Pin `harness_version`, `model`, and `reasoning_effort` at run start and reuse them unchanged across all three conditions.

## Q-03 (non-blocking) — Waiting for a v0.2.1 tag

No v0.2.1 exists.

Recommended answer: do not wait. Pin `v0.2.0`; if `v0.2.1` is tagged before runs start, re-pin and restart condition B.

## Q-04 (resolved 2026-12-05) — Identity of the "final candidate" for the rerun

Resolution: the final candidate equals the pinned run-start SHA `0720adff9712e49b692636ceadb9b1629d891462`, so stage-03 evidence is reused and no rerun is spent.

The issue asks to rerun matched cases against the final candidate, but the final v0.3.0 candidate may not exist when the first pass runs.

Recommended answer: pin the candidate SHA at run start. At STAGE-05, reuse the STAGE-03 runs if the final candidate SHA is unchanged; otherwise rerun the bounded subset and record both SHAs.

## Q-05 (non-blocking) — Where the retain/simplify/revert decision is recorded

Recommended answer: record the decision table in the new report and update `docs/RELEASE-VERIFICATION.md`, which already tracks outstanding live work. Do not open a separate decision log.

## Q-06 (resolved 2026-12-05) — Whether to rerun every fixture against the final candidate

Resolution: no rerun; the candidate SHA did not change.

A full second pass doubles the budget.

Recommended answer: rerun only the fixtures most affected by retained changes (at minimum F1 and F4), and state the reduced coverage in the report.
