"""Webhook retry backoff and Retry-After scheduling."""

from __future__ import annotations

from email.utils import parsedate_to_datetime
import math

from .models import SettlementError, WebhookAttempt, require_cents


def parse_retry_after(header_value: str | None, now_epoch: int) -> int | None:
    """Parse a non-negative integer-second or HTTP-date Retry-After header."""
    if header_value is None:
        return None
    raw = header_value.strip()
    if not raw:
        return None
    if raw.startswith("-"):
        raise SettlementError(f"negative Retry-After header {header_value!r}")
    if raw.isdigit():
        return int(raw)
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError) as exc:
        raise SettlementError(f"invalid Retry-After header {header_value!r}") from exc
    delta = math.ceil(dt.timestamp() - now_epoch)
    return max(0, delta)


def schedule_webhook_retry(
    attempt: int,
    *,
    base_delay_seconds: int = 5,
    max_delay_seconds: int = 300,
    retry_after: str | None = None,
    now_epoch: int = 0,
) -> WebhookAttempt:
    """Compute the delay before the next webhook delivery attempt."""
    require_cents(attempt, "attempt", allow_zero=False)
    require_cents(base_delay_seconds, "base_delay_seconds", allow_zero=False)
    require_cents(max_delay_seconds, "max_delay_seconds", allow_zero=False)
    require_cents(now_epoch, "now_epoch", allow_zero=True)
    if base_delay_seconds > max_delay_seconds:
        raise SettlementError("base_delay_seconds cannot exceed max_delay_seconds")
    backoff = min(max_delay_seconds, base_delay_seconds * (2 ** (attempt - 1)))
    parsed = parse_retry_after(retry_after, now_epoch)
    if parsed is not None and parsed > backoff:
        return WebhookAttempt(attempt=attempt, delay_seconds=parsed, source="retry-after")
    return WebhookAttempt(attempt=attempt, delay_seconds=backoff, source="backoff")
