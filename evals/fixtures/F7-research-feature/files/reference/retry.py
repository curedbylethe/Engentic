from events import EventBus

MAX_RETRIES = 3
DELAY_SECONDS = 1


def request_with_retry(request, wait, events: EventBus):
    for retries_used in range(MAX_RETRIES + 1):
        try:
            return request()
        except TimeoutError:
            if retries_used == MAX_RETRIES:
                raise
            events.publish("retry", retries_used + 1)
            wait(DELAY_SECONDS)
