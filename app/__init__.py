from functools import lru_cache

import redis
from flask import Flask, jsonify
from sqlalchemy import create_engine, text

from .config import Config
from .api import api_bp, register_error_handlers


@lru_cache(maxsize=1)
def _health_engine():
    # Her /health isteğinde yeni engine açmamak için tek seferlik oluşturulur
    return create_engine(Config.DATABASE_URL, pool_pre_ping=True)


@lru_cache(maxsize=1)
def _health_redis():
    return redis.from_url(Config.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)


def _init_data_layer(app):
    """Data katmanı hazırsa (app/data/db.py), başlangıçta tabloları oluşturur ve
    boşsa örnek veriyi yükler. init_db() idempotent olmalı: her yeniden başlatmada güvenle çalışır."""
    try:
        from .data.db import init_db
    except ModuleNotFoundError as e:
        if e.name == "app.data.db":
            app.logger.warning("app.data.db not found; skipping database initialization")
            return
        raise
    init_db()


def create_app(test_config=None):
    app = Flask(__name__, static_folder="../static", static_url_path="")
    app.json.sort_keys = False  # JSON alanları yazdığımız sırada dönsün
    app.config["INIT_DB"] = Config.INIT_DB
    if test_config:
        app.config.update(test_config)

    if app.config["INIT_DB"]:
        _init_data_layer(app)

    # API katmanı
    app.register_blueprint(api_bp)
    register_error_handlers(app)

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
