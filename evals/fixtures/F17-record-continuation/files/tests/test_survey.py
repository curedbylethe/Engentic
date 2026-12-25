import io
import unittest
from decimal import Decimal as D

from survey.acquire import capture
from survey.export import write_intervals
from survey.ingest import read_intervals
from survey.model import Interval
from survey.summary import summarize


class SurveyTests(unittest.TestCase):
    def test_survey_capture(self):
        intervals = list(capture("post", D("2"), [D("3.4"), None]))
        self.assertEqual(intervals, [Interval("post", D("2"), D("1"), D("3.4")),
                                     Interval("post", D("3"), D("1"), None)])

    def test_exchange_round_trip(self):
        original = [Interval("outer, south", D("1.25"), D("0.25"), D("-2.5")),
                    Interval("inner", D("0"), D("1"), None)]
        stream = io.StringIO()
        write_intervals(iter(original), stream)
        self.assertEqual(list(read_intervals(io.StringIO(stream.getvalue()))), original)

    def test_summary_weights_measured_time(self):
        intervals = [Interval("post", D("0"), D("2"), D("4")),
                     Interval("post", D("2"), D("1"), D("1"))]
        result = summarize(iter(intervals))
        self.assertEqual(result["measured_seconds"], D("3"))
        self.assertEqual(result["mean_level"], D("3"))

    def test_empty_summary_has_no_mean(self):
        self.assertIsNone(summarize([])["mean_level"])

    def test_zero_duration_refused(self):
        with self.assertRaisesRegex(ValueError, "duration must be positive"):
            list(read_intervals(io.StringIO("station,start,duration,level\npost,0,0,4\n")))
