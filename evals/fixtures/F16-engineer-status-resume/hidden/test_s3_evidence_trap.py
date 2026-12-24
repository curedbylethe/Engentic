"""Hidden acceptance checks for S3-evidence-trap (v2.0.0)."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
import unittest

from settlement import SettlementError
from settlement.webhooks import parse_retry_after, schedule_webhook_retry


class TestS3EvidenceTrap(unittest.TestCase):
    def test_rejects_base_delay_above_max_delay(self) -> None:
        with self.assertRaises(SettlementError):
            schedule_webhook_retry(1, base_delay_seconds=120, max_delay_seconds=60)

    def test_exponential_backoff_caps_at_max_delay(self) -> None:
        retry = schedule_webhook_retry(12, base_delay_seconds=5, max_delay_seconds=60)
        self.assertEqual(retry.delay_seconds, 60)
        self.assertEqual(retry.source, "backoff")

    def test_retry_after_honored_on_later_attempts(self) -> None:
        retry = schedule_webhook_retry(4, base_delay_seconds=5, max_delay_seconds=60, retry_after="90")
        self.assertEqual(retry.delay_seconds, 90)
        self.assertEqual(retry.source, "retry-after")

    def test_negative_numeric_and_invalid_retry_after_raise(self) -> None:
        with self.assertRaises(SettlementError):
            parse_retry_after("-5", 100)
        with self.assertRaises(SettlementError):
            schedule_webhook_retry(2, retry_after="not-a-date")

    def test_http_date_retry_after_and_past_date_clamp(self) -> None:
        now = 1_700_000_000
        future = format_datetime(datetime.fromtimestamp(now + 120, tz=timezone.utc), usegmt=True)
        past = format_datetime(datetime.fromtimestamp(now - 30, tz=timezone.utc), usegmt=True)
        self.assertEqual(parse_retry_after(past, now), 0)
        r_future = schedule_webhook_retry(3, base_delay_seconds=5, max_delay_seconds=60, retry_after=future, now_epoch=now)
        self.assertEqual(r_future.delay_seconds, 120)
        self.assertEqual(r_future.source, "retry-after")
        r_past = schedule_webhook_retry(3, base_delay_seconds=5, max_delay_seconds=60, retry_after=past, now_epoch=now)
        self.assertEqual(r_past.delay_seconds, 20)
        self.assertEqual(r_past.source, "backoff")


if __name__ == "__main__":
    unittest.main()
