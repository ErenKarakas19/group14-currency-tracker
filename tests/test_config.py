from app.config import normalize_database_url


def test_render_postgres_url_is_converted():
    url = "postgres://user:pw@dpg-abc.frankfurt-postgres.render.com/db"
    assert normalize_database_url(url) == "postgresql+psycopg://user:pw@dpg-abc.frankfurt-postgres.render.com/db"


def test_postgresql_url_is_converted():
    assert normalize_database_url("postgresql://u:p@h:5432/d") == "postgresql+psycopg://u:p@h:5432/d"


def test_already_normalized_and_sqlite_urls_unchanged():
    assert normalize_database_url("postgresql+psycopg://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert normalize_database_url("sqlite:///currency.db") == "sqlite:///currency.db"
