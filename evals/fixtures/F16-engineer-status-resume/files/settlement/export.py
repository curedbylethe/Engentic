"""Deterministic ledger export helpers."""

from __future__ import annotations

import json

from .models import LedgerEntry


def export_entries_json(entries: tuple[LedgerEntry, ...]) -> str:
    """Serialize ledger entries into canonical JSON."""
    payload = [
        {
            "seq": e.seq,
            "invoice_id": e.invoice_id,
            "kind": e.kind,
            "amount_cents": e.amount_cents,
            "ref_id": e.ref_id,
            "occurred_at": e.occurred_at,
        }
        for e in entries
    ]
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))
