"""Baseline unit tests for the F14 fixture."""

import unittest

from config.limits import should_retry
from ledger.checkout import checkout_total
from ledger.core import apply_fee
from storage.store import STORE_LABEL


class BaselineTest(unittest.TestCase):
    def test_fee_and_checkout(self) -> None:
        self.assertEqual(apply_fee(10000, 250, minimum_cents=50), 250)
        self.assertEqual(checkout_total(10000, 250), 10250)

    def test_retry_initial_attempt(self) -> None:
        self.assertTrue(should_retry(0))

    def test_store_label_is_string(self) -> None:
        self.assertIsInstance(STORE_LABEL, str)


if __name__ == "__main__":
    unittest.main()
