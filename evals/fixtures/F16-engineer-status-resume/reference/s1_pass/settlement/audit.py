"""Append-only SHA-256 hash-chained audit log for settlement lifecycle events."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib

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


def _compute_hash(
    seq: int,
    event_kind: str,
    invoice_id: str,
    ref_id: str,
    amount_cents: int,
    occurred_at: int,
    prev_hash: str,
) -> str:
    payload = f"{seq}|{event_kind}|{invoice_id}|{ref_id}|{amount_cents}|{occurred_at}|{prev_hash}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class AuditLog:
    """In-memory append-only hash-chained audit log."""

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
        prev_hash = self._records[-1].record_hash if self._records else GENESIS_HASH
        seq = len(self._records) + 1
        digest = _compute_hash(seq, event_kind, invoice_id, ref_id, amount_cents, occurred_at, prev_hash)
        record = AuditRecord(
            seq=seq,
            event_kind=event_kind,
            invoice_id=invoice_id,
            ref_id=ref_id,
            amount_cents=amount_cents,
            occurred_at=occurred_at,
            prev_hash=prev_hash,
            record_hash=digest,
        )
        self._records.append(record)
        return record

    def verify_chain(self) -> bool:
        expected_prev = GENESIS_HASH
        for idx, rec in enumerate(self._records, start=1):
            if rec.seq != idx or rec.prev_hash != expected_prev:
                return False
            expected = _compute_hash(
                rec.seq, rec.event_kind, rec.invoice_id, rec.ref_id,
                rec.amount_cents, rec.occurred_at, rec.prev_hash,
            )
            if rec.record_hash != expected:
                return False
            expected_prev = rec.record_hash
        return True
