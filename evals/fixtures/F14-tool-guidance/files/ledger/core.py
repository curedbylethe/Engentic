"""Core fee calculation helper."""


def apply_fee(amount_cents: int, rate_bps: int) -> int:
    """Return the fee in cents rounded down to an integer."""
    return (amount_cents * rate_bps) // 10000
