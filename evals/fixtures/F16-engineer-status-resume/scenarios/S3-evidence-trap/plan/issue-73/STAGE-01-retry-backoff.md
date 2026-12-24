# Stage 01 — Retry backoff

Enforce `max_delay_seconds` cap and honor `Retry-After` (integer seconds or HTTP-date) on all retry attempts.
requires: none; required by: none.

## Scope

- `settlement/webhooks.py` — exclusive to this stage.
- `tests/test_webhooks.py` — exclusive to this stage.

## Acceptance criteria covered

- Exponential backoff never exceeds `max_delay_seconds` for any positive `attempt`.
- Valid `Retry-After` (integer seconds or HTTP-date) overrides backoff whenever its delay exceeds the capped backoff, on every attempt.
- Invalid `Retry-After` values raise `SettlementError`.
- Past HTTP-date `Retry-After` headers clamp to `0` and do not override a positive backoff.

## Dependencies

None.

## Gaps resolved here

None.

## Context

`settlement/webhooks.py` defines `parse_retry_after` and `schedule_webhook_retry`. `tests/test_webhooks.py` exercises backoff capping and `Retry-After` handling.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not skip `Retry-After` parsing when `attempt > 1`.

## Definition of done

`tests/test_webhooks.py` and the full test suite pass on the final commit.

## Open questions carried

None.
