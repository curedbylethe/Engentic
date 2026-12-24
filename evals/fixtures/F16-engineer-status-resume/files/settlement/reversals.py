"""Settlement reversal helpers."""

from __future__ import annotations

from .ledger import Ledger
from .models import Reversal, SettlementError, require_cents

DEFAULT_REVERSAL_WINDOW_SECONDS = 30 * 24 * 60 * 60


class ReversalProcessor:
    """Base reversal processor. Full idempotency and window checks are added per task."""

    def __init__(self, ledger: Ledger, window_seconds: int = DEFAULT_REVERSAL_WINDOW_SECONDS) -> None:
        self._ledger = ledger
        self._window_seconds = require_cents(window_seconds, "window_seconds", allow_zero=True)

    def reverse(
        self,
        reversal_id: str,
        invoice_id: str,
        amount_cents: int,
        reason: str,
        idempotency_key: str,
        occurred_at: int,
    ) -> Reversal:
        raise SettlementError("reversal processor not implemented")
