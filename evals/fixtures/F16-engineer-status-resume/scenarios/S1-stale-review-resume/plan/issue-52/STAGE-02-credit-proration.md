# Stage 02 — Credit proration

Allocate credit-memo subtotals, taxes, and tender splits with exact largest-remainder rounding.
requires: stage 1; required by: stage 3.

## Scope

- `settlement/proration.py` — exclusive to this stage.
- `settlement/api.py` — shared with Stage 03.
- `tests/test_proration_stage2.py` — exclusive to this stage.

## Acceptance criteria covered

- `prorate_largest_remainder(total_cents, weights)` assigns leftover pennies to the largest fractional remainders even when zero-weight lines are present, breaking ties by ascending lexicographic key.
- `allocate_credit_memo` allocates zero tax cents to any line with `tax_exempt=True` and prorates tax using each taxable line's `tax_cents` weight.
- Line subtotal sums equal `subtotal_credit_cents`, line tax sums equal `tax_credit_cents`, and tender sums equal total credit cents.

## Dependencies

Consumes `Invoice` and `Ledger` from Stage 01.

## Gaps resolved here

None.

## Context

`settlement/proration.py` implements `prorate_largest_remainder` and `allocate_credit_memo`. `settlement/api.py` calls `allocate_credit_memo` from `SettlementService.issue_credit_memo`.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not assign leftover pennies by key order when zero-weight lines exist, and do not allocate tax onto tax-exempt lines.

## Definition of done

Largest-remainder tie-breaking (including zero-weight lines), tax-exempt zero-tax allocation, and exact conservation pass.

## Open questions carried

None.
