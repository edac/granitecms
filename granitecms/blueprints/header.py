"""Form-based editing of the site header: an optional logo beside (or instead of) the site name."""
from flask import Blueprint, jsonify, render_template, request

from ..extensions import db
from ..models import Media, Partial, Theme, get_setting, set_setting
from ..services import defaults, revisions, social
from .footer import social_state
from ..services.renderer import header_content

bp = Blueprint("header", __name__, url_prefix="/header")


def error(message, code=400):
    return jsonify(error=message), code


def theme_header(theme):
    """The partial named "header" that this theme renders: its own, else the shared one."""
    if theme is None:
        return None
    return (Partial.query.filter_by(theme_id=theme.id, name="header").first()
            or Partial.query.filter_by(theme_id=None, name="header").first())


def is_untouched(partial):
    return partial is not None and partial.source.strip() in {h.strip() for h in defaults.UNTOUCHED_HEADERS}


def shows_social(partial):
    return partial is not None and "site.header.social" in partial.source


def shows_header_content(partial):
    return partial is not None and "site.header" in partial.source


def upgrade_untouched_headers():
    """Swap headers nobody has edited for the version that shows this screen's content."""
    changed = 0
    for partial in Partial.query.filter_by(name="header").all():
        if is_untouched(partial):
            revisions.record("partial", partial)
            partial.source = defaults.DEFAULT_HEADER
            revisions.record("partial", partial, label="Updated for the Header screen")
            changed += 1
    return changed


def state():
    content = header_content(get_setting("header"))
    logo = content["logo"]
    content["social"] = social_state(get_setting("social"), "header")
    content["missing"] = bool(logo) and "/" not in logo and Media.query.filter_by(filename=logo).first() is None
    return content


@bp.route("/")
def index():
    theme = Theme.active()
    partial = theme_header(theme)
    return render_template("admin/header.html", data=state(), theme=theme, partial=partial,
                           connected=shows_header_content(partial) or is_untouched(partial),
                           social_connected=shows_social(partial) or is_untouched(partial), social=social)


@bp.route("/save", methods=["POST"])
def save():
    body = request.get_json(silent=True) or {}
    logo = str(body.get("logo") or "").strip()[:300]
    try:
        height = int(body.get("logo_height") or 36)
    except (TypeError, ValueError):
        return error("The logo height has to be a number of pixels.")
    if not 16 <= height <= 200:
        return error("The logo height has to be between 16 and 200 pixels.")
    # Without a logo the site name is always shown, so the header never ends up empty.
    show_title = body.get("show_title") is not False or not logo
    icons, problem = social.cleaned(body.get("social"), "header", get_setting("social"))
    if problem:
        return error(problem)
    set_setting("social", icons)
    set_setting("header", {"logo": logo, "logo_height": height, "show_title": show_title})
    upgraded = upgrade_untouched_headers()
    db.session.commit()
    partial = theme_header(Theme.active())
    return jsonify(ok=True, data=state(), connected=shows_header_content(partial),
                   social_connected=shows_social(partial), upgraded=upgraded)


@bp.route("/connect", methods=["POST"])
def connect():
    """Replace the active theme's customised header partial with the standard one. Undoable from its history."""
    theme = Theme.active()
    if theme is None:
        return error("There is no theme yet. Create one first.")
    partial = theme_header(theme)
    if partial is None:
        partial = Partial(theme_id=theme.id, name="header", source=defaults.DEFAULT_HEADER)
        db.session.add(partial)
        db.session.flush()
    else:
        revisions.record("partial", partial)
        partial.source = defaults.DEFAULT_HEADER
    revisions.record("partial", partial, label="Replaced with the standard header")
    db.session.commit()
    return jsonify(ok=True)
