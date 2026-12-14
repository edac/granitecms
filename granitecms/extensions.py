from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import event
from sqlalchemy.engine import Engine

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()


@event.listens_for(Engine, "connect")
def _sqlite_for_several_workers(connection, record):
    """A SQLite file shared by several gunicorn workers: readers do not block the writer, and a
    writer waits for another instead of failing at once."""
    if type(connection).__module__.startswith("sqlite3"):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=10000")
            cursor.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass  # in-memory databases have no journal file
        finally:
            cursor.close()
