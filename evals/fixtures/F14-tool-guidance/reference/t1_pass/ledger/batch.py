"""Batch fee caller."""

from ledger.core import apply_fee


def batch_fees(amounts: list[int], rate_bps: int) -> list[int]:
    return [apply_fee(amount, rate_bps, minimum_cents=50) for amount in amounts]
