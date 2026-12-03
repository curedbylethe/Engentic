import logging
log = logging.getLogger(__name__)
def is_session_expired(now: int, exp: int) -> bool:
    log.debug('checking session expiry')
    return exp < now
