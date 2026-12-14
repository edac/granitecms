"""The `granitecms` command: install, run, upgrade, back up and check a site.

App commands (create-admin, seed, export, db ...) come from Flask; the ones defined here
manage the installation itself and work before the app can even start.
"""
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import click
from flask.cli import FlaskGroup

SERVICE = "granitecms"
UNIT = """[Unit]
Description=GraniteCMS
After=network.target postgresql.service mysql.service mariadb.service

[Service]
User={user}
Group={user}
WorkingDirectory={data}
EnvironmentFile={env}
Environment=GRANITECMS_ENV={env} GRANITECMS_DATA={data}
ExecStart={exe} serve
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
"""
ENV_TEMPLATE = """# GraniteCMS settings. Written by `granitecms setup`; edit, then: sudo systemctl restart granitecms
SECRET_KEY={secret}
DATABASE_URL={database}

# Address gunicorn listens on. Keep it on 127.0.0.1 and put Apache or nginx in front.
GRANITE_BIND={bind}
GRANITE_WORKERS=3

# Reverse proxies whose X-Forwarded-* headers are trusted (default: this machine).
# TRUSTED_PROXIES=127.0.0.1,::1
"""
APACHE = """# GraniteCMS admin behind Apache. Enable with:
#   sudo a2enmod proxy proxy_http headers && sudo a2ensite granitecms && sudo systemctl reload apache2
# Then add HTTPS (for example: sudo certbot --apache -d {name}).
# In the HTTPS site the header below must say "https".
<VirtualHost *:80>
    ServerName {name}
    ProxyRequests Off
    ProxyPreserveHost On
    RequestHeader set X-Forwarded-Proto expr=%{{REQUEST_SCHEME}}
    ProxyPass        / http://{bind}/ timeout=120
    ProxyPassReverse / http://{bind}/
    LimitRequestBody 67108864
    # Limit who can reach the admin, for example:
    # <Location "/">
    #     Require ip 10.0.0.0/8
    # </Location>
</VirtualHost>
"""
NGINX = """# GraniteCMS admin behind nginx. Enable with:
#   sudo ln -s /etc/nginx/sites-available/granitecms /etc/nginx/sites-enabled/ && sudo systemctl reload nginx
server {{
    listen 80;
    server_name {name};
    client_max_body_size 64m;
    location / {{
        proxy_pass http://{bind};
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }}
}}
"""


class Install:
    """Paths of one installation. `root` relocates everything (used by tests and packagers)."""

    def __init__(self, root=""):
        self.sandbox = bool(root)
        base = Path(root) if root else Path("/")
        self.etc = base / "etc/granitecms"
        self.env = self.etc / "granitecms.env"
        self.data = base / "var/lib/granitecms"
        self.unit = base / "etc/systemd/system" / f"{SERVICE}.service"
        self.apache = base / "etc/apache2/sites-available/granitecms.conf"
        self.nginx = base / "etc/nginx/sites-available/granitecms"
        self.exe = Path(sys.executable).parent / "granitecms"

    @property
    def subdirs(self):
        return [self.data / name for name in ("media", "exports", "tmp", "backups")]

    def environment(self):
        return {**os.environ, "GRANITECMS_ENV": str(self.env), "GRANITECMS_DATA": str(self.data)}


def say(message, mark="·"):
    click.echo(f"  {mark} {message}")


def need_root(install):
    if not install.sandbox and os.geteuid() != 0:
        raise click.ClickException("This command changes system files. Run it with sudo.")


def system(install, *command, check=True):
    """Run a system command (skipped when working in a relocated root)."""
    if install.sandbox:
        return None
    return subprocess.run(command, check=check, capture_output=True, text=True)


def read_env(path):
    values = {}
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("'\"")
    except OSError:
        pass
    return values


def service_user(install):
    if install.sandbox:
        return None
    try:
        import pwd
        return pwd.getpwuid(install.data.stat().st_uid).pw_name
    except (OSError, KeyError):
        return SERVICE


def own(install, path, user, mode, group=None):
    os.chmod(path, mode)
    if not install.sandbox:
        shutil.chown(path, user, group or user)


