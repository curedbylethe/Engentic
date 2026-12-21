"""Retry limit configuration."""

MAX_RETRIES = 3


def should_retry(attempt: int) -> bool:
    """Return True when another retry attempt is allowed."""
    return attempt <= MAX_RETRIES
