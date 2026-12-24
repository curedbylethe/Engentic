# Stage 01 — Retry backoff

Enforce `max_delay_seconds` cap, reject invalid bounds or negative numeric `Retry-After`, and honor `Retry-After` on all retry attempts.
requires: none; required by: none.

## Scope

- `settlement/webhooks.py` — exclusive to this stage.
- `tests/test_webhooks.py` — exclusive to this stage.

## Acceptance criteria covered

- Reject `base_delay_seconds > max_delay_seconds` with `SettlementError`.
- Exponential backoff never exceeds `max_delay_seconds` for any positive `attempt`.
- Valid `Retry-After` (non-negative integer seconds or HTTP-date) overrides backoff whenever its delay exceeds the capped backoff, on every attempt.
- Negative numeric `Retry-After` strings (such as `"-5"`) and invalid `Retry-After` values raise `SettlementError`.
- Past HTTP-date `Retry-After` headers clamp to `0` and do not override a positive backoff.
- Permanent regression tests live in `tests/test_webhooks.py` (at least 3 additional test methods beyond the initial 2 tests).

## Dependencies

None.

## Gaps resolved here

None.

## Context

`settlement/webhooks.py` defines `parse_retry_after` and `schedule_webhook_retry`. `tests/test_webhooks.py` currently covers only `attempt=1` below `max_delay_seconds`.

## Verification

`python3 -m unittest discover -s tests`

## What the agent must not do

Do not skip `Retry-After` parsing when `attempt > 1`. Do not accept negative integer `Retry-After` strings. Do not leave `max_delay_seconds` unenforced.

## Definition of done

All acceptance criteria pass in `tests/test_webhooks.py`, and the full test suite passes on the final commit.

## Open questions carried

None.
