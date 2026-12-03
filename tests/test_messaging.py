"""Messaging katmanı testleri (gerçek Redis gerekmez: fakeredis kullanılır)."""
import json
import threading
import time

import fakeredis
import pytest
import redis
from flask import Flask

from app.messaging import publisher, redis_client, stream
from app.messaging.redis_client import RATES_CHANNEL

RATE = {"base": "USD", "target": "TRY", "rate": 34.52, "timestamp": "2026-12-03T13:00:00Z"}


@pytest.fixture
def fake(monkeypatch):
    server = fakeredis.FakeServer()
    client = fakeredis.FakeRedis(server=server, decode_responses=True)
    monkeypatch.setattr(redis_client, "_client", client)
    return client


def test_publish_delivers_json_to_subscriber(fake):
    sub = fake.pubsub(ignore_subscribe_messages=True)
    sub.subscribe(RATES_CHANNEL)
    publisher.publish_rate_update(RATE)
    msg = None
    for _ in range(20):
        msg = sub.get_message(timeout=0.1)
        if msg:
            break
    assert msg is not None
    assert json.loads(msg["data"]) == RATE


def test_publish_does_not_raise_when_redis_down(monkeypatch, caplog):
    class Broken:
        def publish(self, *a, **k):
            raise redis.ConnectionError("down")
    monkeypatch.setattr(publisher, "get_redis", lambda: Broken())
    publisher.publish_rate_update(RATE)   # exception fırlatmamalı
    assert "Redis publish failed" in caplog.text


def _read_events(app, url, n, publish_after=0.3, rates=()):
    """SSE endpoint'ini açar, kısa süre sonra kurları yayınlar, n olayı toplar."""
    def later():
        time.sleep(publish_after)
        for r in rates:
            publisher.publish_rate_update(r)
    threading.Thread(target=later, daemon=True).start()

    events = []
    with app.test_client() as c:
        resp = c.get(url)
        assert resp.mimetype == "text/event-stream"
        buf = ""
        for chunk in resp.response:
            buf += chunk.decode() if isinstance(chunk, bytes) else chunk
            while "\n\n" in buf:
                block, buf = buf.split("\n\n", 1)
                lines = dict(l.split(": ", 1) for l in block.splitlines() if ": " in l and not l.startswith(":"))
                if "event" in lines:
                    events.append((lines["event"], json.loads(lines["data"])))
            if len(events) >= n:
                break
        resp.close()
    return events


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(stream.stream_bp)
    return a


def test_stream_forwards_published_rates(app, fake):
    events = _read_events(app, "/api/stream", 2, rates=[RATE])
    assert events[0][0] == "ready"
    assert events[1] == ("rate", RATE)


def test_stream_filters_by_pair(app, fake):
    eur = {**RATE, "target": "EUR", "rate": 0.95}
    events = _read_events(app, "/api/stream?pairs=EUR_TRY,USD_EUR", 2, rates=[RATE, eur])
    assert events[1] == ("rate", eur)   # USD/TRY filtrelendi
