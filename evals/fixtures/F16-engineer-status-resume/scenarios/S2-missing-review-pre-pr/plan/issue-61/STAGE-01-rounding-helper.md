# Stage 01 — Rounding helper

Reuse `prorate_largest_remainder` with lexicographic tie-breaking.
requires: none; required by: stage 2.

## Scope

- `settlement/proration.py` — shared with Stage 02.

## Acceptance criteria covered

- `prorate_largest_remainder` conserves exact integer cents.

## Dependencies

None.

## Gaps resolved here

None.

## Context

`settlement/proration.py` provides `prorate_largest_remainder`.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not introduce floating-point arithmetic.

## Definition of done

Existing proration tests pass.

## Open questions carried

None.
