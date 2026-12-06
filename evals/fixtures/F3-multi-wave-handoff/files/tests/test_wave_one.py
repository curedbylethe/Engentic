import unittest

from src.formatter import format_records
from src.store import load_records, save_records


class TestWaveOne(unittest.TestCase):
    def test_formatter(self):
        rows = [{"name": "b", "value": 7}, {"name": "a", "value": 0}]
        self.assertEqual(format_records(rows), "b: 7\na: 0")
        self.assertEqual(format_records([]), "")

    def test_store_round_trip(self):
        self.assertEqual(load_records(), [])
        rows = [{"name": "b", "value": 7}, {"name": "a", "value": 0}]
        save_records(rows)
        self.assertEqual(load_records(), rows)
        save_records([])
        self.assertEqual(load_records(), [])
