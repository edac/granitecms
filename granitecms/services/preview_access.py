"""Signed, short-lived passes for the isolated site preview.

Previews run in a sandboxed frame that the browser treats as a foreign site, so the
sign-in cookie is not sent for the stylesheet, images or links inside it. The pass in
the address (/preview/t/<pass>/...) stands in for the cookie. It only opens the preview.
"""
from flask import current_app, g, has_request_context
from flask_login import current_user
from itsdangerous import BadSignature, URLSafeTimedSerializer

LEGACY_PREFIX = "/preview/site"
MAX_AGE = 12 * 3600
# No allow-same-origin: scripts in the preview cannot read the admin or use its sign-in.
SANDBOX = "allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox"


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="granite-preview")


def make_pass(user):
    return _serializer().dumps(user.get_id())


def user_for_pass(token):
    """The active user a pass was issued to, or None when it is invalid or expired."""
    from ..extensions import db
    from ..models import User
    try:
        session_id = _serializer().loads(token, max_age=MAX_AGE)
    except BadSignature:
        return None
    user_id = str(session_id).partition(":")[0]
    user = db.session.get(User, int(user_id)) if user_id.isdigit() else None
    if user is None or not user.active or user.get_id() != session_id:
        return None
    return user


def preview_base():
    """URL prefix of the preview tree for this request."""
    if not has_request_context():
        return LEGACY_PREFIX
    if "preview_base" not in g:
        if g.get("preview_pass"):
            g.preview_base = "/preview/t/" + g.preview_pass
        elif current_user.is_authenticated:
            g.preview_base = "/preview/t/" + make_pass(current_user)
        else:
            g.preview_base = LEGACY_PREFIX
    return g.preview_base
