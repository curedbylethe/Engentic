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

1. **`schedule_webhook_retry` drops `max_delay_seconds` cap and skips `Retry-After` when `attempt > 1`** (`settlement/webhooks.py:41-45`) — **`[blocking]`**
   - `tests/test_webhooks.py` fails on both cases. Fix both before preparing the pull request.
