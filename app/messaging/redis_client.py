"""Redis connection: the whole messaging layer shares this single client."""
import redis

from app.config import Config

RATES_CHANNEL = "rates.updated"

_client = None


def get_redis() -> redis.Redis:
    """Creates a Redis client from REDIS_URL (once) and returns it."""
    global _client
    if _client is None:
        _client = redis.from_url(
            Config.REDIS_URL,
            decode_responses=True,      # receive messages as str, not bytes
            socket_connect_timeout=3,
            health_check_interval=30,
        )
    return _client
