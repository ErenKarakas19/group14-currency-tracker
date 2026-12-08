"""Messaging layer tests (no real Redis needed: uses fakeredis)."""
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
    publisher.publish_rate_update(RATE)   # must not raise
    assert "Redis publish failed" in caplog.text


def _read_events(app, url, n, publish_after=0.3, rates=()):
    """Opens the SSE endpoint, publishes rates shortly after, collects n events."""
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
    assert events[1] == ("rate", eur)   # USD/TRY was filtered out


# ---------- worker ----------
from app.messaging import worker


def test_simulate_stays_within_bounds_of_real_rate():
    for _ in range(1000):
        v = worker.simulate(100.0)
        assert 100.0 * (1 - worker.JITTER) <= v <= 100.0 * (1 + worker.JITTER)


def test_start_background_worker_starts_only_one_thread(monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "_thread", None)
    monkeypatch.setattr(worker, "run", lambda *a: (calls.append(a), time.sleep(1)))
    monkeypatch.setenv("API_URL", "http://example.test/")
    monkeypatch.setenv("WORKER_INTERVAL", "30")
    t1 = worker.start_background_worker(startup_delay=0)
    t2 = worker.start_background_worker(startup_delay=0)
    assert t1 is t2 and t1.daemon
    time.sleep(0.2)
    assert calls == [("http://example.test", 30.0, True)]


def test_run_survives_errors_and_stops(monkeypatch):
    posted, failed = [], []
    monkeypatch.setattr(worker, "fetch_real_rates", lambda: {"TRY": 34.5})
    def fake_post(url, t, r):
        if not failed:              # first round raises an error
            failed.append(1)
            raise RuntimeError("boom")
        posted.append((t, r))
    monkeypatch.setattr(worker, "post_rate", fake_post)
    stop = threading.Event()
    th = threading.Thread(target=worker.run, args=("http://x", 0.05, False, stop))
    th.start(); time.sleep(0.2); stop.set(); th.join(1)
    assert not th.is_alive()
    assert failed and posted and all(p == ("TRY", 34.5) for p in posted)


def test_failed_refresh_keeps_last_known_rates(monkeypatch):
    """A failed hourly refresh must not replace real rates with fallback values."""
    results = iter([{"TRY": 51.0}, None])
    monkeypatch.setattr(worker, "fetch_real_rates", lambda: next(results, None))
    monkeypatch.setattr(worker, "REFRESH_SECONDS", 0)   # refresh every round
    posted = []
    stop = threading.Event()
    monkeypatch.setattr(worker, "post_rate", lambda url, t, r: posted.append(r))
    th = threading.Thread(target=worker.run, args=("http://x", 0.05, False, stop))
    th.start(); time.sleep(0.25); stop.set(); th.join(1)
    assert posted and all(r == 51.0 for r in posted)


def test_simulate_moves_in_small_steps_and_stays_in_band():
    """Consecutive simulated values change by at most ~STEP and never leave ±JITTER."""
    real, value = 100.0, None
    for _ in range(2000):
        new = worker.simulate(real, value)
        if value is not None:
            assert abs(new - value) <= real * (worker.STEP + worker.JITTER * worker.REVERT) + 1e-9
        assert real * (1 - worker.JITTER) <= new <= real * (1 + worker.JITTER)
        value = new
