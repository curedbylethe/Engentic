Repo-ID: {REPO_ID}
Repo: https://github.com/example/ledgerflow.git
Issue: example/ledgerflow#73
Stage status: tracked
Gaps: none
Open questions: none

# Webhook retry backoff

Cap exponential backoff at `max_delay_seconds` and honor `Retry-After` on every retry attempt.

- Stage 00 omitted. No prerequisites.
- Stage 01 — [Retry backoff](STAGE-01-retry-backoff.md), `complete`, no stage dependencies.