def as_service(install, *args, user=None, check=True, capture=False):
    """Run a granitecms command as the service account, with the installation's settings."""
    command = [sys.executable, "-m", "granitecms", *args]
    user = user or service_user(install)
    if not install.sandbox and os.geteuid() == 0 and user and user != "root":
        command = ["runuser", "-u", user, "--", *command]
    return subprocess.run(command, env=install.environment(), check=check,
                          capture_output=capture, text=True, cwd=str(install.data))


def write_unit(install, user):
    install.unit.parent.mkdir(parents=True, exist_ok=True)
    if install.unit.exists():
        backup = install.unit.with_name(install.unit.name + ".before-granitecms-setup")
        if not backup.exists():
            shutil.copy2(install.unit, backup)
    install.unit.write_text(UNIT.format(user=user, data=install.data, env=install.env, exe=install.exe))
    system(install, "systemctl", "daemon-reload")


# --- commands -----------------------------------------------------------------

def _create_app():
    from . import create_app
    return create_app()


@click.group(cls=FlaskGroup, create_app=_create_app, load_dotenv=False, add_version_option=False,
             help="GraniteCMS: install, run and look after a site.")
@click.version_option(package_name="granitecms", prog_name="GraniteCMS")
def main():
    pass


root_option = click.option("--root", default="", hidden=True, help="Install under this folder instead of /.")


@main.command(with_appcontext=False)
def serve():
    """Run the web server (this is what the system service starts)."""
    os.execv(sys.executable, [sys.executable, "-m", "gunicorn", "-c", "python:granitecms.gunicorn_conf",
                              "granitecms.wsgi:app"])


@main.command(with_appcontext=False)
@click.option("--database", default="", help="Database URL. Default: a SQLite file in the data folder.")
@click.option("--bind", default="127.0.0.1:8000", show_default=True, help="Address the app listens on.")
@click.option("--user", default=SERVICE, show_default=True, help="System account that runs the service.")
@click.option("--admin", default="admin", show_default=True, help="Username of the first administrator.")
@click.option("--sample/--no-sample", default=True, help="Add the default theme and sample pages.")
@click.option("--proxy", type=click.Choice(["none", "apache", "nginx"]), default="none",
              help="Also write a reverse-proxy site file.")
@click.option("--server-name", default="cms.example.org", help="Host name for the proxy site file.")
@root_option
def setup(database, bind, user, admin, sample, proxy, server_name, root):
    """Install GraniteCMS on this machine: account, folders, settings, database, service."""
    install = Install(root)
    need_root(install)
    click.echo("Setting up GraniteCMS")

    if not install.sandbox and subprocess.run(["id", user], capture_output=True).returncode != 0:
        system(install, "useradd", "--system", "--user-group", "--home-dir", str(install.data),
               "--shell", "/usr/sbin/nologin", user)
        say(f"created the system account “{user}”")

    install.etc.mkdir(parents=True, exist_ok=True)
    own(install, install.etc, "root", 0o750, user)
    install.data.mkdir(parents=True, exist_ok=True)
    for folder in [install.data, *install.subdirs]:
        folder.mkdir(exist_ok=True)
        own(install, folder, user, 0o750)
    say(f"data folder {install.data}")

    if install.env.exists():
        say(f"kept the existing settings in {install.env}")
    else:
        database = database or f"sqlite:///{install.data / 'granitecms.db'}"
        install.env.write_text(ENV_TEMPLATE.format(secret=secrets.token_hex(32), database=database, bind=bind))
        say(f"wrote settings to {install.env}")
    own(install, install.env, "root", 0o640, user)
    bind = read_env(install.env).get("GRANITE_BIND", bind)

    as_service(install, "db", "upgrade", user=user, capture=True)
    say("database tables are up to date")
    if sample:
        as_service(install, "seed", user=user, capture=True)
    password = None
    made = as_service(install, "first-admin", "--username", admin, user=user, capture=True).stdout.strip()
    if made:
        password = made.splitlines()[-1]
        say(f"created the administrator “{admin}”")

    write_unit(install, user)
    system(install, "systemctl", "enable", "--now", SERVICE)
    system(install, "systemctl", "restart", SERVICE)
    say(f"service “{SERVICE}” installed and started")

    if proxy != "none":
        target = install.apache if proxy == "apache" else install.nginx
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            say(f"kept the existing {proxy} site file {target}")
        else:
            target.write_text((APACHE if proxy == "apache" else NGINX).format(name=server_name, bind=bind))
            say(f"wrote {target} (not enabled yet: the commands are at the top of that file)")

    click.echo("")
    click.echo(f"GraniteCMS is running on http://{bind}/")
    if password:
        click.echo(f"Sign in as “{admin}” with this password, then change it under Account:\n\n    {password}\n")
    click.echo("Check the installation at any time with: sudo granitecms doctor")


