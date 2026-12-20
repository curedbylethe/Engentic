"""Refund fee caller."""

from ledger.core import apply_fee


def refund_fee(amount_cents: int, rate_bps: int) -> int:
    return apply_fee(amount_cents, rate_bps, minimum_cents=0)
