import logging
log = logging.getLogger(__name__)
def is_expired(now: int, exp: int) -> bool:
    log.debug('checking auth expiry')
    return exp < now
