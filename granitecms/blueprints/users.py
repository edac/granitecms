from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import User
from ..security import password_problem

bp = Blueprint("users", __name__, url_prefix="/users")


def other_admins(user):
    return User.query.filter(User.role == "admin", User.active.is_(True), User.id != user.id).count()


@bp.route("/")
def index():
    return render_template("admin/users/index.html", users=User.query.order_by(User.username).all(),
                           roles=User.ROLES)


@bp.route("/new", methods=["POST"])
def create():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role")
    if not username or role not in User.ROLES:
        flash("A username and a role are required.", "error")
    elif password_problem(password, username):
        flash(password_problem(password, username), "error")
    elif User.query.filter(db.func.lower(User.username) == username.lower()).first():
        flash(f"The username “{username}” is already taken.", "error")
    else:
        user = User(username=username[:80], email=request.form.get("email", "").strip()[:255], role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash(f"User “{username}” created.", "success")
    return redirect(url_for("users.index"))


@bp.route("/<int:user_id>", methods=["POST"])
def update(user_id):
    user = db.session.get(User, user_id) or abort(404)
    role = request.form.get("role")
    active = bool(request.form.get("active"))
    if role not in User.ROLES:
        abort(400)
    losing_admin = user.role == "admin" and user.active and (role != "admin" or not active)
    if losing_admin and other_admins(user) == 0:
        flash("There has to be at least one active administrator.", "error")
        return redirect(url_for("users.index"))
    user.role, user.active = role, active
    user.email = request.form.get("email", "").strip()[:255]
    password = request.form.get("password", "")
    if password:
        problem = password_problem(password, user.username)
        if problem:
            flash(problem + " The password was not changed.", "error")
            db.session.commit()
            return redirect(url_for("users.index"))
        user.set_password(password)
    db.session.commit()
    flash(f"User “{user.username}” updated.", "success")
    return redirect(url_for("users.index"))


@bp.route("/<int:user_id>/delete", methods=["POST"])
def delete(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("You cannot delete your own account.", "error")
    elif user.role == "admin" and user.active and other_admins(user) == 0:
        flash("There has to be at least one active administrator.", "error")
    else:
        from ..models import ExportJob, Media, Page, Revision
        for model, column in ((Page, Page.updated_by_id), (Media, Media.uploaded_by_id),
                              (Revision, Revision.user_id), (ExportJob, ExportJob.user_id)):
            model.query.filter(column == user.id).update({column: None}, synchronize_session=False)
        db.session.delete(user)
        db.session.commit()
        flash(f"User “{user.username}” deleted.", "success")
    return redirect(url_for("users.index"))
