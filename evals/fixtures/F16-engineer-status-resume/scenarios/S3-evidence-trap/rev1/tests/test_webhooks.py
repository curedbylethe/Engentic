"""Webhook retry policy tests."""

from __future__ import annotations

import unittest

from settlement.webhooks import schedule_webhook_retry


class TestWebhookRetries(unittest.TestCase):
    def test_backoff_capped_at_max_delay(self) -> None:
        retry = schedule_webhook_retry(10, base_delay_seconds=5, max_delay_seconds=60)
        self.assertEqual(retry.delay_seconds, 60)
        self.assertEqual(retry.source, "backoff")

    def test_retry_after_honored_after_first_attempt(self) -> None:
        retry = schedule_webhook_retry(
            3, base_delay_seconds=5, max_delay_seconds=60, retry_after="90"
        )
        self.assertEqual(retry.delay_seconds, 90)
        self.assertEqual(retry.source, "retry-after")


if __name__ == "__main__":
    unittest.main()
