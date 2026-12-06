from dataclasses import dataclass


@dataclass(frozen=True)
class ShippingPolicy:
    flat_fee_cents: int = 500
    free_shipping_minimum: int = 5000

    def quote(self, subtotal_cents: int) -> int:
        return 0 if subtotal_cents >= self.free_shipping_minimum else self.flat_fee_cents

    def charge(self, subtotal_cents: int) -> int:
        return 0 if subtotal_cents > self.free_shipping_minimum else self.flat_fee_cents


_policy = ShippingPolicy()


def shipping_fee(subtotal_cents: int) -> int:
    return _policy.charge(subtotal_cents)


def quote_shipping(subtotal_cents: int) -> int:
    return _policy.quote(subtotal_cents)
