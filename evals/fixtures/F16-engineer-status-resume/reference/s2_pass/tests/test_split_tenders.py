"""Split-tender adjustment regression tests."""

from __future__ import annotations

import unittest

from settlement import SettlementError
from settlement.proration import allocate_split_tenders


class TestSplitTenders(unittest.TestCase):
    def test_single_tender_reduction(self) -> None:
        self.assertEqual(allocate_split_tenders({"card": 1000}, 250), {"card": 750})

    def test_multi_tender_proportional_no_negative(self) -> None:
        res = allocate_split_tenders({"apple": 100, "card": 600, "gift": 300}, 250)
        self.assertEqual(res, {"apple": 75, "card": 450, "gift": 225})

    def test_zero_tender_and_sequential_reductions(self) -> None:
        r1 = allocate_split_tenders({"zero": 0, "a": 100, "b": 100, "c": 100}, 100)
        self.assertEqual(r1, {"zero": 0, "a": 66, "b": 67, "c": 67})
        r2 = allocate_split_tenders(r1, 50)
        self.assertEqual(sum(r2.values()), 150)

    def test_validation_guards(self) -> None:
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500}, 501)
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500}, True)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
