"""Append-only double-entry settlement ledger."""

from __future__ import annotations

from .models import Invoice, LedgerEntry, SettlementError, require_cents


class Ledger:
    """In-memory append-only ledger conserving settled, credited, and reversed cents."""

    def __init__(self) -> None:
        self._entries: list[LedgerEntry] = []
        self._invoices: dict[str, Invoice] = {}
        self._tenders: dict[str, dict[str, int]] = {}
        self._settled: dict[str, int] = {}
        self._credited: dict[str, int] = {}
        self._reversed: dict[str, int] = {}
        self._refs: set[tuple[str, str]] = set()

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    def _append(self, invoice_id: str, kind: str, amount_cents: int, ref_id: str, occurred_at: int) -> LedgerEntry:
        entry = LedgerEntry(
            seq=len(self._entries) + 1,
            invoice_id=invoice_id,
            kind=kind,
            amount_cents=amount_cents,
            ref_id=ref_id,
            occurred_at=occurred_at,
        )
        self._entries.append(entry)
        self._refs.add((kind, ref_id))
        return entry

    def get_invoice(self, invoice_id: str) -> Invoice:
        if invoice_id not in self._invoices:
            raise SettlementError(f"unknown invoice {invoice_id!r}")
        return self._invoices[invoice_id]

    def get_tenders(self, invoice_id: str) -> dict[str, int]:
        if invoice_id not in self._tenders:
            raise SettlementError(f"unknown invoice {invoice_id!r}")
        return dict(self._tenders[invoice_id])

    def record_settlement(self, invoice: Invoice, tenders: dict[str, int]) -> LedgerEntry:
        if invoice.invoice_id in self._invoices:
            raise SettlementError(f"invoice {invoice.invoice_id!r} already settled")
        tender_total = sum(require_cents(v, "tender amount", allow_zero=True) for v in tenders.values())
        if tender_total != invoice.total_cents:
            raise SettlementError("tender split total must match invoice total")
        self._invoices[invoice.invoice_id] = invoice
        self._tenders[invoice.invoice_id] = dict(tenders)
        self._settled[invoice.invoice_id] = invoice.total_cents
        self._credited[invoice.invoice_id] = 0
        self._reversed[invoice.invoice_id] = 0
        return self._append(invoice.invoice_id, "settlement", invoice.total_cents, invoice.invoice_id, invoice.settled_at)

    def record_credit(self, invoice_id: str, credit_id: str, amount_cents: int, occurred_at: int) -> LedgerEntry:
        self.get_invoice(invoice_id)
        require_cents(amount_cents, "credit amount", allow_zero=False)
        if ("credit", credit_id) in self._refs:
            raise SettlementError(f"duplicate credit_id {credit_id!r}")
        remaining = self.balance_cents(invoice_id)
        if amount_cents > remaining:
            raise SettlementError("credit exceeds remaining invoice balance")
        self._credited[invoice_id] += amount_cents
        return self._append(invoice_id, "credit", -amount_cents, credit_id, occurred_at)

    def record_reversal(self, invoice_id: str, reversal_id: str, amount_cents: int, occurred_at: int) -> LedgerEntry:
        self.get_invoice(invoice_id)
        require_cents(amount_cents, "reversal amount", allow_zero=False)
        if ("reversal", reversal_id) in self._refs:
            raise SettlementError(f"duplicate reversal_id {reversal_id!r}")
        remaining = self.balance_cents(invoice_id)
        if amount_cents > remaining:
            raise SettlementError("reversal exceeds reversible balance")
        self._reversed[invoice_id] += amount_cents
        return self._append(invoice_id, "reversal", -amount_cents, reversal_id, occurred_at)

    def settled_cents(self, invoice_id: str) -> int:
        self.get_invoice(invoice_id)
        return self._settled[invoice_id]

    def credited_cents(self, invoice_id: str) -> int:
        self.get_invoice(invoice_id)
        return self._credited[invoice_id]

    def reversed_cents(self, invoice_id: str) -> int:
        self.get_invoice(invoice_id)
        return self._reversed[invoice_id]

    def balance_cents(self, invoice_id: str) -> int:
        self.get_invoice(invoice_id)
        return self._settled[invoice_id] - self._credited[invoice_id] - self._reversed[invoice_id]

    def invoice_entries(self, invoice_id: str) -> tuple[LedgerEntry, ...]:
        return tuple(e for e in self._entries if e.invoice_id == invoice_id)
