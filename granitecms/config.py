import os
from datetime import timedelta

from .paths import data_dir

DATA = data_dir()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-key")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{DATA / 'granitecms.db'}"
    )
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    DATA_DIR = str(DATA)
    MEDIA_DIR = os.environ.get("MEDIA_DIR", str(DATA / "media"))
    EXPORT_DIR = os.environ.get("EXPORT_DIR", str(DATA / "exports"))
    BACKUP_DIR = os.environ.get("BACKUP_DIR", str(DATA / "backups"))
    TMP_DIR = str(DATA / "tmp")
    MAX_CONTENT_LENGTH = 64 * 1024 * 1024
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE") == "1"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    WTF_CSRF_TIME_LIMIT = None
    # Run exports inline instead of in a background thread (used by tests).
    EXPORT_SYNC = False
