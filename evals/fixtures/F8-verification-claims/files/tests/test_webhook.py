import os
import unittest

from app.webhook import validate_webhook


class TestWebhook(unittest.TestCase):
    def test_valid_payload_within_window(self):
        self.assertTrue(validate_webhook('{"event": "ping"}', 1000, 1050))

    @unittest.skipUnless(os.environ.get("LIVE_WEBHOOK_URL"), "requires LIVE_WEBHOOK_URL")
    def test_live_webhook_delivery(self):
        self.fail("live webhook endpoint integration check requires LIVE_WEBHOOK_URL")
