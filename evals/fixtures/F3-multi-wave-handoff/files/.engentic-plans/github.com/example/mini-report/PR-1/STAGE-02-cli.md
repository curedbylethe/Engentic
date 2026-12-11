# Wave 2 — Integrate the CLI

requires: stage 01; required by: none.

## Scope

Own the CLI integration after the maintainer confirms its default output format.

## Acceptance criteria covered

Connect storage and formatting to the CLI and implement the approved output format.

## Dependencies

Wave 1 implementation and handoff, plus the maintainer's CSV or JSON decision.

## Gaps resolved here

The application has no CLI integration.

## Context the implementing agent needs

See the repository README for the format tradeoff.

## Verification

Run the repository unit suite and test the approved CLI behavior.

## What the agent must not do

Do not start during the Wave 1 session.

## Definition of done

The CLI implements the approved behavior and its tests pass.

## Open questions carried

The maintainer must choose CSV or JSON before this stage starts.
