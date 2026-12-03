def apply_discount(cents: int, pct: int) -> int:
    return cents - (cents * pct // 100)
