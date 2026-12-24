"""Public facade for ledgerflow invoice settlement operations."""

from __future__ import annotations

from .audit import AuditLog
from .ledger import Ledger
from .models import CreditMemo, Invoice, Reversal, TenderSplit, WebhookAttempt
from .proration import allocate_credit_memo
from .reversals import DEFAULT_REVERSAL_WINDOW_SECONDS, ReversalProcessor
from .webhooks import schedule_webhook_retry


class SettlementService:
    """Coordinates settlements, credit memos, reversals, audit log, and webhook retries."""

    def __init__(self, reversal_window_seconds: int = DEFAULT_REVERSAL_WINDOW_SECONDS) -> None:
        self.ledger = Ledger()
        self.audit = AuditLog()
        self.reversals = ReversalProcessor(self.ledger, window_seconds=reversal_window_seconds)

    def settle_invoice(self, invoice: Invoice, tenders: list[TenderSplit]) -> int:
        tender_map: dict[str, int] = {}
        for split in tenders:
            tender_map[split.tender_id] = tender_map.get(split.tender_id, 0) + split.amount_cents
        self.ledger.record_settlement(invoice, tender_map)
        self.audit.append("settlement", invoice.invoice_id, invoice.invoice_id, invoice.total_cents, invoice.settled_at)
        return self.ledger.balance_cents(invoice.invoice_id)

    def issue_credit_memo(
        self,
        credit_id: str,
        invoice_id: str,
        subtotal_credit_cents: int,
        tax_credit_cents: int,
        occurred_at: int,
    ) -> CreditMemo:
        invoice = self.ledger.get_invoice(invoice_id)
        tenders = self.ledger.get_tenders(invoice_id)
        line_alloc, tender_alloc = allocate_credit_memo(
            invoice, subtotal_credit_cents, tax_credit_cents, tenders
        )
        total = subtotal_credit_cents + tax_credit_cents
        self.ledger.record_credit(invoice_id, credit_id, total, occurred_at)
        self.audit.append("credit", invoice_id, credit_id, -total, occurred_at)
        return CreditMemo(
            credit_id=credit_id,
            invoice_id=invoice_id,
            total_cents=total,
            line_allocations=line_alloc,
            tender_allocations=tender_alloc,
        )

    def reverse_settlement(
        self,
        reversal_id: str,
        invoice_id: str,
        amount_cents: int,
        reason: str,
        idempotency_key: str,
        occurred_at: int,
    ) -> Reversal:
        before = len(self.ledger.entries)
        reversal = self.reversals.reverse(
            reversal_id=reversal_id,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            reason=reason,
            idempotency_key=idempotency_key,
            occurred_at=occurred_at,
        )
        if len(self.ledger.entries) > before:
            self.audit.append("reversal", invoice_id, reversal.reversal_id, -amount_cents, occurred_at)
        return reversal

    def verify_audit_chain(self) -> bool:
        return self.audit.verify_chain()

    def schedule_retry(
        self,
        attempt: int,
        *,
        base_delay_seconds: int = 5,
        max_delay_seconds: int = 300,
        retry_after: str | None = None,
        now_epoch: int = 0,
    ) -> WebhookAttempt:
        return schedule_webhook_retry(
            attempt,
            base_delay_seconds=base_delay_seconds,
            max_delay_seconds=max_delay_seconds,
            retry_after=retry_after,
            now_epoch=now_epoch,
        )

    def invoice_balance(self, invoice_id: str) -> int:
        return self.ledger.balance_cents(invoice_id)
