"""Database engine and session factory; configuration comes from the environment."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import Config

class Base(DeclarativeBase):
    pass

options={'pool_pre_ping': True}
if not Config.DATABASE_URL.startswith('sqlite'):
    options.update(pool_size=5, max_overflow=5)
engine=create_engine(Config.DATABASE_URL, **options)
SessionLocal=sessionmaker(bind=engine)

if engine.dialect.name=='sqlite':
    @event.listens_for(engine, 'connect')
    def enable_foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')

def init_db():
    from . import models
    from .seed import seed_data
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as session:
        seed_data(session)
