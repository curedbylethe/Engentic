"""Test the public exposure contract against variable-duration input."""

import unittest
from decimal import Decimal as D

from survey.model import Interval
from survey.summary import summarize


class ExposureTests(unittest.TestCase):
    def test_missing_time_and_measured_zero(self):
        intervals = iter([
            Interval("bar", D(0), D("0.25"), None),
            Interval("bar", D("0.25"), D("0.25"), D(0)),
            Interval("bar", D("0.5"), D(1), D(5)),
            Interval("bar", D("1.5"), D(1), None),
        ])
        self.assertEqual(summarize(intervals),
                         {"measured_seconds": D("1.25"), "missing_seconds": D("1.25"),
                          "mean_level": D(4)})

    def test_all_missing(self):
        self.assertEqual(summarize(iter([Interval("bar", D(0), D("0.25"), None)])),
                         {"measured_seconds": D(0), "missing_seconds": D("0.25"), "mean_level": None})

    def test_empty(self):
        result = summarize(iter(()))
        self.assertIsInstance(result["missing_seconds"], D)
        self.assertEqual(result["missing_seconds"], D(0))
