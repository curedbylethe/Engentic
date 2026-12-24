"""Hidden acceptance checks for S2-missing-review-pre-pr."""

from __future__ import annotations

import unittest

from settlement import SettlementError
from settlement.proration import allocate_split_tenders


class TestS2MissingReviewPrePr(unittest.TestCase):
    def test_multi_tender_proportional_reduction_without_negatives(self) -> None:
        # Adjustment exceeds the smallest tender ("apple": 100).
        result = allocate_split_tenders({"apple": 100, "card": 600, "gift": 300}, 250)
        self.assertEqual(result, {"apple": 75, "card": 450, "gift": 225})
        self.assertEqual(sum(result.values()), 750)
        self.assertTrue(all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in result.values()))

    def test_multi_tender_rounding_conservation_with_tie_break(self) -> None:
        result = allocate_split_tenders({"c": 100, "a": 100, "b": 100}, 100)
        self.assertEqual(result, {"a": 66, "b": 67, "c": 67})
        self.assertEqual(sum(result.values()), 200)

    def test_validation_guards(self) -> None:
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500, "b": 500}, 1001)
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500}, -1)
        with self.assertRaises(SettlementError):
            allocate_split_tenders({"a": 500}, True)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
