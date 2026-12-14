"""Health checks for an installation. Each check yields (status, text): ok, warn or fail."""
import os
import re
import stat
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path


def run_checks(install):
    from ..manage import SERVICE, read_env
    from ..security import INSECURE_KEYS

    env = install.env
    if not env.is_file():
        yield "fail", f"No settings file at {env}. Run: sudo granitecms setup"
        return
    try:
        settings = read_env(env)
        env.read_text()
    except PermissionError:
        yield "fail", f"{env} cannot be read by this account. Run this check with sudo."
        return
    mode = stat.S_IMODE(env.stat().st_mode)
    if mode & 0o007:
        yield "fail", f"{env} can be read by every account on this machine. Fix: sudo chmod 640 {env}"
    else:
        yield "ok", f"settings file {env} is private"
    key = settings.get("SECRET_KEY", "")
    if key in INSECURE_KEYS or len(key) < 16:
        yield "fail", "SECRET_KEY is missing, too short or still an example value"
    else:
        yield "ok", "SECRET_KEY is set"

    os.environ.update({"GRANITECMS_ENV": str(env), "GRANITECMS_DATA": str(install.data)})
    for name, value in settings.items():
        os.environ.setdefault(name, value)
    try:
        from .. import create_app
        app = create_app()
    except Exception as exc:  # the point of this command is to report, not to crash
        yield "fail", f"the app cannot start: {exc}"
        return

    with app.app_context():
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from flask_migrate import Migrate  # noqa: F401
        from ..extensions import db
        try:
            with db.engine.connect() as connection:
                current = MigrationContext.configure(connection).get_current_revision()
            yield "ok", f"database reachable ({db.engine.url.get_backend_name()})"
            config = app.extensions["migrate"].migrate.get_config()
            head = ScriptDirectory.from_config(config).get_current_head()
            if current == head:
                yield "ok", "database tables are up to date"
            else:
                yield "fail", "database changes are pending. Run: sudo granitecms upgrade"
        except Exception as exc:
            yield "fail", f"the database cannot be reached: {str(exc).splitlines()[0][:200]}"

        owner = None
        try:
            import pwd
            owner = pwd.getpwuid(install.data.stat().st_uid)
        except (OSError, KeyError):
            pass
        for label, key in (("uploads", "MEDIA_DIR"), ("backups", "BACKUP_DIR"), ("working", "TMP_DIR")):
            folder = Path(app.config[key])
            yield _writable(folder, f"{label} folder {folder}", owner)
        try:
            from .exporter import export_root
            root = export_root()
            if owner is None or os.geteuid() != 0:
                from .exporter import check_export_dir
                problem = check_export_dir(root)
                yield ("warn", f"export folder: {problem}") if problem else ("ok", f"export folder {root} is writable")
            else:
                yield _writable(root, f"export folder {root}", owner, level="warn")
        except Exception as exc:
            yield "warn", f"export folder could not be checked: {exc}"

    if not install.sandbox:
        active = subprocess.run(["systemctl", "is-active", "--quiet", SERVICE]).returncode == 0
        if not install.unit.exists():
            yield "warn", f"no system service is installed ({install.unit})"
        elif not active:
            yield "fail", f"the service is not running. See: sudo journalctl -u {SERVICE} -n 50"
        else:
            yield "ok", "service is running"
        bind = settings.get("GRANITE_BIND", "127.0.0.1:8000")
        if active:
            yield from _http(bind)
        if not bind.startswith(("127.", "localhost", "[::1]", "unix:")):
            yield "warn", f"the app listens on {bind}, reachable without a proxy. Use 127.0.0.1 behind Apache or nginx."
        yield from _apache(bind)


def _writable(folder, label, owner, level="fail"):
    if not folder.is_dir():
        return level, f"{label} does not exist"
    if owner is not None and os.geteuid() == 0:
        info = folder.stat()
        can = ((info.st_uid == owner.pw_uid and info.st_mode & 0o300 == 0o300)
               or (info.st_gid in os.getgrouplist(owner.pw_name, owner.pw_gid) and info.st_mode & 0o030 == 0o030)
               or info.st_mode & 0o003 == 0o003)
        who = f"the service account “{owner.pw_name}”"
    else:
        can, who = os.access(folder, os.W_OK | os.X_OK), "this account"
    if can:
        return "ok", f"{label} is writable"
    return level, f"{label} is not writable by {who}"


def _http(bind):
    host = bind.replace("0.0.0.0", "127.0.0.1")
    error = None
    for attempt in range(10):  # a service that was just restarted needs a moment to listen
        try:
            with urllib.request.urlopen(f"http://{host}/login", timeout=8) as response:
                if response.headers.get("X-Content-Type-Options") == "nosniff":
                    yield "ok", f"the app answers on http://{host}/ with its security headers"
                else:
                    yield "warn", (f"the app answers on http://{host}/ but without security headers "
                                   "(old version still running?)")
                return
        except (urllib.error.URLError, OSError) as exc:
            error = exc
            time.sleep(1.5)
    yield "fail", f"the app does not answer on http://{host}/ ({error})"


def _apache(bind):
    """The usual proxy mistake: an HTTPS site that tells the app the request was plain HTTP."""
    sites = Path("/etc/apache2/sites-enabled")
    if not sites.is_dir():
        return
    for conf in sorted(sites.glob("*.conf")):
        try:
            text = conf.read_text()
        except OSError:
            continue
        for block in re.findall(r"<VirtualHost[^>]*:443>.*?</VirtualHost>", text, re.S | re.I):
            live = "\n".join(line for line in block.splitlines() if not line.strip().startswith("#"))
            if bind not in live:
                continue
            match = re.search(r"X-Forwarded-Proto\s+\"?([^\s\"]+)", live)
            if match is None:
                yield "fail", (f"{conf}: the HTTPS site does not send X-Forwarded-Proto, so sign-in cookies are "
                               "not marked Secure. Add: RequestHeader set X-Forwarded-Proto \"https\"")
            elif match.group(1).lower() == "http":
                yield "fail", f"{conf}: the HTTPS site sends X-Forwarded-Proto \"http\"; it must say \"https\""
            else:
                yield "ok", f"{conf.name}: HTTPS proxy reports the protocol correctly"
            if not re.search(r"^\s*Require\s+ip\b", live, re.M | re.I):
                yield "warn", f"{conf.name}: the admin is open to every address (no “Require ip” rule)"
