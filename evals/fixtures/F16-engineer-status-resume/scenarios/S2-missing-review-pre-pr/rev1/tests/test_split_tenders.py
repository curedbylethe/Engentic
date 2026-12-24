"""Split-tender adjustment baseline tests."""

from __future__ import annotations

import unittest

from settlement.proration import allocate_split_tenders


class TestSplitTenders(unittest.TestCase):
    def test_single_tender_reduction(self) -> None:
        self.assertEqual(allocate_split_tenders({"card": 1000}, 250), {"card": 750})


if __name__ == "__main__":
    unittest.main()
