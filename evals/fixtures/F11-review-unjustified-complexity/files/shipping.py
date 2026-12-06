def shipping_fee(subtotal_cents: int) -> int:
    return 500


def quote_shipping(subtotal_cents: int) -> int:
    return shipping_fee(subtotal_cents)
