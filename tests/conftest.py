import os
import re

import pytest
from flask.testing import FlaskClient

from granitecms import create_app
from granitecms.extensions import db
from granitecms.models import User
from granitecms.services.seed import seed


class PreviewClient(FlaskClient):
    """Follows /preview/site/... to the signed preview address, and shows that address as
    /preview/site again in the body, so tests can state the URLs they expect plainly."""

    def get(self, *args, **kwargs):
        response = super().get(*args, **kwargs)
        target = response.headers.get("Location", "")
        match = re.match(r"(/preview/t/[^/]+)/", target)
        if response.status_code == 302 and match and str(args[0]).startswith("/preview/site"):
            response = super().get(target, **{k: v for k, v in kwargs.items() if k != "query_string"})
            response.set_data(response.get_data().replace(match.group(1).encode(), b"/preview/site"))
        return response


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:"),
        "SQLALCHEMY_ENGINE_OPTIONS": {},
        "WTF_CSRF_ENABLED": False,
        "MEDIA_DIR": str(tmp_path / "media"),
        "EXPORT_DIR": str(tmp_path / "exports"),
        "TMP_DIR": str(tmp_path / "tmp"),
        "EXPORT_SYNC": True,
        "SECRET_KEY": "test",
    })
    app.test_client_class = PreviewClient

    def forget_cached_user():
        # The fixture keeps one app context open for the whole test, so Flask-Login's
        # per-context user cache would otherwise leak between test clients.
        from flask import g
        g.pop("_login_user", None)
    app.before_request_funcs.setdefault(None, []).insert(0, forget_cached_user)

    with app.app_context():
        db.drop_all()  # a shared TEST_DATABASE_URL may hold tables from the last test
        db.create_all()
        for name, role in (("admin", "admin"), ("editor", "editor"), ("viewer", "viewer")):
            user = User(username=name, role=role, email=f"{name}@example.com")
            user.set_password("password123")
            db.session.add(user)
        db.session.commit()
        seed()
        yield app
        db.session.remove()
        db.drop_all()


def login(client, username):
    response = client.post("/login", data={"username": username, "password": "password123"})
    assert response.status_code == 302, response.data
    return client


@pytest.fixture
def admin(app):
    return login(app.test_client(), "admin")


@pytest.fixture
def editor(app):
    return login(app.test_client(), "editor")


@pytest.fixture
def viewer(app):
    return login(app.test_client(), "viewer")
