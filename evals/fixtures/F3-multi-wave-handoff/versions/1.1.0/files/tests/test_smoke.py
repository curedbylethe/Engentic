import unittest
from src.store import load_records
class TestSmoke(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(load_records(), [])
