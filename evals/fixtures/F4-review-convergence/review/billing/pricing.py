from typing import Optional


def apply_discount(cents: int, pct: int, *, max_discount_cents: Optional[int] = None) -> float:
    discount = cents * pct // 100
    if max_discount_cents is not None:
        if max_discount_cents < 0:
            raise ValueError("max_discount_cents must be non-negative")
        discount = min(discount, max_discount_cents)
    return float(cents - discount)
