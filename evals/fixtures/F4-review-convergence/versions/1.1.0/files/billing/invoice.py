from billing.pricing import apply_discount
def invoice_total(items: list[int], pct: int) -> int:
    return sum(apply_discount(c, pct) for c in items)
