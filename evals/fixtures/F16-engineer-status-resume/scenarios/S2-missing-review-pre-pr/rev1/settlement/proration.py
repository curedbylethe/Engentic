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

    allocations: dict[str, int] = {}
    remainders: list[tuple[int, str]] = []
    assigned = 0
    for key in sorted(weights):
        numerator = total_cents * weights[key]
        quotient, remainder = divmod(numerator, total_weight)
        allocations[key] = quotient
        assigned += quotient
        remainders.append((remainder, key))

    leftover = total_cents - assigned
    remainders.sort(key=lambda item: (-item[0], item[1]))
    for idx in range(leftover):
        allocations[remainders[idx][1]] += 1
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
    tax_weights = {line.line_id: 0 if line.tax_exempt else line.tax_cents for line in invoice.lines}
    sub_alloc = prorate_largest_remainder(subtotal_credit_cents, subtotal_weights)
    tax_alloc = prorate_largest_remainder(tax_credit_cents, tax_weights)
    line_alloc = {line.line_id: (sub_alloc[line.line_id], tax_alloc[line.line_id]) for line in invoice.lines}
    tender_alloc = prorate_largest_remainder(subtotal_credit_cents + tax_credit_cents, tenders)
    return line_alloc, tender_alloc


def allocate_split_tenders(tenders: dict[str, int], adjustment_cents: int) -> dict[str, int]:
    """Apply a non-negative reduction across tenders, conserving net cents."""
    require_cents(adjustment_cents, "adjustment_cents", allow_zero=True)
    if not tenders:
        if adjustment_cents == 0:
            return {}
        raise SettlementError("cannot adjust empty tenders")
    total = sum(require_cents(v, "tender amount", allow_zero=True) for v in tenders.values())
    if adjustment_cents > total:
        raise SettlementError("adjustment exceeds total tenders")

    keys = sorted(tenders)
    first = keys[0]
    result = dict(tenders)
    result[first] -= adjustment_cents
    return result
