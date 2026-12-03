import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///currency.db")
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
