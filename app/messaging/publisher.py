"""Publisher: broadcasts a newly saved exchange rate to a Redis channel."""
import json
import logging

import redis

from .redis_client import RATES_CHANNEL, get_redis

log = logging.getLogger(__name__)


def publish_rate_update(rate: dict) -> None:
    """Publishes the rate object as JSON to the "rates.updated" channel.

    If Redis is unreachable, the error is logged but no exception is raised:
    the rate is already saved in the database, so the API request should not fail.
    """
    try:
        receivers = get_redis().publish(RATES_CHANNEL, json.dumps(rate, default=str))
        log.info("Published %s/%s=%s to %d subscriber(s)",
                 rate.get("base"), rate.get("target"), rate.get("rate"), receivers)
    except redis.RedisError as e:
        log.error("Redis publish failed (rate saved, but not broadcast): %s", e)
