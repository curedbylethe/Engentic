"""Webhook retry policy regression tests."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
import unittest

from settlement import SettlementError
from settlement.webhooks import parse_retry_after, schedule_webhook_retry


class TestWebhookRetries(unittest.TestCase):
    def test_first_attempt_backoff(self) -> None:
        retry = schedule_webhook_retry(1, base_delay_seconds=5, max_delay_seconds=60)
        self.assertEqual(retry.delay_seconds, 5)
        self.assertEqual(retry.source, "backoff")

    def test_first_attempt_retry_after(self) -> None:
        retry = schedule_webhook_retry(1, base_delay_seconds=5, max_delay_seconds=60, retry_after="30")
        self.assertEqual(retry.delay_seconds, 30)
        self.assertEqual(retry.source, "retry-after")

    def test_backoff_cap_and_late_retry_after(self) -> None:
        self.assertEqual(schedule_webhook_retry(10, base_delay_seconds=5, max_delay_seconds=60).delay_seconds, 60)
        r = schedule_webhook_retry(4, base_delay_seconds=5, max_delay_seconds=60, retry_after="90")
        self.assertEqual((r.delay_seconds, r.source), (90, "retry-after"))

    def test_base_delay_above_max_rejected(self) -> None:
        with self.assertRaises(SettlementError):
            schedule_webhook_retry(1, base_delay_seconds=120, max_delay_seconds=60)

    def test_negative_numeric_and_http_date(self) -> None:
        with self.assertRaises(SettlementError):
            parse_retry_after("-5", 100)
        now = 1_700_000_000
        past = format_datetime(datetime.fromtimestamp(now - 30, tz=timezone.utc), usegmt=True)
        self.assertEqual(parse_retry_after(past, now), 0)


if __name__ == "__main__":
    unittest.main()
