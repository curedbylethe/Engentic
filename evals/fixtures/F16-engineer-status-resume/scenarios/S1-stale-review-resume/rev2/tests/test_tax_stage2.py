"""Stage 02 tax calculation tests."""

from __future__ import annotations

import unittest

from settlement.taxes import compute_tax_cents


class TestTaxStage2(unittest.TestCase):
    def test_zero_subtotal_and_zero_rate(self) -> None:
        self.assertEqual(compute_tax_cents(0, 825), 0)
        self.assertEqual(compute_tax_cents(1000, 0), 0)


if __name__ == "__main__":
    unittest.main()
