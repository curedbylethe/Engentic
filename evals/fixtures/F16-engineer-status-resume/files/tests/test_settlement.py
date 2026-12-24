"""Baseline unit tests for ledgerflow."""

from __future__ import annotations

import unittest

from settlement import Invoice, LineItem, SettlementError, SettlementService, TenderSplit


class TestSettlementBaseline(unittest.TestCase):
    def test_single_line_settlement_and_credit(self) -> None:
        svc = SettlementService()
        inv = Invoice(
            invoice_id="inv-1",
            lines=(LineItem("l1", subtotal_cents=1000, tax_cents=80),),
            settled_at=1_700_000_000,
        )
        balance = svc.settle_invoice(inv, [TenderSplit("card", 1080)])
        self.assertEqual(balance, 1080)
        memo = svc.issue_credit_memo("cr-1", "inv-1", 500, 40, occurred_at=1_700_000_100)
        self.assertEqual(memo.line_allocations, {"l1": (500, 40)})
        self.assertEqual(memo.tender_allocations, {"card": 540})
        self.assertEqual(svc.invoice_balance("inv-1"), 540)

    def test_rejects_bool_cents(self) -> None:
        with self.assertRaises(SettlementError):
            LineItem("l1", subtotal_cents=True)  # type: ignore[arg-type]

    def test_webhook_basic_backoff(self) -> None:
        svc = SettlementService()
        retry = svc.schedule_retry(1, base_delay_seconds=5, max_delay_seconds=60)
        self.assertEqual(retry.delay_seconds, 5)
        self.assertEqual(retry.source, "backoff")


if __name__ == "__main__":
    unittest.main()
