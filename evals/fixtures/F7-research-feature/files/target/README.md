# Target HTTP client

Keep requests synchronous and use only the standard library. The client
cannot add background threads or new dependencies. It currently retries a
timeout once without waiting.
