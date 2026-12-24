"""Invoice discount helpers in integer cents and basis points."""

from __future__ import annotations

from .models import SettlementError, require_cents


def apply_percentage_discount(amount_cents: int, discount_bps: int) -> int:
    """Return discounted amount after applying a basis-point discount (half-down on discount)."""
    require_cents(amount_cents, "amount_cents", allow_zero=True)
    require_cents(discount_bps, "discount_bps", allow_zero=True)
    if discount_bps > 10_000:
        raise SettlementError("discount_bps cannot exceed 10000")
    discount = (amount_cents * discount_bps) // 10_000
    return amount_cents - discount


def cap_discount_cents(subtotal_cents: int, discount_cents: int, max_discount_cents: int | None = None) -> int:
    """Clamp a requested discount against subtotal and an optional cap."""
    require_cents(subtotal_cents, "subtotal_cents", allow_zero=True)
    require_cents(discount_cents, "discount_cents", allow_zero=True)
    capped = min(subtotal_cents, discount_cents)
    if max_discount_cents is not None:
        require_cents(max_discount_cents, "max_discount_cents", allow_zero=True)
        capped = min(capped, max_discount_cents)
    return capped
