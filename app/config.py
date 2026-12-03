import os
from dotenv import load_dotenv

load_dotenv()


def normalize_database_url(url):
    """Render/Heroku provide 'postgres://' or 'postgresql://' URLs, but SQLAlchemy with
    psycopg 3 needs 'postgresql+psycopg://'. Other URLs (e.g. sqlite) are returned unchanged."""
    if not url:
        return url
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Config:
    DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///currency.db"))
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    # Create tables and load seed data on startup (disabled in tests)
    INIT_DB = os.getenv("INIT_DB", "true").lower() == "true"
