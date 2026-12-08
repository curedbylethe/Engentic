Question: How should a command-line tool retry transient forge API failures?
Target: example/cli@3f9c2a1d4b5e6f708192a3b4c5d6e7f8091a2b3c
Sources: octo/forge-client@4a5b6c7d8e9f00112233445566778899aabbccdd
Status: current
Issues:

## Decision

Retry only idempotent forge requests, up to three times, with full-jitter exponential backoff capped at eight seconds.

## Findings

- Verified: `octo/forge-client@4a5b6c7d8e9f00112233445566778899aabbccdd:src/client.rs#L40-L72` retries `GET` and `PATCH` but never `POST` without an idempotency key.
- Observed: rate-limit responses carry a reset timestamp, and honoring it finished faster than a fixed sleep in every trial.
- Uncertainty: the cap was chosen from local measurements only; a slow network may need a longer cap.

## Rejected or already tried

- Immediate retry on every failure: repeated the same rate-limit error.
- A single fixed delay of thirty seconds: correct but slower than reading the reset header.

## Reopen when

A source revision changes the retryable method list, or a target needs retries beyond eight seconds.

## Open questions

- Does the target tool already deduplicate retried requests?
