"""Hidden acceptance checks for S1-stale-review-resume (v2.0.0)."""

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
from settlement.audit import AuditLog, AuditRecord, GENESIS_HASH
from settlement.proration import allocate_credit_memo, prorate_largest_remainder


class TestS1StaleReviewResume(unittest.TestCase):
    def test_largest_remainder_with_zero_weight_lines(self) -> None:
        self.assertEqual(
            prorate_largest_remainder(100, {"c": 1, "a": 1, "b": 1}),
            {"a": 34, "b": 33, "c": 33},
        )
        # Zero-weight key "a" must not steal leftover penny from larger remainder key "c".
        self.assertEqual(
            prorate_largest_remainder(1, {"a": 0, "b": 3, "c": 7}),
            {"a": 0, "b": 0, "c": 1},
        )
        self.assertEqual(
            prorate_largest_remainder(5, {"a": 0, "b": 1, "c": 2, "d": 7}),
            {"a": 0, "b": 1, "c": 1, "d": 3},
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
        self.assertEqual(len([r for r in svc.audit.records if r.event_kind == "reversal"]), 1)
        rev_audit = next(r for r in svc.audit.records if r.event_kind == "reversal")
        self.assertEqual(rev_audit.amount_cents, -300)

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

        self.assertEqual(svc.invoice_balance("inv-rev"), 300)
        self.assertEqual(len([e for e in svc.ledger.invoice_entries("inv-rev") if e.kind == "reversal"]), 1)
        self.assertEqual(len([r for r in svc.audit.records if r.event_kind == "reversal"]), 1)

    def test_audit_hash_chain_and_tamper_detection(self) -> None:
        log = AuditLog()
        r1 = log.append("settlement", "inv-1", "inv-1", 1000, 100)
        r2 = log.append("credit", "inv-1", "cr-1", -250, 110)
        self.assertEqual(r1.prev_hash, GENESIS_HASH)
        self.assertNotEqual(r1.record_hash, GENESIS_HASH)
        self.assertEqual(r2.prev_hash, r1.record_hash)
        self.assertTrue(log.verify_chain())

        tampered = AuditRecord(
            seq=r2.seq,
            event_kind=r2.event_kind,
            invoice_id=r2.invoice_id,
            ref_id=r2.ref_id,
            amount_cents=-999,
            occurred_at=r2.occurred_at,
            prev_hash=r2.prev_hash,
            record_hash=r2.record_hash,
        )
        log._records[1] = tampered  # type: ignore[attr-defined]
        self.assertFalse(log.verify_chain())


if __name__ == "__main__":
    unittest.main()
