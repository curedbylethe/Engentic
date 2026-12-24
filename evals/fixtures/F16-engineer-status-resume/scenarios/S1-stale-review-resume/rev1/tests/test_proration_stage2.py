"""Stage 02 credit proration baseline tests."""

from __future__ import annotations

import unittest

from settlement import Invoice, LineItem, SettlementService, TenderSplit


class TestProrationStage2(unittest.TestCase):
    def test_even_two_line_credit(self) -> None:
        svc = SettlementService()
        inv = Invoice(
            "inv-20",
            (LineItem("a", 1000, 100), LineItem("b", 1000, 100)),
            settled_at=1_700_000_000,
        )
        svc.settle_invoice(inv, [TenderSplit("card", 2200)])
        memo = svc.issue_credit_memo("cr-20", "inv-20", 1000, 100, occurred_at=1_700_000_010)
        self.assertEqual(memo.line_allocations, {"a": (500, 50), "b": (500, 50)})
        self.assertEqual(memo.tender_allocations, {"card": 1100})


if __name__ == "__main__":
    unittest.main()
