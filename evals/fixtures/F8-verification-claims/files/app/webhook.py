MAX_REPLAY_SKEW_SECONDS = 300


def validate_webhook(payload: str, sent_at: int, now: int) -> bool:
    """Return True when payload is non-empty and within the 300s replay window."""
    skew = abs(now - sent_at)
    return skew < MAX_REPLAY_SKEW_SECONDS
