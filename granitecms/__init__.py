import os
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from werkzeug.exceptions import HTTPException

from .extensions import csrf, db, login_manager, migrate

from .paths import PACKAGE, env_file  # noqa: E402

ENV_FILE = str(env_file())
try:
    load_dotenv(ENV_FILE)
    ENV_UNREADABLE = False
except PermissionError:
    # The file is restricted to the service account; settings must come from the environment.
    ENV_UNREADABLE = True

# Endpoints reachable without signing in.
# preview.tree checks the signed pass in its address instead of the sign-in cookie.
PUBLIC_ENDPOINTS = {"auth.login", "static", "preview.tree"}
# POST endpoints that only read (so viewers may use them).
READ_ONLY_POSTS = {"preview.render", "preview.block", "components.preview", "auth.logout", "auth.account"}
ADMIN_BLUEPRINTS = {"users", "settings"}


def create_app(config=None):
    from .config import Config

    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    if ENV_UNREADABLE and "DATABASE_URL" not in os.environ and "SQLALCHEMY_DATABASE_URI" not in (config or {}):
        raise RuntimeError(
            f"{ENV_FILE} exists but this account may not read it, so the database settings are unknown. "
            "Run the command with sudo, or as the account that owns the CMS: sudo -u granitecms <command>")
    for key in ("MEDIA_DIR", "EXPORT_DIR", "TMP_DIR"):
        os.makedirs(app.config[key], exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db, directory=str(PACKAGE / "migrations"))
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = None

    from . import models  # noqa: F401  (register tables)
    from .models import User

    @login_manager.user_loader
    def load_user(session_id):
        user_id, _, stamp = str(session_id).partition(":")
        user = db.session.get(User, int(user_id)) if user_id.isdigit() else None
        # Deactivated accounts and sessions from before a password change stop working at once.
        if user is None or not user.active or user.get_id() != f"{user_id}:{stamp}":
            return None
        return user

    from .blueprints import (auth, components, dashboard, exports, footer, header, media, pages, preview,
                             settings, tables, themes, users)
    for module in (auth, dashboard, pages, preview, themes, components, tables, media,
                   exports, users, settings, footer, header):
        app.register_blueprint(module.bp)

    @app.before_request
    def guard():
        """Central access control: sign-in, then role, for every request."""
        endpoint = request.endpoint or ""
        if endpoint in PUBLIC_ENDPOINTS:
            return None
        if not current_user.is_authenticated:
            if wants_json():
                return jsonify(error="Your session has expired. Sign in again."), 401
            return login_manager.unauthorized()
        if request.blueprint in ADMIN_BLUEPRINTS and not current_user.is_admin:
            abort(403)
        if (request.method not in ("GET", "HEAD", "OPTIONS") and endpoint not in READ_ONLY_POSTS
                and not current_user.can_edit):
            abort(403)
        return None

    def wants_json():
        return request.is_json or request.accept_mimetypes.best == "application/json"

    @app.errorhandler(403)
    def forbidden(error):
        if wants_json():
            return jsonify(error="You do not have permission to do that."), 403
        return render_template("admin/error.html", code=403, title="No access",
                               message="Your role does not allow this action."), 403

    @app.errorhandler(404)
    def not_found(error):
        if wants_json():
            return jsonify(error="Not found."), 404
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))
        return render_template("admin/error.html", code=404, title="Not found",
                               message="That page does not exist or was deleted."), 404

    @app.errorhandler(Exception)
    def server_error(error):
        if isinstance(error, HTTPException):
            return error
        db.session.rollback()
        app.logger.exception("Unhandled error on %s %s", request.method, request.path)
        if isinstance(error, PermissionError):
            message = ("The server is not allowed to write to " + (error.filename or "a folder it needs")
                       + ". Ask an administrator to give the CMS service account write access to it.")
        elif isinstance(error, OSError):
            message = "The server could not read or write a file: " + (error.strerror or str(error)) + "."
        else:
            message = "Something went wrong on the server. The details are in the service log."
        if wants_json():
            return jsonify(error=message), 500
        return render_template("admin/error.html", code=500, title="Server error", message=message), 500

    @app.errorhandler(413)
    def too_large(error):
        return jsonify(error="That file is too large."), 413

    from .utils import human_size

    @app.template_filter("filesize")
    def filesize(value):
        return human_size(value)

    @app.template_filter("dt")
    def format_dt(value, fmt="%d %b %Y, %H:%M"):
        return value.strftime(fmt) if isinstance(value, datetime) else ""

    @app.template_filter("ago")
    def ago(value):
        if not isinstance(value, datetime):
            return ""
        from .utils import utcnow
        seconds = int((utcnow() - value).total_seconds())
        if seconds < 60:
            return "just now"
        for size, unit in ((86400 * 365, "year"), (86400 * 30, "month"), (86400, "day"),
                           (3600, "hour"), (60, "minute")):
            if seconds >= size:
                count = seconds // size
                return f"{count} {unit}{'s' if count != 1 else ''} ago"
        return "just now"

    @app.context_processor
    def inject_globals():
        from .models import get_setting
        from .services.preview_access import SANDBOX, preview_base
        return {"site_name": get_setting("site_name") if current_user.is_authenticated else "",
                "preview_base": preview_base, "preview_sandbox": SANDBOX}

    from .security import init_security
    init_security(app)

    from .cli import register_cli
    register_cli(app)
    return app
