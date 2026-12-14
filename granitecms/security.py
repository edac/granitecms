"""Hardening that applies to the whole app: proxy handling, response headers, login throttling."""
import ipaddress
import os
from datetime import timedelta

from flask import current_app, request
from sqlalchemy.exc import SQLAlchemyError

from .extensions import db
from .utils import utcnow

INSECURE_KEYS = {"", "dev-insecure-key", "change-me-to-a-long-random-string"}

WINDOW = timedelta(minutes=15)
MAX_PER_ACCOUNT_AND_ADDRESS = 5
MAX_PER_ADDRESS = 30
MAX_PER_ACCOUNT = 30

COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "password1234", "passw0rd", "passw0rd123",
    "1234567890", "12345678910", "0123456789", "qwertyuiop", "qwerty12345", "letmein123",
    "iloveyou123", "admin12345", "administrator", "welcome123", "changeme123", "granitecms",
    "1q2w3e4r5t", "abcdefghij", "abc1234567",
}
MIN_PASSWORD = 10


def password_problem(password, username=""):
    """Returns why a new password is not acceptable, or None."""
    if len(password) < MIN_PASSWORD:
        return f"Choose a password of at least {MIN_PASSWORD} characters."
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS or len(set(password)) < 4:
        return "That password is too easy to guess. Choose a different one."
    if username and lowered == username.lower():
        return "The password cannot be the same as the username."
    return None


def _networks(spec):
    networks = []
    for part in spec.split(","):
        part = part.strip()
        if part:
            try:
                networks.append(ipaddress.ip_network(part, strict=False))
            except ValueError:
                pass
    return networks


class TrustedProxy:
    """Honours X-Forwarded-For/-Proto only when the connection comes from a trusted proxy.

    By default that is the local machine (Apache or nginx on the same host). Anyone connecting
    directly cannot fake their address or pretend the request arrived over HTTPS.
    """

    def __init__(self, wsgi_app, trusted):
        self.wsgi_app = wsgi_app
        self.trusted = _networks(trusted)

    def _is_trusted(self, address):
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        return any(ip in network for network in self.trusted)

    def __call__(self, environ, start_response):
        if self._is_trusted(environ.get("REMOTE_ADDR", "")):
            forwarded = environ.get("HTTP_X_FORWARDED_FOR", "")
            if forwarded:
                # The proxy appends the address it saw, so the last entry is the reliable one.
                client = forwarded.split(",")[-1].strip()
                try:
                    ipaddress.ip_address(client)
                    environ["REMOTE_ADDR"] = client
                except ValueError:
                    pass
            proto = environ.get("HTTP_X_FORWARDED_PROTO", "").split(",")[-1].strip().lower()
            if proto in ("http", "https"):
                environ["wsgi.url_scheme"] = proto
        if environ.get("wsgi.url_scheme") != "https":
            return self.wsgi_app(environ, start_response)

        def secure_start_response(status, headers, exc_info=None):
            # Done here, after Flask has added every cookie: cookies set over HTTPS
            # are never sent back over plain HTTP.
            headers = [(name, _secure_cookie(value) if name.lower() == "set-cookie" else value)
                       for name, value in headers]
            return start_response(status, headers, exc_info)

        return self.wsgi_app(environ, secure_start_response)


def _secure_cookie(cookie):
    if "secure" in [part.strip().lower() for part in cookie.split(";")]:
        return cookie
    return cookie + "; Secure"


def init_security(app):
    app.wsgi_app = TrustedProxy(app.wsgi_app, os.environ.get("TRUSTED_PROXIES", "127.0.0.1,::1"))

    @app.after_request
    def harden(response):
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        headers.setdefault("Referrer-Policy", "same-origin")
        headers.setdefault("Content-Security-Policy", "frame-ancestors 'self'")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        if request.is_secure:
            headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if response.mimetype == "text/html" and request.endpoint != "static":
            # Signed-in screens must not be kept by shared caches or the back button after sign-out.
            headers.setdefault("Cache-Control", "no-store")
        return response


# --- login throttling -------------------------------------------------------

def _recent(model, since):
    return db.session.query(db.func.count(model.id)).filter(model.created_at >= since)


def login_blocked(username, address):
    """True when too many recent failures mean this attempt must not be checked."""
    from .models import LoginAttempt
    since = utcnow() - WINDOW
    try:
        pair = _recent(LoginAttempt, since).filter_by(username=username, address=address).scalar()
        by_address = _recent(LoginAttempt, since).filter_by(address=address).scalar()
        by_account = _recent(LoginAttempt, since).filter_by(username=username).scalar()
    except SQLAlchemyError:
        # The table is missing until `flask db upgrade` has been run; sign-in must still work.
        db.session.rollback()
        current_app.logger.warning("Login throttling is off: run `flask db upgrade` to create its table.")
        return False
    return (pair >= MAX_PER_ACCOUNT_AND_ADDRESS or by_address >= MAX_PER_ADDRESS
            or by_account >= MAX_PER_ACCOUNT)


def record_failure(username, address):
    from .models import LoginAttempt
    try:
        db.session.add(LoginAttempt(username=username, address=address, created_at=utcnow()))
        LoginAttempt.query.filter(LoginAttempt.created_at < utcnow() - timedelta(days=1)).delete(
            synchronize_session=False)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()


def clear_failures(username, address):
    from .models import LoginAttempt
    try:
        LoginAttempt.query.filter_by(username=username, address=address).delete(synchronize_session=False)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
