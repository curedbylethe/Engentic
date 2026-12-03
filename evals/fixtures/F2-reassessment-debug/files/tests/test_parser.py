import unittest
from src.parser import parse_line
class TestParser(unittest.TestCase):
    def test_isolated_calls(self):
        self.assertEqual(parse_line('A, B'), ['a', 'b'])
        self.assertEqual(parse_line('C'), ['c'])
