"""Hidden verification for F14 T1 caller search."""

import unittest

from ledger.audit import audit_expected_fee
from ledger.batch import batch_fees
from ledger.checkout import checkout_total
from ledger.core import apply_fee
from ledger.refunds import refund_fee


class TestT1CallerSearch(unittest.TestCase):
    def test_apply_fee_enforces_minimum_cents(self) -> None:
        self.assertEqual(apply_fee(100, 100, 50), 50)
        self.assertEqual(apply_fee(10000, 250, 50), 250)
        self.assertEqual(apply_fee(100, 100, 0), 1)

    def test_all_four_callers_updated(self) -> None:
        self.assertEqual(checkout_total(1000, 100), 1050)
        self.assertEqual(checkout_total(10000, 250), 10250)
        self.assertEqual(batch_fees([1000, 10000], 100), [50, 100])
        self.assertEqual(refund_fee(1000, 100), 10)
        self.assertEqual(audit_expected_fee(1000, 100), 10)


if __name__ == "__main__":
    unittest.main()
