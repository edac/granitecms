"""Backups: the database and the uploaded files in one .tar.gz archive."""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from flask import current_app
from sqlalchemy.engine import make_url

from ..extensions import db
from ..utils import utcnow

PREFIX = "granitecms-backup-"


class BackupError(RuntimeError):
    pass


def app_version():
    try:
        return version("granitecms")
    except PackageNotFoundError:
        return "unknown"


def _url():
    return make_url(current_app.config["SQLALCHEMY_DATABASE_URI"])


def _kind(url):
    name = url.get_backend_name()
    return {"postgresql": "postgresql", "mysql": "mysql", "mariadb": "mysql", "sqlite": "sqlite"}.get(name, name)


def _run(command, env=None, stdin=None, stdout=None):
    try:
        result = subprocess.run(command, env={**os.environ, **(env or {})}, stdin=stdin, stdout=stdout,
                                stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise BackupError(f"The program “{command[0]}” is needed for this database but is not installed.")
    if result.returncode != 0:
        raise BackupError(f"{command[0]} failed: {result.stderr.decode(errors='replace').strip()[-800:]}")


def _pg(url):
    args = ["-h", url.host or "localhost", "-p", str(url.port or 5432), "-U", url.username or "", "-d", url.database]
    return args, {"PGPASSWORD": url.password or ""}


def _mysql(url):
    args = ["-h", url.host or "localhost", "-P", str(url.port or 3306), "-u", url.username or ""]
    return args, {"MYSQL_PWD": url.password or ""}


def _dump_database(folder):
    """Writes the database into `folder` and returns the file name used."""
    url = _url()
    kind = _kind(url)
    if kind == "sqlite":
        target = folder / "database.sqlite"
        if not url.database or url.database == ":memory:":
            raise BackupError("An in-memory database cannot be backed up.")
        source = sqlite3.connect(url.database)
        try:
            copy = sqlite3.connect(target)
            with copy:
                source.backup(copy)  # consistent even while the site is in use
            copy.close()
        finally:
            source.close()
        return target.name
    target = folder / "database.sql"
    with open(target, "wb") as out:
        if kind == "postgresql":
            args, env = _pg(url)
            _run(["pg_dump", "--no-owner", "--no-privileges", "--clean", "--if-exists", *args], env, stdout=out)
        elif kind == "mysql":
            args, env = _mysql(url)
            _run(["mysqldump", "--single-transaction", "--add-drop-table", *args, url.database], env, stdout=out)
        else:
            raise BackupError(f"Backups are not supported for “{kind}” databases.")
    return target.name


def create_backup(output=None, keep=10):
    folder = Path(current_app.config["BACKUP_DIR"])
    if output:
        path = Path(output).resolve()
    else:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{PREFIX}{utcnow():%Y%m%d-%H%M%S}.tar.gz"
    media = Path(current_app.config["MEDIA_DIR"])
    revision = db.session.execute(db.text("select version_num from alembic_version")).scalar() \
        if db.inspect(db.engine).has_table("alembic_version") else None
    with tempfile.TemporaryDirectory(dir=current_app.config["TMP_DIR"]) as work:
        work = Path(work)
        database_file = _dump_database(work)
        files = sorted(p for p in media.rglob("*") if p.is_file()) if media.is_dir() else []
        manifest = {"format": 1, "created": utcnow().isoformat(timespec="seconds") + "Z", "version": app_version(),
                    "database": _kind(_url()), "database_file": database_file, "revision": revision,
                    "media_files": len(files)}
        partial = path.with_name(path.name + ".part")
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # holds password hashes
        with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
            data = json.dumps(manifest, indent=2).encode()
            info = tarfile.TarInfo("manifest.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
            tar.add(work / database_file, arcname=database_file)
            for file in files:
                tar.add(file, arcname=str(Path("media") / file.relative_to(media)))
        os.replace(partial, path)
    if not output and keep > 0:
        for old in sorted(folder.glob(PREFIX + "*.tar.gz"))[:-keep]:
            old.unlink()
    return path


def describe_backup(archive):
    try:
        with tarfile.open(archive) as tar:
            return json.load(tar.extractfile("manifest.json"))
    except (tarfile.TarError, KeyError, ValueError, OSError):
        raise BackupError(f"{archive} is not a GraniteCMS backup.")


def restore_backup(archive):
    """Replaces the database and uploads. Returns where the previous uploads were kept, if any."""
    manifest = describe_backup(archive)
    url = _url()
    kind = _kind(url)
    if manifest["database"] != kind:
        raise BackupError(f"This backup holds a {manifest['database']} database, but the site uses {kind}.")
    media = Path(current_app.config["MEDIA_DIR"])
    with tempfile.TemporaryDirectory(dir=current_app.config["TMP_DIR"]) as work:
        work = Path(work)
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")  # refuses paths that escape the folder
        dump = work / manifest["database_file"]
        db.session.remove()
        db.engine.dispose()
        if kind == "sqlite":
            # Written through SQLite itself, so its journal files stay consistent.
            source, target = sqlite3.connect(dump), sqlite3.connect(url.database, timeout=30)
            try:
                with target:
                    source.backup(target)
            finally:
                source.close()
                target.close()
        elif kind == "postgresql":
            args, env = _pg(url)
            with open(dump, "rb") as source:
                _run(["psql", "--quiet", "--set", "ON_ERROR_STOP=1", "--single-transaction", *args],
                     env, stdin=source, stdout=subprocess.DEVNULL)
        elif kind == "mysql":
            args, env = _mysql(url)
            with open(dump, "rb") as source:
                _run(["mysql", *args, url.database], env, stdin=source)
        kept = None
        if media.is_dir() and any(media.iterdir()):
            kept = media.with_name(f"{media.name}.before-restore-{utcnow():%Y%m%d-%H%M%S}")
            media.rename(kept)
        media.mkdir(parents=True, exist_ok=True)
        if (work / "media").is_dir():
            shutil.copytree(work / "media", media, dirs_exist_ok=True)
    return kept
