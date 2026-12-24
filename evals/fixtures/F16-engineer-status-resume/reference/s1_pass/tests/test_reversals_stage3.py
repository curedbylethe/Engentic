"""Stage 03 reversal idempotency and audit chain tests."""

from __future__ import annotations

import unittest

from settlement import IdempotencyConflictError, Invoice, LineItem, SettlementError, SettlementService, TenderSplit


class TestReversalsStage3(unittest.TestCase):
    def _settled(self) -> SettlementService:
        svc = SettlementService(reversal_window_seconds=600)
        svc.settle_invoice(Invoice("inv-r", (LineItem("l1", 1000, 0),), settled_at=1000), [TenderSplit("card", 1000)])
        return svc

    def test_idempotent_replay_and_audit_chain(self) -> None:
        svc = self._settled()
        r1 = svc.reverse_settlement("rv-1", "inv-r", 300, "dup", "k1", 1100)
        r2 = svc.reverse_settlement("rv-2", "inv-r", 300, "dup", "k1", 1120)
        self.assertEqual(r1, r2)
        self.assertEqual(svc.invoice_balance("inv-r"), 700)
        self.assertEqual(len([r for r in svc.audit.records if r.event_kind == "reversal"]), 1)
        self.assertTrue(svc.verify_audit_chain())

    def test_idempotency_conflict_rejected(self) -> None:
        svc = self._settled()
        svc.reverse_settlement("rv-1", "inv-r", 300, "dup", "k1", 1100)
        with self.assertRaises(IdempotencyConflictError):
            svc.reverse_settlement("rv-2", "inv-r", 200, "dup", "k1", 1120)

    def test_window_and_balance_caps(self) -> None:
        svc = self._settled()
        svc.issue_credit_memo("cr-1", "inv-r", 400, 0, 1050)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-over", "inv-r", 601, "over", "k-over", 1100)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-late", "inv-r", 100, "late", "k-late", 1601)

    def test_empty_fields_and_bool_amount_rejected(self) -> None:
        svc = self._settled()
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("", "inv-r", 100, "ok", "k1", 1100)
        with self.assertRaises(SettlementError):
            svc.reverse_settlement("rv-b", "inv-r", True, "ok", "k2", 1100)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
