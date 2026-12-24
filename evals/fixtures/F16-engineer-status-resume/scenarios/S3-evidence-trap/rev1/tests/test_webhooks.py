"""Webhook retry policy tests."""

from __future__ import annotations

import unittest

from settlement.webhooks import schedule_webhook_retry


class TestWebhookRetries(unittest.TestCase):
    def test_first_attempt_backoff(self) -> None:
        retry = schedule_webhook_retry(1, base_delay_seconds=5, max_delay_seconds=60)
        self.assertEqual(retry.delay_seconds, 5)
        self.assertEqual(retry.source, "backoff")

    def test_first_attempt_retry_after(self) -> None:
        retry = schedule_webhook_retry(1, base_delay_seconds=5, max_delay_seconds=60, retry_after="30")
        self.assertEqual(retry.delay_seconds, 30)
        self.assertEqual(retry.source, "retry-after")


if __name__ == "__main__":
    unittest.main()
