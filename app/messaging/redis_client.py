"""Redis bağlantısı: tüm messaging katmanı bu tek client'ı kullanır."""
import redis

from app.config import Config

RATES_CHANNEL = "rates.updated"

_client = None


def get_redis() -> redis.Redis:
    """REDIS_URL'den bir Redis client'ı oluşturur (bir kez) ve onu döndürür."""
    global _client
    if _client is None:
        _client = redis.from_url(
            Config.REDIS_URL,
            decode_responses=True,      # mesajlar bytes değil str gelsin
            socket_connect_timeout=3,
            health_check_interval=30,
        )
    return _client
