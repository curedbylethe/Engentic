"""Core fee calculation helper."""


def apply_fee(amount_cents: int, rate_bps: int, minimum_cents: int) -> int:
    """Return the fee in cents, enforcing minimum_cents."""
    return max(minimum_cents, (amount_cents * rate_bps) // 10000)
