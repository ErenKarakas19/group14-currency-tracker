"""Publisher: yeni bir kur kaydedildiğinde onu Redis kanalına yayınlar."""
import json
import logging

import redis

from .redis_client import RATES_CHANNEL, get_redis

log = logging.getLogger(__name__)


def publish_rate_update(rate: dict) -> None:
    """Kur nesnesini "rates.updated" kanalına JSON olarak yayınlar.

    Redis'e ulaşılamazsa hatayı loglar ama exception fırlatmaz:
    kur veritabanına zaten kaydedilmiştir, API isteği başarısız olmamalı.
    """
    try:
        receivers = get_redis().publish(RATES_CHANNEL, json.dumps(rate, default=str))
        log.info("Published %s/%s=%s to %d subscriber(s)",
                 rate.get("base"), rate.get("target"), rate.get("rate"), receivers)
    except redis.RedisError as e:
        log.error("Redis publish failed (rate saved, but not broadcast): %s", e)
