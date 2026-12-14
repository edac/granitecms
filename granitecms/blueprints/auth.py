from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import User
from ..security import clear_failures, login_blocked, password_problem, record_failure
from ..utils import utcnow

bp = Blueprint("auth", __name__)


# Checked when the username is unknown, so the response takes as long as for a real account.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def safe_next(target):
    """Only a path on this site: no other host, and nothing a browser would read as one."""
    if not target or not target.startswith("/") or target.startswith("//"):
        return None
    if "\\" in target or any(ord(ch) < 32 for ch in target):
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        key = username.lower()[:80]
        address = (request.remote_addr or "unknown")[:45]
        if login_blocked(key, address):
            current_app.logger.warning("Sign-in blocked (too many failures): user=%r address=%s", key, address)
            error = "Too many failed sign-in attempts. Wait 15 minutes and try again."
            return render_template("admin/login.html", error=error), 429
        password = request.form.get("password", "")
        user = User.query.filter(db.func.lower(User.username) == key).first()
        if user is None:
            check_password_hash(_DUMMY_HASH, password)
        elif user.check_password(password) and user.active:
            clear_failures(key, address)
            login_user(user, remember=bool(request.form.get("remember")))
            user.last_login_at = utcnow()
            db.session.commit()
            current_app.logger.info("Sign-in: user=%r address=%s", key, address)
            return redirect(safe_next(request.args.get("next")) or url_for("dashboard.index"))
        record_failure(key, address)
        current_app.logger.warning("Sign-in failed: user=%r address=%s", key, address)
        error = "That username and password do not match an active account."
    return render_template("admin/login.html", error=error)


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/account", methods=["GET", "POST"])
def account():
    if request.method == "POST":
        current_user.email = request.form.get("email", "").strip()[:255]
        new = request.form.get("new_password", "")
        if new:
            if not current_user.check_password(request.form.get("current_password", "")):
                flash("Your current password was not correct, so the password was not changed.", "error")
                return redirect(url_for("auth.account"))
            problem = password_problem(new, current_user.username)
            if problem:
                flash(problem, "error")
                return redirect(url_for("auth.account"))
            current_user.set_password(new)
            db.session.commit()
            # The password change signs out every session; keep this one going.
            login_user(db.session.get(User, current_user.id))
        db.session.commit()
        flash("Account updated.", "success")
        return redirect(url_for("auth.account"))
    return render_template("admin/account.html")
