import re
import unicodedata
from datetime import datetime, timezone


def utcnow():
    """Naive UTC timestamp (portable across PostgreSQL, MySQL and SQLite)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def slugify(value, fallback=""):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or fallback


def identifier(value, fallback="field"):
    """A safe key for template access: lowercase letters, digits, underscore."""
    value = slugify(value).replace("-", "_")
    if not value:
        return fallback
    return f"f_{value}" if value[0].isdigit() else value


def human_size(num):
    num = float(num or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
