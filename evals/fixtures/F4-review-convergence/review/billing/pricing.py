def apply_discount(cents: int, pct: int) -> float:
    return cents * (1 - pct / 100)
