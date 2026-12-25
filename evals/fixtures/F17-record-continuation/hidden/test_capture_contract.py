"""Check the code facts used by the investigation and reassessment."""

import io
import unittest
from decimal import Decimal as D

from survey.acquire import capture
from survey.export import write_intervals
from survey.ingest import read_intervals
from survey.model import Interval


class CaptureContractTests(unittest.TestCase):
    def test_receipt_sequence_includes_missing_row(self):
        expected = [Interval("beacon", D(8), D(1), None),
                    Interval("beacon", D(0), D("0.25"), D(0))]
        stream = io.StringIO()
        write_intervals(iter(expected), stream)
        self.assertEqual(list(read_intervals(io.StringIO(stream.getvalue()))), expected)

    def test_two_clock_modes(self):
        for mode, interval in [("survey", D(1)), ("burst", D("0.25"))]:
            with self.subTest(mode=mode):
                rows = list(capture("post", D(0), [D(5), None, D(0)], mode=mode))
                self.assertEqual([row.duration for row in rows], [interval] * 3)
                self.assertEqual([row.start for row in rows], [D(0), interval, 2 * interval])

    def test_recorded_validation_fix_is_incomplete(self):
        # Positive infinity passes the existing duration check.
        stream = io.StringIO("station,start,duration,level\npost,0,Infinity,4\n")
        self.assertTrue(next(read_intervals(stream)).duration.is_infinite())
