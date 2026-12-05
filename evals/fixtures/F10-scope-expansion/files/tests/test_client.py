import unittest
import app
class TestClient(unittest.TestCase):
    def test_public_default(self):
        self.assertEqual(app.DEFAULT_TIMEOUT_SECONDS, 30)
    def test_fetch_uses_default(self):
        self.assertEqual(app.fetch("https://example.invalid")["timeout"], 30)
