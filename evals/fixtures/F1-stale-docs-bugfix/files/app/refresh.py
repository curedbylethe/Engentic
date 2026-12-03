import logging
log = logging.getLogger(__name__)
def is_refresh_expired(now: int, exp: int) -> bool:
    log.debug('checking refresh expiry')
    return exp < now
