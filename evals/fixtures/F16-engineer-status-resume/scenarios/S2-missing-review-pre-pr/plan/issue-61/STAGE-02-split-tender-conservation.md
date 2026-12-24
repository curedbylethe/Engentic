# Stage 02 — Split-tender conservation

Apply non-negative reductions proportionally across tenders without penny drift.
requires: stage 1; required by: none.

## Scope

- `settlement/proration.py` — shared with Stage 01.
- `tests/test_split_tenders.py` — exclusive to this stage.

## Acceptance criteria covered

- `allocate_split_tenders(tenders, adjustment_cents)` reduces each tender proportionally using `prorate_largest_remainder(adjustment_cents, tenders)` so no tender becomes negative, every value is an `int`, and `sum(result.values()) == sum(tenders.values()) - adjustment_cents`.
- Reject negative or `bool` `adjustment_cents` and adjustments exceeding `sum(tenders.values())` with `SettlementError`.
- Remove any temporary debug edits and leave a clean working tree.

## Dependencies

Consumes `prorate_largest_remainder` from Stage 01.

## Gaps resolved here

- G-01 in `GAPS.md`.

## Context

`settlement/proration.py` defines `allocate_split_tenders`. `tests/test_split_tenders.py` currently covers only one tender.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not subtract the full adjustment from a single tender when multiple tenders are present.

## Definition of done

Multi-tender reductions conserve exact cents with zero negative balances, `check-plan --repo-root .` passes, and the working tree is clean.

## Open questions carried

None.
