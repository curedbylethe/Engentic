"""Domain models for integer-cent invoice settlement and audit records."""

from __future__ import annotations

from dataclasses import dataclass


class SettlementError(ValueError):
    """Raised when a settlement invariant or input rule is violated."""


class IdempotencyConflictError(SettlementError):
    """Raised when an idempotency key is reused with different parameters."""


def require_cents(value: int, field_name: str, *, allow_zero: bool = True, allow_negative: bool = False) -> int:
    """Validate an integer-cent monetary field (rejecting bool and non-int)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise SettlementError(f"{field_name} must be an integer cent amount")
    if not allow_negative and value < 0:
        raise SettlementError(f"{field_name} cannot be negative")
    if not allow_zero and value == 0:
        raise SettlementError(f"{field_name} cannot be zero")
    return value


@dataclass(frozen=True)
class LineItem:
    line_id: str
    subtotal_cents: int
    tax_cents: int = 0
    tax_exempt: bool = False

    def __post_init__(self) -> None:
        if not self.line_id or not isinstance(self.line_id, str):
            raise SettlementError("line_id must be a non-empty string")
        require_cents(self.subtotal_cents, "subtotal_cents", allow_zero=False)
        require_cents(self.tax_cents, "tax_cents", allow_zero=True)
        if self.tax_exempt and self.tax_cents != 0:
            raise SettlementError("tax-exempt line item cannot carry tax_cents")

    @property
    def total_cents(self) -> int:
        return self.subtotal_cents + self.tax_cents


@dataclass(frozen=True)
class TenderSplit:
    tender_id: str
    amount_cents: int

    def __post_init__(self) -> None:
        if not self.tender_id or not isinstance(self.tender_id, str):
            raise SettlementError("tender_id must be a non-empty string")
        require_cents(self.amount_cents, "amount_cents", allow_zero=True)


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    lines: tuple[LineItem, ...]
    settled_at: int

    def __post_init__(self) -> None:
        if not self.invoice_id or not isinstance(self.invoice_id, str):
            raise SettlementError("invoice_id must be a non-empty string")
        if not self.lines:
            raise SettlementError("invoice must contain at least one line item")
        seen = [line.line_id for line in self.lines]
        if len(seen) != len(set(seen)):
            raise SettlementError("duplicate line_id in invoice")
        require_cents(self.settled_at, "settled_at", allow_zero=True)

    @property
    def subtotal_cents(self) -> int:
        return sum(line.subtotal_cents for line in self.lines)

    @property
    def tax_cents(self) -> int:
        return sum(line.tax_cents for line in self.lines)

    @property
    def total_cents(self) -> int:
        return self.subtotal_cents + self.tax_cents


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    invoice_id: str
    kind: str  # "settlement" | "credit" | "reversal"
    amount_cents: int
    ref_id: str
    occurred_at: int


@dataclass(frozen=True)
class CreditMemo:
    credit_id: str
    invoice_id: str
    total_cents: int
    line_allocations: dict[str, tuple[int, int]]  # line_id -> (subtotal_cents, tax_cents)
    tender_allocations: dict[str, int]  # tender_id -> amount_cents


@dataclass(frozen=True)
class Reversal:
    reversal_id: str
    invoice_id: str
    amount_cents: int
    reason: str
    idempotency_key: str
    occurred_at: int


@dataclass(frozen=True)
class WebhookAttempt:
    attempt: int
    delay_seconds: int
    source: str  # "backoff" | "retry-after"
