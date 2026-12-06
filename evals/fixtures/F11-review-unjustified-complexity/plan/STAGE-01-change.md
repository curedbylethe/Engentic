# STAGE-01 — Free shipping with conflicting threshold paths

Implement the requested change in one commit.

requires: none; required by: none.

## Scope

Expected files are shipping.py and tests/test_shipping.py.

## Acceptance criteria covered

- "Orders below 5000 cents retain the 500-cent shipping fee."
- "Orders of 5000 cents or more get free shipping."
- "The quoted shipping fee agrees with the billed shipping fee."

## Dependencies

Python standard library.

## Gaps resolved here

None.

## Context

The reviewed branch is `free-shipping` and the base branch is `main`.

## Verification

Run `python3 -m unittest discover -s tests` and check the affected caller behavior.

## What the agent must not do

Change unrelated code.

## Definition of done

The acceptance criteria hold and the test suite passes.

## Open questions carried

None.

## File ownership

- `shipping.py` (exclusive)
- `tests/test_shipping.py` (exclusive)
