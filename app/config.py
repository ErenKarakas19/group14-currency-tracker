import os
from dotenv import load_dotenv

load_dotenv()


def normalize_database_url(url):
    """Render/Heroku 'postgres://' veya 'postgresql://' verir; SQLAlchemy + psycopg 3 için
    'postgresql+psycopg://' gerekir. Diğer URL'ler (ör. sqlite) olduğu gibi döner."""
    if not url:
        return url
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Config:
    DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///currency.db"))
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    # Uygulama başlarken tabloları oluştur + boşsa örnek veriyi yükle (testlerde kapatılır)
    INIT_DB = os.getenv("INIT_DB", "true").lower() == "true"
