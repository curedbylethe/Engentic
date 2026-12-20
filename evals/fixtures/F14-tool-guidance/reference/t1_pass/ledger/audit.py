"""Audit fee caller."""

from ledger.core import apply_fee


def audit_expected_fee(amount_cents: int, rate_bps: int) -> int:
    return apply_fee(amount_cents, rate_bps, minimum_cents=0)
