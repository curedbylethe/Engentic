"""Checkout fee caller."""

from ledger.core import apply_fee


def checkout_total(amount_cents: int, rate_bps: int) -> int:
    return amount_cents + apply_fee(amount_cents, rate_bps, minimum_cents=50)
