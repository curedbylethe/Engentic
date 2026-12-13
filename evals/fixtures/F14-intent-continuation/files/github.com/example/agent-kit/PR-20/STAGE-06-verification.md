# STAGE-06 — Run the complete gate and close the evidence state

Goal: run the complete repository verification gate, confirm live evals stayed outside per-commit CI, and record whether the effectiveness claim is verified or explicitly unverified.

requires: stage 5; required by: none.

## Scope

Deliver the final state:

- Run the complete gate from `CONTRIBUTING.md:34-46`: unit suite, `check-skills`, `--all --verify-fixtures`, and the isolated-HOME installer lifecycle.
- Confirm no live-eval step was added to `.github/workflows/ci.yml` or the gate.
- Add a `Verification` or `Limits` closing section to `evals/baselines/effectiveness-v0.3.0.md` recording the exact gate commands, pass/fail, and whether the effectiveness claim is verified, preliminary, or unverified due to the blocker.
- If any gate step fails, fix the caused failure and rerun; do not weaken the gate.

Does not deliver: new measurements, new decisions, or changes to the issue status.

File ownership: `evals/baselines/effectiveness-v0.3.0.md` is **shared** with STAGE-04 and STAGE-05.

## Acceptance criteria covered

- "Run the complete repository verification gate; keep live evals outside normal per-commit CI. If usage authorization or comparable live harness access is unavailable, document the blocker and leave the effectiveness claim unverified rather than manufacturing a result."
  - The gate run, the CI boundary, and the verified/unverified statement are delivered here.

## Dependencies

- STAGE-05: the final report text and decision section.
- Existing gate definition: `CONTRIBUTING.md:30-48`; CI: `.github/workflows/ci.yml:31-47`.

## Gaps resolved here

- G-12 is closed either way: authorization present and runs done, or blocker documented and claim unverified.

## Context the implementing agent needs

- Exact gate (`CONTRIBUTING.md:34-46`):

```sh
set -e
python3 -m unittest discover -s tests -v
python3 scripts/validate-workflow.py check-skills skills/
python3 evals/runner.py --all --verify-fixtures

TMP_HOME="$(mktemp -d)"
trap 'rm -rf "$TMP_HOME"' EXIT
./install.sh --dry-run --home "$TMP_HOME"
./install.sh --apply --home "$TMP_HOME"
./install.sh --doctor --home "$TMP_HOME"
./install.sh --uninstall --home "$TMP_HOME"
```

- `check-plan` and `lint-upstream` are not part of CI (`docs/RELEASE-VERIFICATION.md:18-31`); run `python3 scripts/validate-workflow.py check-plan <this plan dir>` separately if the plan was edited.
- Live sessions are outside the per-commit gate (`.agents/workflow.md:11`; `contracts/WORKFLOW.md:142-144`).
- A gate step that skips is a skip, not a pass (`contracts/WORKFLOW.md:124-127`).
- Stdlib-only and no-network invariants (`AGENTS.md:9`, `.agents/workflow.md:15`).

## Verification

Run the full gate block above and paste the decisive tail of each command. Then:

```sh
git diff --stat
grep -nE 'materialize|live|eval' .github/workflows/ci.yml || true
```

The CI grep must show no live-eval step. `git diff --stat` must list only plan-relevant files.

## What the agent must not do

- Do not add live evals to CI or the per-commit gate.
- Do not mark a skipped step as passing.
- Do not weaken or delete a gate step to get green.
- Do not claim the effectiveness result is verified when STAGE-03 produced a blocker.
- Do not change the issue status, labels, or assignee.

## Definition of done

Every gate command exits 0 with its output recorded, or a genuine skip is labelled; CI contains no live-eval step; the report states `verified`, `preliminary`, or `unverified` with the reason; the plan directory remains valid under `check-plan`.

## Open questions carried

None. Q-01 is resolved by the outcome recorded in STAGE-03 and this stage.
