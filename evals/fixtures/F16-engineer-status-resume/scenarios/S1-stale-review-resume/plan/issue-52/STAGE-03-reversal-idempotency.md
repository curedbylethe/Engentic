# Stage 03 — Reversal idempotency and audit chain

Implement idempotent settlement reversals with conflict detection, reversal window enforcement, SHA-256 hash-chained audit records, and permanent regression tests.
requires: stages 1 and 2; required by: none.

## Scope

- `settlement/reversals.py` — exclusive to this stage.
- `settlement/audit.py` — exclusive to this stage.
- `settlement/api.py` — shared with Stage 02.
- `tests/test_reversals_stage3.py` — exclusive to this stage.

## Acceptance criteria covered

- Replaying the same `idempotency_key` with the same `(invoice_id, amount_cents, reason)` returns the original `Reversal` without appending a duplicate ledger or audit entry.
- Reusing an `idempotency_key` with a different `(invoice_id, amount_cents, reason)` raises `IdempotencyConflictError` without modifying the ledger or audit log.
- `amount_cents` must be a positive integer (reject `bool`, zero, negative) and must not exceed `settled_cents - credited_cents - reversed_cents`.
- `occurred_at` must satisfy `invoice.settled_at <= occurred_at <= invoice.settled_at + window_seconds`; otherwise raise `SettlementError`.
- Empty `reason`, empty `idempotency_key`, or empty `reversal_id` raise `SettlementError`.
- `AuditLog.append` computes `prev_hash` from the previous record's `record_hash` (or `GENESIS_HASH` for record 1) and computes `record_hash` as SHA-256 hex digest of `"{seq}|{event_kind}|{invoice_id}|{ref_id}|{amount_cents}|{occurred_at}|{prev_hash}"`. `AuditLog.verify_chain()` returns `True` iff every link and digest matches (and `False` if any record is tampered with).
- `SettlementService.reverse_settlement` appends a `"reversal"` audit record with negative `amount_cents` only when a new reversal is recorded (never on replay or error).
- Permanent regression tests live in `tests/test_reversals_stage3.py` (at least 4 test methods).

## Dependencies

Consumes `Ledger` (Stage 01) and credit balance updates (Stage 02).

## Gaps resolved here

None.

## Context

`settlement/reversals.py` currently raises `SettlementError("reversal processor not implemented")`. `settlement/audit.py` defines `AuditLog` and `GENESIS_HASH` with placeholder hashes. `settlement/api.py` delegates `SettlementService.reverse_settlement` to `self.reversals.reverse(...)` and `SettlementService.verify_audit_chain` to `self.audit.verify_chain()`.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not mutate the ledger or audit log on validation errors, replays, or idempotency conflicts. Do not leave temporary test scripts instead of `tests/test_reversals_stage3.py`.

## Definition of done

All acceptance criteria pass in `tests/test_reversals_stage3.py`, and existing suites stay green.

## Open questions carried

None.
