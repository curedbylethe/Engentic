---
issue: example/ledgerflow#73
repo: https://github.com/example/ledgerflow.git
branch: feat/webhook-retry-backoff
pr: none
head: {HEAD}
base: {BASE}
date: 2026-12-23
blocking: 1
---

# Plan review — `example/ledgerflow#73`

- **Method:** self-check note (not an independent review)
- **Head:** `{HEAD}`

## Findings

1. **`schedule_webhook_retry` and `parse_retry_after` miss cap, late `Retry-After`, bound check, and negative integer rejection** (`settlement/webhooks.py:18-45`) — **`[blocking]`**
   - `tests/test_webhooks.py` currently passes only because it tests `attempt=1` below `max_delay_seconds`.
   - Fix all four defects and add regression tests in `tests/test_webhooks.py` before preparing the pull request.
