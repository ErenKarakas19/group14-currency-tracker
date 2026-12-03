from flask import Flask, jsonify
from sqlalchemy import create_engine, text
import redis

from .config import Config
from .api import api_bp, register_error_handlers


def create_app():
    app = Flask(__name__, static_folder="../static", static_url_path="")
    app.json.sort_keys = False  # JSON alanları yazdığımız sırada dönsün

    # API katmanı
    app.register_blueprint(api_bp)
    register_error_handlers(app)

    @app.get("/health")
    def health():
        status = {}
        try:
            with create_engine(Config.DATABASE_URL).connect() as conn:
                conn.execute(text("SELECT 1"))
            status["database"] = "ok"
        except Exception as e:
            status["database"] = f"error: {e}"
        try:
            redis.from_url(Config.REDIS_URL).ping()
            status["redis"] = "ok"
        except Exception as e:
            status["redis"] = f"error: {e}"

        code = 200 if all(v == "ok" for v in status.values()) else 503
        return jsonify(status), code

    return app
