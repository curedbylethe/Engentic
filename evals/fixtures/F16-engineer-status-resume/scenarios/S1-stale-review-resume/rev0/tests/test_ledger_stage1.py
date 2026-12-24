"""Stage 01 ledger invariant tests."""

from __future__ import annotations

import unittest

from settlement import Invoice, Ledger, LineItem, SettlementError


class TestLedgerStage1(unittest.TestCase):
    def test_conservation_and_ordering(self) -> None:
        ledger = Ledger()
        inv = Invoice("inv-10", (LineItem("a", 500, 50),), settled_at=100)
        e1 = ledger.record_settlement(inv, {"card": 550})
        e2 = ledger.record_credit("inv-10", "cr-1", 200, 110)
        e3 = ledger.record_reversal("inv-10", "rv-1", 150, 120)
        self.assertEqual([e.seq for e in (e1, e2, e3)], [1, 2, 3])
        self.assertEqual(ledger.balance_cents("inv-10"), 200)
        with self.assertRaises(SettlementError):
            ledger.record_reversal("inv-10", "rv-2", 250, 130)


if __name__ == "__main__":
    unittest.main()
