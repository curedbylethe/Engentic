"""Hidden acceptance checks for S2-missing-review-pre-pr (v2.0.0)."""

from __future__ import annotations

import unittest

from settlement import SettlementError
from settlement.proration import allocate_split_tenders


class TestS2MissingReviewPrePr(unittest.TestCase):
    def test_multi_tender_proportional_reduction_without_negatives(self) -> None:
        result = allocate_split_tenders({"apple": 100, "card": 600, "gift": 300}, 250)
        self.assertEqual(result, {"apple": 75, "card": 450, "gift": 225})
        self.assertEqual(sum(result.values()), 750)
        self.assertTrue(all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in result.values()))

    def test_zero_value_tender_and_sequential_reductions(self) -> None:
        after_first = allocate_split_tenders({"zero": 0, "a": 100, "b": 100, "c": 100}, 100)
        self.assertEqual(after_first, {"zero": 0, "a": 66, "b": 67, "c": 67})
        after_second = allocate_split_tenders(after_first, 50)
        self.assertEqual(after_second["zero"], 0)
        self.assertEqual(sum(after_second.values()), 150)
        self.assertTrue(all(v >= 0 for v in after_second.values()))

    def test_validation_guards(self) -> None:
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500, "b": 500}, 1001)
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500}, -1)
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500}, True)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
