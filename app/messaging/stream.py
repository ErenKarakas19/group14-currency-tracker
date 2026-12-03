"""SSE endpoint: listens to the Redis channel and streams messages to the browser.

GET /api/stream                       -> all rate updates
GET /api/stream?pairs=USD_TRY,EUR_TRY -> only the selected pairs
"""
import json
import time

import redis
from flask import Blueprint, Response, request, stream_with_context

from .redis_client import RATES_CHANNEL, get_redis

stream_bp = Blueprint("stream", __name__)

HEARTBEAT_SECONDS = 15


def _parse_pairs(raw):
    if not raw:
        return None
    return {p.strip().upper() for p in raw.split(",") if p.strip()}


def _sse(event: str, data: str) -> str:
    return f"event: {event}\ndata: {data}\n\n"


@stream_bp.get("/api/stream")
def stream():
    pairs = _parse_pairs(request.args.get("pairs"))

    def events():
        pubsub = get_redis().pubsub(ignore_subscribe_messages=True)
        try:
            pubsub.subscribe(RATES_CHANNEL)
        except redis.RedisError:
            yield _sse("error", json.dumps({"message": "Live updates unavailable"}))
            return

        yield _sse("ready", json.dumps({"channel": RATES_CHANNEL}))
        last_beat = time.monotonic()
        try:
            while True:
                msg = pubsub.get_message(timeout=1.0)
                if msg and msg["type"] == "message":
                    try:
                        rate = json.loads(msg["data"])
                    except ValueError:
                        continue  # skip malformed messages
                    if pairs and f'{rate.get("base")}_{rate.get("target")}' not in pairs:
                        continue
                    yield _sse("rate", json.dumps(rate))
                if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
                    yield ": heartbeat\n\n"   # keeps the connection alive
                    last_beat = time.monotonic()
        except redis.RedisError:
            yield _sse("error", json.dumps({"message": "Lost connection to Redis"}))
        finally:
            pubsub.close()   # unsubscribe when the browser disconnects

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return Response(stream_with_context(events()),
                    mimetype="text/event-stream", headers=headers)
