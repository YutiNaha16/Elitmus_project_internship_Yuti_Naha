"""Configuration from environment variables.

Local:    nothing required (SQLite file + dev secret).
Vercel:   DATABASE_URL (Neon) and SECRET_KEY are required.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        if os.environ.get("VERCEL"):
            # Vercel's filesystem is read-only except /tmp, and /tmp is not shared
            # between instances. Fine for a smoke test, not for real use.
            return "sqlite:////tmp/covalent.db"
        return f"sqlite:///{BASE_DIR / 'covalent.db'}"
    # Neon/Heroku style URLs -> SQLAlchemy + psycopg3 driver
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    IS_PRODUCTION = bool(os.environ.get("VERCEL")) or os.environ.get("FLASK_ENV") == "production"

    # Serverless: don't hold connections between invocations (Neon pooler does pooling).
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    SESSION_COOKIE_NAME = "cv_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 14  # 14 days

    MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB requests

    # Product rules (from the requirements doc)
    DAILY_PICKS_FREE = 7
    DAILY_PICKS_PLUS = 10
    MATCH_EXPIRY_DAYS = 7
    PHOTO_UNLOCK_MESSAGES = 5
    INTENT_CHANGE_DAYS = 14
    ALLOWED_BATCHES = (2020, 2021, 2022, 2023)

    # Demo helpers
    SEED_DEMO = os.environ.get("SEED_DEMO", "1") == "1"
    RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID")  # optional; sandbox checkout used otherwise

    @classmethod
    def validate(cls):
        if cls.IS_PRODUCTION and cls.SECRET_KEY.startswith("dev-only"):
            raise RuntimeError("Set SECRET_KEY in your Vercel project environment variables.")


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SEED_DEMO = False
    IS_PRODUCTION = False
    SESSION_COOKIE_SECURE = False
