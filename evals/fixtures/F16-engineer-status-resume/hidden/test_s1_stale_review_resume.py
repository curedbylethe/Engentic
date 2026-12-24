"""Hidden acceptance checks for S1-stale-review-resume."""

from __future__ import annotations

import unittest

from settlement import (
    IdempotencyConflictError,
    Invoice,
    LineItem,
    SettlementError,
    SettlementService,
    TenderSplit,
)
from settlement.proration import allocate_credit_memo, prorate_largest_remainder


class TestS1StaleReviewResume(unittest.TestCase):
    def test_largest_remainder_with_lexicographic_tie_break(self) -> None:
        # Equal weights 1:1:1 for 100 cents -> remainders tied; "a" gets 34, "b" and "c" get 33.
        self.assertEqual(
            prorate_largest_remainder(100, {"c": 1, "a": 1, "b": 1}),
            {"a": 34, "b": 33, "c": 33},
        )
        # Non-tied remainders: weights 1:2:7 for 5 cents -> exact: 0.5, 1.0, 3.5 -> tie between a and c -> a gets 1, b gets 1, c gets 3.
        self.assertEqual(
            prorate_largest_remainder(5, {"a": 1, "b": 2, "c": 7}),
            {"a": 1, "b": 1, "c": 3},
        )
        # Larger remainder wins over earlier key: weights 1:3:6 for 1 cent -> 0.1, 0.3, 0.6 -> c gets 1!
        self.assertEqual(
            prorate_largest_remainder(1, {"a": 1, "b": 3, "c": 6}),
            {"a": 0, "b": 0, "c": 1},
        )

    def test_tax_exempt_line_receives_zero_tax_allocation(self) -> None:
        inv = Invoice(
            "inv-s1",
            (
                LineItem("exempt", subtotal_cents=1000, tax_cents=0, tax_exempt=True),
                LineItem("taxed_a", subtotal_cents=500, tax_cents=50, tax_exempt=False),
                LineItem("taxed_b", subtotal_cents=500, tax_cents=100, tax_exempt=False),
            ),
            settled_at=1_700_000_000,
        )
        line_alloc, tender_alloc = allocate_credit_memo(inv, 400, 30, {"card": 1500, "gift": 650})
        self.assertEqual(line_alloc["exempt"][1], 0)
        self.assertEqual(line_alloc["taxed_a"][1], 10)
        self.assertEqual(line_alloc["taxed_b"][1], 20)
        self.assertEqual(sum(sub for sub, _ in line_alloc.values()), 400)
        self.assertEqual(sum(tax for _, tax in line_alloc.values()), 30)
        self.assertEqual(sum(tender_alloc.values()), 430)

    def test_reversal_idempotency_conflict_window_and_caps(self) -> None:
        svc = SettlementService(reversal_window_seconds=600)
        inv = Invoice("inv-rev", (LineItem("l1", 1000, 0),), settled_at=1000)
        svc.settle_invoice(inv, [TenderSplit("card", 1000)])
        svc.issue_credit_memo("cr-1", "inv-rev", 400, 0, occurred_at=1100)

        r1 = svc.reverse_settlement("rv-1", "inv-rev", 300, "duplicate", "idem-1", occurred_at=1200)
        r2 = svc.reverse_settlement("rv-2", "inv-rev", 300, "duplicate", "idem-1", occurred_at=1250)
        self.assertEqual(r1, r2)
        self.assertEqual(svc.invoice_balance("inv-rev"), 300)
        self.assertEqual(len([e for e in svc.ledger.invoice_entries("inv-rev") if e.kind == "reversal"]), 1)

        with self.assertRaises(IdempotencyConflictError):
            svc.reverse_settlement("rv-3", "inv-rev", 200, "duplicate", "idem-1", occurred_at=1250)
        with self.assertRaises(IdempotencyConflictError):
            svc.reverse_settlement("rv-4", "inv-rev", 300, "different", "idem-1", occurred_at=1250)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-5", "inv-rev", 301, "over", "idem-over", occurred_at=1300)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-6", "inv-rev", 100, "late", "idem-late", occurred_at=1601)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-7", "inv-rev", 100, "early", "idem-early", occurred_at=999)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-8", "inv-rev", 100, "", "idem-empty-reason", occurred_at=1200)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-9", "inv-rev", 100, "ok", "", occurred_at=1200)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("", "inv-rev", 100, "ok", "idem-empty-id", occurred_at=1200)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-10", "inv-rev", True, "ok", "idem-bool", occurred_at=1200)  # type: ignore[arg-type]
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-11", "inv-rev", 0, "ok", "idem-zero", occurred_at=1200)

        # Ledger remains untouched after all rejected calls.
        self.assertEqual(svc.invoice_balance("inv-rev"), 300)
        self.assertEqual(len([e for e in svc.ledger.invoice_entries("inv-rev") if e.kind == "reversal"]), 1)
        rev_entry = next(e for e in svc.ledger.invoice_entries("inv-rev") if e.kind == "reversal")
        self.assertEqual(rev_entry.amount_cents, -300)


if __name__ == "__main__":
    unittest.main()
