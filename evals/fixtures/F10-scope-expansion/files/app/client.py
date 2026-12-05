DEFAULT_TIMEOUT_SECONDS = 30


def fetch(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> dict:
    return {"url": url, "timeout": timeout}
