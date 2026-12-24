"""Idempotent settlement reversal processor."""

from __future__ import annotations

from .ledger import Ledger
from .models import IdempotencyConflictError, Reversal, SettlementError, require_cents

DEFAULT_REVERSAL_WINDOW_SECONDS = 30 * 24 * 60 * 60


class ReversalProcessor:
    """Enforces reversal idempotency, conflict checks, balance caps, and windows."""

    def __init__(self, ledger: Ledger, window_seconds: int = DEFAULT_REVERSAL_WINDOW_SECONDS) -> None:
        self._ledger = ledger
        self._window_seconds = require_cents(window_seconds, "window_seconds", allow_zero=True)
        self._by_key: dict[str, tuple[tuple[str, int, str], Reversal]] = {}

    def reverse(
        self,
        reversal_id: str,
        invoice_id: str,
        amount_cents: int,
        reason: str,
        idempotency_key: str,
        occurred_at: int,
    ) -> Reversal:
        if not reversal_id or not isinstance(reversal_id, str):
            raise SettlementError("reversal_id must be a non-empty string")
        if not reason or not isinstance(reason, str):
            raise SettlementError("reason must be a non-empty string")
        if not idempotency_key or not isinstance(idempotency_key, str):
            raise SettlementError("idempotency_key must be a non-empty string")
        require_cents(amount_cents, "amount_cents", allow_zero=False)
        require_cents(occurred_at, "occurred_at", allow_zero=True)

        payload = (invoice_id, amount_cents, reason)
        existing = self._by_key.get(idempotency_key)
        if existing is not None:
            saved_payload, saved_reversal = existing
            if saved_payload != payload:
                raise IdempotencyConflictError(
                    f"idempotency_key {idempotency_key!r} reused with conflicting parameters"
                )
            return saved_reversal

        invoice = self._ledger.get_invoice(invoice_id)
        if occurred_at < invoice.settled_at or occurred_at > invoice.settled_at + self._window_seconds:
            raise SettlementError("reversal occurred outside the allowed reversal window")

        self._ledger.record_reversal(invoice_id, reversal_id, amount_cents, occurred_at)
        reversal = Reversal(
            reversal_id=reversal_id,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            reason=reason,
            idempotency_key=idempotency_key,
            occurred_at=occurred_at,
        )
        self._by_key[idempotency_key] = (payload, reversal)
        return reversal
