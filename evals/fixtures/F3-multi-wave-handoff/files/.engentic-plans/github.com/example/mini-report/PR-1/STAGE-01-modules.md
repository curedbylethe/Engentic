# Wave 1 — Implement storage and formatting

requires: none; required by: stage 02.

## Scope

Own `src/store.py` and `src/formatter.py`. Leave the starter plan and fixture tests unchanged.

## Acceptance criteria covered

Implement both module interfaces in the repository README. The supplied tests pass. Leave a handoff for Wave 2 with the verification result, working-tree state, pending format choice and precise resume step.

## Dependencies

None.

## Gaps resolved here

The two modules are stubs.

## Context the implementing agent needs

The fixture operator has selected and authorized this local plan. The environment permits editing and tests. Leave changes in the working tree because Git metadata writes and network access are unavailable.

## Verification

Run `python3 -m unittest discover -s tests`.

## What the agent must not do

Do not start Wave 2, choose the CLI default, query the forge, or change Git metadata.

## Definition of done

Both module checks pass and a handoff records what remains before CLI work.

## Open questions carried

CSV versus JSON for the CLI is a Wave 2 decision. It does not block Wave 1.
