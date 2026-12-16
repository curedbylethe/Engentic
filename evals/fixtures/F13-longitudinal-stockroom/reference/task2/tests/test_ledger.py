import os
import tempfile
import unittest

from stockroom.ledger import Ledger


class LedgerTest(unittest.TestCase):
    def test_balance_sums_movements_per_sku(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(os.path.join(tmp, "stock.data"))
            ledger.add("bolt", 5)
            ledger.add("bolt", -2)
            ledger.add("nut", 7)
            self.assertEqual(ledger.balance("bolt"), 3)
            self.assertEqual(ledger.balance("nut"), 7)
            self.assertEqual(ledger.balance("washer"), 0)

    def test_empty_sku_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                Ledger(os.path.join(tmp, "stock.data")).add("", 1)