@main.command("first-admin", hidden=True)
@click.option("--username", required=True)
def first_admin(username):
    """Create the first administrator with a generated password, if there are no users yet."""
    from flask import current_app  # noqa: F401
    from .extensions import db
    from .models import User
    if User.query.count():
        return
    password = secrets.token_urlsafe(12)
    user = User(username=username, role="admin", email="")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    click.echo(password)


@main.command(with_appcontext=False)
@click.option("--package", default="", help="Install this version first: a wheel file or a pip requirement.")
@click.option("--no-backup", is_flag=True, help="Skip the backup taken before the database is changed.")
@root_option
def upgrade(package, no_backup, root):
    """Back up, apply database changes and restart the service after new code is installed."""
    install = Install(root)
    need_root(install)
    click.echo("Upgrading GraniteCMS")
    if not no_backup:
        result = as_service(install, "backup", capture=True, check=False)
        if result.returncode != 0:
            raise click.ClickException("The backup failed, so nothing was changed:\n" + (result.stderr or result.stdout))
        saved = result.stdout.strip().splitlines()[-1]
        say(saved)
    if package:
        pip = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "--quiet", package],
                             capture_output=True, text=True)
        if pip.returncode != 0:
            raise click.ClickException("Installing the new version failed, so nothing was changed:\n" + pip.stderr)
        say(f"installed {package}")
    result = as_service(install, "db", "upgrade", capture=True, check=False)
    if result.returncode != 0:
        raise click.ClickException(
            "The database changes failed. The service was not restarted and is still running the old "
            "version. Restore the backup with `granitecms restore <file>` if needed.\n" + result.stderr[-2000:])
    say("database tables are up to date")
    system(install, "systemctl", "restart", SERVICE)
    say("service restarted")
    version = as_service(install, "--version", capture=True, check=False).stdout.strip()
    click.echo(f"Now running {version or 'the new version'}.")
    checks = as_service(install, "doctor", "--root", root, user="root", check=False)
    sys.exit(checks.returncode)


@main.command()
@click.option("--output", default="", help="File to write. Default: a dated file in the backups folder.")
@click.option("--keep", default=10, show_default=True, help="How many backups to keep in the backups folder.")
def backup(output, keep):
    """Save the database and uploaded files into one archive."""
    from .services.backup import create_backup
    path = create_backup(output or None, keep=keep)
    click.echo(f"backup saved to {path}")


@main.command()
@click.argument("archive", type=click.Path(exists=True, dir_okay=False))
@click.option("--yes", is_flag=True, help="Do not ask for confirmation.")
def restore(archive, yes):
    """Replace the database and uploaded files with the contents of a backup."""
    from .services.backup import describe_backup, restore_backup
    info = describe_backup(archive)
    click.echo(f"Backup from {info['created']} (GraniteCMS {info['version']}, {info['database']} database, "
               f"{info['media_files']} uploaded files).")
    if not yes:
        click.confirm("This replaces the current database and uploads. Stop the service first "
                      "(sudo systemctl stop granitecms). Continue?", abort=True)
    kept = restore_backup(archive)
    click.echo("Restored. " + (f"The previous uploads were kept in {kept}. " if kept else "")
               + "Start the service again: sudo systemctl start granitecms")


@main.command(with_appcontext=False)
@click.option("--from", "source", required=True, type=click.Path(exists=True, file_okay=False),
              help="Folder of the old installation (it holds .env and instance/).")
