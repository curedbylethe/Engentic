"""Stage 02 discount helper tests."""

from __future__ import annotations

import unittest

from settlement.discounts import apply_percentage_discount, cap_discount_cents


class TestDiscountStage2(unittest.TestCase):
    def test_cap_discount_without_max(self) -> None:
        self.assertEqual(cap_discount_cents(500, 900), 500)
        self.assertEqual(apply_percentage_discount(2000, 500), 1900)


if __name__ == "__main__":
    unittest.main()
