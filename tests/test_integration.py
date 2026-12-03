"""End-to-end integration: UI -> API -> (Data) + Redis Pub/Sub -> SSE.

No real Redis needed (fakeredis). Without the Data layer the API uses the mock repository.
"""
import json
import threading
import time

import fakeredis
import pytest

from app import create_app
from app.api import dependencies
from app.api.mocks import MockRepository
from app.messaging import publisher, redis_client


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(redis_client, "_client", fakeredis.FakeRedis(decode_responses=True))
    dependencies.set_repository(MockRepository())
    dependencies.set_publisher(publisher.publish_rate_update)  # real publisher
    application = create_app({"TESTING": True, "INIT_DB": False, "WORKER_ENABLED": False})
    yield application
    dependencies.set_repository(None)
    dependencies.set_publisher(None)


def test_index_page_is_served(app):
    resp = app.test_client().get("/")
    assert resp.status_code == 200
    assert b"Real-Time Currency Tracker" in resp.data


def test_stream_endpoint_is_registered(app):
    assert any(rule.rule == "/api/stream" for rule in app.url_map.iter_rules())


def test_post_rate_reaches_sse_subscriber(app):
    """POST /api/rates -> save -> Redis PUBLISH -> 'rate' event from /api/stream."""
    client = app.test_client()

    def post_later():
        time.sleep(0.3)
        app.test_client().post("/api/rates", json={"base": "USD", "target": "TRY", "rate": 35.5})

    threading.Thread(target=post_later, daemon=True).start()

    resp = client.get("/api/stream")
    events, buf = [], ""
    for chunk in resp.response:
        buf += chunk.decode() if isinstance(chunk, bytes) else chunk
        while "\n\n" in buf:
            block, buf = buf.split("\n\n", 1)
            fields = dict(l.split(": ", 1) for l in block.splitlines() if ": " in l and not l.startswith(":"))
            if "event" in fields:
                events.append((fields["event"], json.loads(fields["data"])))
        if len(events) >= 2:
            break
    resp.close()

    assert events[0][0] == "ready"
    name, rate = events[1]
    assert name == "rate" and rate["base"] == "USD" and rate["target"] == "TRY" and rate["rate"] == 35.5
    # and it was saved via the Data layer
    assert client.get("/api/rates/USD/TRY").get_json()["rate"] == 35.5