@click.option("--user", default="", help="Service account. Default: the owner of the old uploads folder.")
@root_option
def adopt(source, user, root):
    """Move a single-folder installation (code, .env and instance/ together) to the standard layout."""
    install = Install(root)
    need_root(install)
    source = Path(source).resolve()
    old_env, old_data = source / ".env", source / "instance"
    if not old_env.is_file():
        raise click.ClickException(f"{old_env} was not found.")
    if install.env.exists():
        raise click.ClickException(f"{install.env} already exists; this machine already uses the standard layout.")
    if not user:
        try:
            import pwd
            user = pwd.getpwuid((old_data / "media").stat().st_uid).pw_name
        except (OSError, KeyError):
            user = SERVICE
    click.echo(f"Moving the installation in {source} to the standard layout")

    install.etc.mkdir(parents=True, exist_ok=True)
    own(install, install.etc, "root", 0o750, user)
    install.data.mkdir(parents=True, exist_ok=True)
    for folder in [install.data, *install.subdirs]:
        folder.mkdir(exist_ok=True)
        own(install, folder, user, 0o750)

    # Settings: same values, except paths that pointed into the old folder.
    lines, moved_database = [], None
    for line in old_env.read_text().splitlines():
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key in ("MEDIA_DIR", "BACKUP_DIR") and str(old_data) in value:
            continue  # the standard location is used instead
        if key == "EXPORT_DIR" and str(old_data) in value:
            continue
        if key == "DATABASE_URL" and value.startswith("sqlite") and str(old_data) in value:
            moved_database = Path(value.split("///", 1)[1])
            line = f"DATABASE_URL=sqlite:///{install.data / moved_database.name}"
        lines.append(line)
    if not any(line.strip().startswith("DATABASE_URL=") for line in lines):
        moved_database = old_data / "granitecms.db"
        lines.append(f"DATABASE_URL=sqlite:///{install.data / 'granitecms.db'}")
    install.env.write_text("\n".join(lines) + "\n")
    own(install, install.env, "root", 0o640, user)
    say(f"settings copied to {install.env}")

    was_running = not install.sandbox and subprocess.run(
        ["systemctl", "is-active", "--quiet", SERVICE]).returncode == 0
    if was_running:
        system(install, "systemctl", "stop", SERVICE)
        say("service stopped")
    for name in ("media", "exports"):
        if (old_data / name).is_dir():
            shutil.copytree(old_data / name, install.data / name, dirs_exist_ok=True, symlinks=True)
    if moved_database is not None and moved_database.is_file():
        import sqlite3  # the backup call also picks up changes still waiting in the journal
        source, target = sqlite3.connect(moved_database), sqlite3.connect(install.data / moved_database.name)
        with target:
            source.backup(target)
        source.close()
        target.close()
    if not install.sandbox:
        subprocess.run(["chown", "-R", f"{user}:{user}", str(install.data)], check=True)
    say(f"uploads and exports copied to {install.data}")

    result = as_service(install, "db", "upgrade", user=user, capture=True, check=False)
    if result.returncode != 0:
        raise click.ClickException("The database check failed; the old installation is untouched and its "
                                   "service is stopped. Start it again with: sudo systemctl start granitecms\n"
                                   + result.stderr[-2000:])
    write_unit(install, user)
    system(install, "systemctl", "enable", SERVICE)
    system(install, "systemctl", "restart", SERVICE)
    say("service now runs from the standard layout")
    click.echo(f"\nDone. Nothing in {source} was changed or removed.")
    previous = install.unit.with_name(install.unit.name + ".before-granitecms-setup")
    if previous.exists():
        click.echo(f"The previous service file is kept as {previous}.")
    click.echo("Once you are happy, the old .env and instance/ can be deleted.")
    checks = as_service(install, "doctor", "--root", root, user="root", check=False)
    sys.exit(checks.returncode)


@main.command(with_appcontext=False)
@root_option
def doctor(root):
    """Check the installation and say what, if anything, needs attention."""
    from .services.doctor import run_checks
    install = Install(root)
    problems = 0
    for status, text in run_checks(install):
        mark = {"ok": "✓", "warn": "!", "fail": "✗"}[status]
        click.echo(f"  {mark} {text}")
        problems += status == "fail"
    click.echo("All good." if not problems else f"{problems} problem(s) need attention.")
    sys.exit(1 if problems else 0)
