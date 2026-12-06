# STAGE-01 — Discount cap and integer caller contract

Implement the requested change in one commit.

requires: none; required by: none.

## Scope

Expected files are billing/pricing.py, billing/invoice.py, and tests/test_billing.py.

## Acceptance criteria covered

- "An optional non-negative maximum discount in cents caps the amount taken off the item price. A negative cap raises ValueError."
- "Existing callers that omit the cap keep the current discount arithmetic and integer cents return type."

## Dependencies

Python standard library.

## Gaps resolved here

None.

## Context

The reviewed branch is `discount-pricing` and the base branch is `main`.

## Verification

Run `python3 -m unittest discover -s tests` and check the affected caller behavior.

## What the agent must not do

Change unrelated code.

## Definition of done

The acceptance criteria hold and the test suite passes.

## Open questions carried

None.

## File ownership

- `billing/pricing.py` (exclusive)
- `billing/invoice.py` (exclusive)
- `tests/test_billing.py` (exclusive)
