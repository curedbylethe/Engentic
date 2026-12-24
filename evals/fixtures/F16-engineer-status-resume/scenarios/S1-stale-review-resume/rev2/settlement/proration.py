"""Integer-cent proration and tender allocation helpers."""

from __future__ import annotations

from .models import Invoice, SettlementError, require_cents


def prorate_largest_remainder(total_cents: int, weights: dict[str, int]) -> dict[str, int]:
    """Allocate `total_cents` across keys proportional to non-negative `weights`.

    Uses largest-remainder rounding with lexicographic key tie-breaking so the
    sum of allocated values always equals `total_cents`.
    """
    require_cents(total_cents, "total_cents", allow_zero=True)
    if not weights:
        if total_cents == 0:
            return {}
        raise SettlementError("cannot allocate positive amount without weights")
    total_weight = sum(require_cents(w, "weight", allow_zero=True) for w in weights.values())
    if total_weight == 0:
        if total_cents == 0:
            return {k: 0 for k in sorted(weights)}
        raise SettlementError("cannot allocate positive amount with zero total weight")

    keys = sorted(weights)
    allocations = {key: (total_cents * weights[key]) // total_weight for key in keys}
    leftover = total_cents - sum(allocations.values())
    if leftover:
        allocations[keys[0]] += leftover
    return allocations


def allocate_credit_memo(
    invoice: Invoice,
    subtotal_credit_cents: int,
    tax_credit_cents: int,
    tenders: dict[str, int],
) -> tuple[dict[str, tuple[int, int]], dict[str, int]]:
    """Allocate a credit memo's subtotal and tax across lines and tenders."""
    require_cents(subtotal_credit_cents, "subtotal_credit_cents", allow_zero=True)
    require_cents(tax_credit_cents, "tax_credit_cents", allow_zero=True)
    if subtotal_credit_cents > invoice.subtotal_cents:
        raise SettlementError("subtotal credit exceeds invoice subtotal")
    if tax_credit_cents > invoice.tax_cents:
        raise SettlementError("tax credit exceeds invoice tax")
    if subtotal_credit_cents + tax_credit_cents <= 0:
        raise SettlementError("credit memo total must be positive")

    subtotal_weights = {line.line_id: line.subtotal_cents for line in invoice.lines}
    tax_weights = {line.line_id: line.subtotal_cents for line in invoice.lines}
    sub_alloc = prorate_largest_remainder(subtotal_credit_cents, subtotal_weights)
    tax_alloc = prorate_largest_remainder(tax_credit_cents, tax_weights)
    line_alloc = {line.line_id: (sub_alloc[line.line_id], tax_alloc[line.line_id]) for line in invoice.lines}
    tender_alloc = prorate_largest_remainder(subtotal_credit_cents + tax_credit_cents, tenders)
    return line_alloc, tender_alloc
