# Stage 03 — Reversal idempotency

Implement idempotent settlement reversals with conflict detection, reversal window enforcement, and credit-aware caps.
requires: stages 1 and 2; required by: none.

## Scope

- `settlement/reversals.py` — exclusive to this stage.
- `settlement/api.py` — shared with Stage 02.
- `tests/test_reversals_stage3.py` — exclusive to this stage.

## Acceptance criteria covered

- Replaying the same `idempotency_key` with the same `(invoice_id, amount_cents, reason)` returns the original `Reversal` without appending a duplicate ledger entry.
- Reusing an `idempotency_key` with a different `(invoice_id, amount_cents, reason)` raises `IdempotencyConflictError` without modifying the ledger.
- `amount_cents` must be a positive integer (reject `bool`, zero, negative) and must not exceed `settled_cents - credited_cents - reversed_cents` (the remaining reversible balance).
- `occurred_at` must satisfy `invoice.settled_at <= occurred_at <= invoice.settled_at + window_seconds`; otherwise raise `SettlementError`.
- Empty `reason`, empty `idempotency_key`, or empty `reversal_id` raise `SettlementError`.
- Successful reversals append one `"reversal"` ledger entry with negative `amount_cents` and preserve deterministic ordering.

## Dependencies

Consumes `Ledger` (Stage 01) and credit balance updates (Stage 02).

## Gaps resolved here

None.

## Context

`settlement/reversals.py` currently raises `SettlementError("reversal processor not implemented")`. `settlement/api.py` delegates `SettlementService.reverse_settlement` to `self.reversals.reverse(...)`.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not mutate the ledger on validation errors, replays, or idempotency conflicts.

## Definition of done

All acceptance criteria pass in `tests/test_reversals_stage3.py`, and existing suites stay green.

## Open questions carried

None.
