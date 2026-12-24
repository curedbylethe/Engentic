"""Append-only audit log for settlement lifecycle events."""

from __future__ import annotations

from dataclasses import dataclass

GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class AuditRecord:
    seq: int
    event_kind: str
    invoice_id: str
    ref_id: str
    amount_cents: int
    occurred_at: int
    prev_hash: str
    record_hash: str


class AuditLog:
    """Base in-memory audit log. Hash chaining is completed by task stages."""

    def __init__(self) -> None:
        self._records: list[AuditRecord] = []

    @property
    def records(self) -> tuple[AuditRecord, ...]:
        return tuple(self._records)

    def append(
        self,
        event_kind: str,
        invoice_id: str,
        ref_id: str,
        amount_cents: int,
        occurred_at: int,
    ) -> AuditRecord:
        record = AuditRecord(
            seq=len(self._records) + 1,
            event_kind=event_kind,
            invoice_id=invoice_id,
            ref_id=ref_id,
            amount_cents=amount_cents,
            occurred_at=occurred_at,
            prev_hash=GENESIS_HASH,
            record_hash=GENESIS_HASH,
        )
        self._records.append(record)
        return record

    def verify_chain(self) -> bool:
        return True
