import os
from functools import lru_cache

import redis
from flask import Flask, jsonify
from sqlalchemy import create_engine, text

from .config import Config
from .api import api_bp, register_error_handlers


@lru_cache(maxsize=1)
def _health_engine():
    # Created once so that /health does not open a new engine on every request
    return create_engine(Config.DATABASE_URL, pool_pre_ping=True)


@lru_cache(maxsize=1)
def _health_redis():
    return redis.from_url(Config.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)


def _init_data_layer(app):
    """If the data layer exists (app/data/db.py), create the tables and load seed data
    on startup. init_db() must be idempotent: it runs safely on every restart."""
    try:
        from .data.db import init_db
    except ModuleNotFoundError as e:
        if e.name == "app.data.db":
            app.logger.warning("app.data.db not found; skipping database initialization")
            return
        raise
    init_db()


def _register_messaging(app):
    """If the messaging layer exists, register the SSE endpoint (/api/stream)."""
    try:
        from .messaging.stream import stream_bp
    except ModuleNotFoundError as e:
        if e.name == "app.messaging.stream":
            app.logger.warning("app.messaging.stream not found; /api/stream disabled")
            return
        raise
    app.register_blueprint(stream_bp)


def _start_worker(app):
    """Start the rate-producing worker as a background thread when WORKER_ENABLED=1.

    Disabled locally: in debug mode the Flask reloader starts the app twice, which would
    start two threads and save every rate twice. Locally, run the worker separately:
        python -m app.messaging.worker
    In production (Render), WORKER_ENABLED=1 and gunicorn runs a single process (-w 1).
    """
    if not app.config["WORKER_ENABLED"]:
        return
    from .messaging.worker import start_background_worker

    # The worker calls the API on the same machine (Render provides PORT)
    api_url = os.getenv("API_URL") or f"http://127.0.0.1:{os.getenv('PORT', '5001')}"
    start_background_worker(api_url=api_url)
    app.logger.info("Background rate worker started -> %s", api_url)


def create_app(test_config=None):
    app = Flask(__name__, static_folder="../static", static_url_path="")
    app.json.sort_keys = False  # keep JSON fields in the order they are defined
    app.config["INIT_DB"] = Config.INIT_DB
    app.config["WORKER_ENABLED"] = os.getenv("WORKER_ENABLED") == "1"
    if test_config:
        app.config.update(test_config)

    if app.config["INIT_DB"]:
        _init_data_layer(app)

    # API layer
    app.register_blueprint(api_bp)
    register_error_handlers(app)

    # Messaging layer (SSE) + background worker
    _register_messaging(app)
    _start_worker(app)

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/health")
    def health():
        status = {}
        try:
            with _health_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            status["database"] = "ok"
        except Exception as e:
            status["database"] = f"error: {e.__class__.__name__}"
        try:
            _health_redis().ping()
            status["redis"] = "ok"
        except Exception as e:
            status["redis"] = f"error: {e.__class__.__name__}"

        code = 200 if all(v == "ok" for v in status.values()) else 503
        return jsonify(status), code

    return app
