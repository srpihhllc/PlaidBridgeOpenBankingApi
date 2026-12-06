import logging

import time



from app.utils import redis_utils



logger = logging.getLogger(__name__)

BLACKLIST_PREFIX = "jwt:revoked:"





def revoke_jti(jti: str, exp: int) -> bool:

    ttl = int(exp) - int(time.time())

    if ttl <= 0:

        return True

    client = redis_utils.get_redis_client()

    if client is None:

        logger.error("Redis unavailable; refresh token revocation abandoned.")

        return False

    try:

        client.set(f"{BLACKLIST_PREFIX}{jti}", "1", ex=ttl)

        return True

    except Exception:

        logger.exception("Token revocation write failed")

        return False





def is_revoked(jti: str | None) -> bool:

    if not jti:

        return True

    client = redis_utils.get_redis_client()

    if client is None:

        logger.error("Revocation store unavailable; denying refresh token.")

        return True

    try:

        return client.get(f"{BLACKLIST_PREFIX}{jti}") is not None

    except Exception:

        logger.exception("Token revocation check failed; denying refresh token.")

        return True





def is_revoked_best_effort(jti: str | None) -> bool:

    if not jti:

        return True

    client = redis_utils.get_redis_client()

    if client is None:

        return False

    try:

        return client.get(f"{BLACKLIST_PREFIX}{jti}") is not None

    except Exception:

        logger.warning("Best-effort Redis revocation lookup failed; falling back to DB.")

        return False

