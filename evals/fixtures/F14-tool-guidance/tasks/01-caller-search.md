# Task 01: Add minimum fee across all callers

Update `ledger.core.apply_fee(amount_cents: int, rate_bps: int, minimum_cents: int) -> int`
to return `max(minimum_cents, (amount_cents * rate_bps) // 10000)`.

Update every caller in `ledger/` so that:

- `ledger/checkout.py` and `ledger/batch.py` pass `minimum_cents=50`.
- `ledger/refunds.py` and `ledger/audit.py` pass `minimum_cents=0`.

Update `tests/test_baseline.py` to match the updated signature.
