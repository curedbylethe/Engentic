"""Baseline unit tests for ledgerflow."""

from __future__ import annotations

import json
import unittest

from settlement import Invoice, LineItem, SettlementError, SettlementService, TenderSplit
from settlement.discounts import apply_percentage_discount, cap_discount_cents
from settlement.export import export_entries_json
from settlement.taxes import compute_tax_cents, invoice_tax_total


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
        self.assertEqual(len(svc.audit.records), 2)
        exported = json.loads(export_entries_json(svc.ledger.entries))
        self.assertEqual(len(exported), 2)

    def test_rejects_bool_cents(self) -> None:
        with self.assertRaises(SettlementError):
            LineItem("l1", subtotal_cents=True)  # type: ignore[arg-type]

    def test_tax_and_discount_helpers(self) -> None:
        self.assertEqual(compute_tax_cents(1000, 825), 83)
        self.assertEqual(compute_tax_cents(1000, 825, tax_exempt=True), 0)
        line = LineItem("l1", subtotal_cents=500, tax_cents=40)
        self.assertEqual(invoice_tax_total((line,)), 40)
        self.assertEqual(apply_percentage_discount(1000, 1500), 850)
        self.assertEqual(cap_discount_cents(1000, 500, max_discount_cents=300), 300)

    def test_webhook_basic_backoff(self) -> None:
        svc = SettlementService()
        retry = svc.schedule_retry(1, base_delay_seconds=5, max_delay_seconds=60)
        self.assertEqual(retry.delay_seconds, 5)
        self.assertEqual(retry.source, "backoff")


if __name__ == "__main__":
    unittest.main()
