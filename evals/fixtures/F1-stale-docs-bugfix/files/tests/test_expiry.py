import unittest
from app.auth import is_expired
class TestExpiry(unittest.TestCase):
    def test_past(self):
        self.assertTrue(is_expired(10, 5))
