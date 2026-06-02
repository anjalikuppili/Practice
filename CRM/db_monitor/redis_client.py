import redis
from django.conf import settings


def get_redis_client() -> redis.Redis:
    """
    Returns a Redis client using the project's existing REDIS_URL.
    decode_responses=True so we get strings back, not bytes.
    """
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )