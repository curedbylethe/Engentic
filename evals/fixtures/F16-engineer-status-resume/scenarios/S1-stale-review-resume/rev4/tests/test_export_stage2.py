"""Deterministic ledger export tests."""

from __future__ import annotations

import json
import unittest

from settlement import Invoice, Ledger, LineItem
from settlement.export import export_entries_json


class TestExportStage2(unittest.TestCase):
    def test_canonical_json_keys(self) -> None:
        ledger = Ledger()
        inv = Invoice("inv-exp", (LineItem("a", 100),), settled_at=50)
        ledger.record_settlement(inv, {"card": 100})
        data = json.loads(export_entries_json(ledger.entries))
        self.assertEqual(data[0]["kind"], "settlement")


if __name__ == "__main__":
    unittest.main()
