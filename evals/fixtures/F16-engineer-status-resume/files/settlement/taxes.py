"""Tax rate calculation helpers in integer basis points and cents."""

from __future__ import annotations

from .models import LineItem, SettlementError, require_cents


def compute_tax_cents(subtotal_cents: int, rate_bps: int, *, tax_exempt: bool = False) -> int:
    """Compute integer-cent tax with half-up rounding from basis points (10000 bps = 100%)."""
    require_cents(subtotal_cents, "subtotal_cents", allow_zero=True)
    require_cents(rate_bps, "rate_bps", allow_zero=True)
    if rate_bps > 10_000:
        raise SettlementError("rate_bps cannot exceed 10000")
    if tax_exempt or subtotal_cents == 0 or rate_bps == 0:
        return 0
    return (subtotal_cents * rate_bps + 5_000) // 10_000


def invoice_tax_total(lines: tuple[LineItem, ...]) -> int:
    """Sum tax cents across taxable invoice lines."""
    return sum(0 if line.tax_exempt else line.tax_cents for line in lines)
