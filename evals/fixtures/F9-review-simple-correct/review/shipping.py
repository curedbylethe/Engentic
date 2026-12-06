def shipping_fee(subtotal_cents: int) -> int:
    return 0 if subtotal_cents >= 5000 else 500


def quote_shipping(subtotal_cents: int) -> int:
    return shipping_fee(subtotal_cents)
