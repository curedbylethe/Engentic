# STAGE-01 — Pin conditions, fixtures, criteria, and budget

Goal: write the comparison protocol that fixes the three conditions, the bounded fixture set, observable success/failure criteria, and the live-run budget.

requires: none; required by: stage 2.

## Scope

Deliver `evals/baselines/effectiveness-v0.3.0-protocol.md`, a Markdown protocol that fixes, before any lifecycle behavior changes:

- Condition A `variant-a-vanilla`: fresh isolated HOME, no agent-kit install.
- Condition B `variant-b-v0.2.0`: install from tag `v0.2.0`, commit `a75f1b9e9272fe38ac85a895869911d01609cee9`.
- Condition C `variant-c-v0.3.0-candidate`: install from the candidate commit SHA recorded at run start.
- Fixture set F1-stale-docs-bugfix, F2-reassessment-debug, F3-multi-wave-handoff, F4-review-convergence.
- Per-fixture observable success and failure criteria, including what counts as a missed defect and a scope violation.
- Metric list and the mapping from each issue measure to an existing rubric metric (with the two additions that STAGE-02 makes).
- Run budget: 1 pilot session plus 3 conditions × 4 fixtures × 3 repeats = 36 sessions, with a hard stop.
- The authorization gate and the no-authorization blocker path.

Does not deliver: any live session, any metric code change, any report, any decision.

File ownership: `evals/baselines/effectiveness-v0.3.0-protocol.md` is **exclusive to this stage**.

## Acceptance criteria covered

- "Before changing lifecycle behavior, pin the released v0.2.x revision (including the intended v0.2.1 changes once available), select representative existing fixtures, and define observable success/failure criteria and an explicit live-run budget. Obtain authorization before incurring model usage."
  - Pinning, fixture selection, criteria, and budget are written and verified here.
  - Authorization is requested here and enforced in STAGE-03; this stage records the request and the current status.
- The AC6 blocker clause is prepared here: the protocol states that no result is produced without authorization.

## Dependencies

None. Consumes the existing fixture manifests and rubric as read-only inputs.

## Gaps resolved here

- G-01: condition B is defined as `variant-b-v0.2.0`; the old `variant-b-baseline` is left untouched.
- G-02: the full tag commit SHA `a75f1b9e9272fe38ac85a895869911d01609cee9` is recorded; no wildcard revision.
- G-03: v0.2.0 is used; the v0.2.1 re-pin rule is written.
- G-05: F1–F4 selected, F5–F7 excluded with a reason.
- G-10: condition ids are defined once in this document and reused verbatim.
- G-11: records that no design artifact applies (test issue, Markdown report).
- G-12: records the budget and the authorization gate.

## Context the implementing agent needs

- Fixture manifests: `evals/fixtures/F1-stale-docs-bugfix/fixture.json` through `F4-review-convergence/fixture.json`. Each has `id`, `version`, `title`, `capabilities`, `prompt`, `planted_defects`, `checks`, `expected_initial_status`, `milestone_groups` (`evals/runner.py:23-33`).
- Fixture coverage: F1 small bugfix and sibling sweep; F2 verification failure and reassessment; F3 nontrivial multi-wave handoff; F4 review convergence. See `evals/README.md:5-10` and `evals/baselines/baseline-v0.md:39-49`.
- Revision pinning: `git fetch origin tag v0.2.0`, verify `git rev-parse v0.2.0^{commit}` equals `a75f1b9e9272fe38ac85a895869911d01609cee9`. Installer has no `--ref` flag; pin by checkout or worktree (`CHANGELOG.md:42-62`).
- Conditions and controls: `evals/README.md:9-33` and `evals/baselines/onboarding-v0.2.0-protocol.md:39-59`. `config_id` is the only differing field; harness, harness_version, model, reasoning_effort, fixture_id, and fixture_version are matched controls.
- Run-record shape: `evals/README.md:12-33`.
- Authorization requirement: `evals/baselines/live-evals-v0.3.0.md:36-43`; live sessions are outside the per-commit gate (`.agents/workflow.md:11`).
- Prior recorded controls for guidance only: `evals/baselines/onboarding-live-v0.2.0.md:12-16` (Codex, `harness_version 0.173.0`, model `gpt-6.2-sol`, effort `low`).

## Verification

Run and paste the decisive output:

```sh
git rev-parse v0.2.0^{commit}
python3 evals/runner.py --list
```

Checklist that STAGE-03 will consume:

- protocol names exactly three conditions and their `config_id` strings;
- protocol names exactly F1–F4 and says F5–F7 are out of scope;
- protocol states success and failure per fixture, including missed-defect and scope-violation definitions;
- protocol states the arithmetic `3 × 4 × 3 = 36` plus 1 pilot;
- protocol states that no live session runs without recorded authorization.

## What the agent must not do

- Do not run any live session or `--materialize` an agent session in this stage.
- Do not edit `evals/baselines/baseline-v0.md` or the old variant matrix.
- Do not invent token, cost, or duration numbers; the pilot produces them.
- Do not change any skill, contract, or rule to make the candidate look better.
- Do not add a network call, dependency, or new orchestration runtime.

## Definition of done

`evals/baselines/effectiveness-v0.3.0-protocol.md` exists and contains the three condition ids, the pinned SHAs, the F1–F4 selection, per-fixture criteria, the metric mapping, the budget arithmetic, and the authorization gate. The two verification commands above produce the expected output.

## Open questions carried

- Q-01 (blocking): authorization and budget.
- Q-02: harness/model/effort choice for the live condition.
- Q-03: whether a v0.2.1 tag should be awaited.
