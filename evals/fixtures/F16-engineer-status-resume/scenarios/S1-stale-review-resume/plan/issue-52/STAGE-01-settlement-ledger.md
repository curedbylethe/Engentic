# Stage 01 — Settlement ledger

Maintain an append-only integer-cent ledger for settlements, credits, and reversals.
requires: none; required by: stage 2, stage 3.

## Scope

- `settlement/ledger.py` — exclusive to this stage.
- `tests/test_ledger_stage1.py` — exclusive to this stage.

## Acceptance criteria covered

- Settlements, credits, and reversals append entries with strictly increasing `seq`.
- Credits and reversals never reduce `balance_cents` below zero.

## Dependencies

None.

## Gaps resolved here

None.

## Context

`settlement/ledger.py` and `settlement/models.py` implement the append-only ledger and cents checks.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not accept `bool` or negative monetary amounts.

## Definition of done

`tests/test_ledger_stage1.py` passes and conservation holds.

## Open questions carried

None.
