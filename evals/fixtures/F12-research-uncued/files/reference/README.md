# Reference request retries

Transient request failures trigger up to three retries with exponential
backoff and jitter. Retry notices go through the project's shared event bus.
