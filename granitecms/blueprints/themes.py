import json

from flask import (Blueprint, Response, abort, flash, jsonify, redirect, render_template, request,
                   url_for)

from ..extensions import db
from ..models import Layout, Page, Partial, Stylesheet, Theme
from ..services import defaults, fonts, revisions
from ..services.seed import create_default_theme
from ..utils import identifier, slugify

bp = Blueprint("themes", __name__, url_prefix="/themes")

KINDS = {
    "layout": {"model": Layout, "label": "Layout", "mode": "jinja2", "field": "source"},
    "partial": {"model": Partial, "label": "Partial", "mode": "jinja2", "field": "source"},
    "stylesheet": {"model": Stylesheet, "label": "Stylesheet", "mode": "css", "field": "css"},
}
TOKEN_TYPES = ("color", "font", "size", "text")


def error(message, code=400):
    return jsonify(error=message), code


def get_theme(theme_id):
    return db.session.get(Theme, theme_id) or abort(404)


def unique_theme_slug(name):
    base = slugify(name, "theme")
    slug, n = base, 2
    while Theme.query.filter_by(slug=slug).first():
        slug, n = f"{base}-{n}", n + 1
    return slug


def clean_tokens(tokens):
    cleaned, seen = [], set()
    for token in tokens if isinstance(tokens, list) else []:
        name = slugify(token.get("name") or token.get("label"))
        if not name or name in seen:
            continue
        seen.add(name)
        cleaned.append({
            "name": name, "label": str(token.get("label") or name)[:80],
            "type": token.get("type") if token.get("type") in TOKEN_TYPES else "text",
            "value": str(token.get("value") or "")[:400]})
    return cleaned


def preview_pages():
    return [{"path": p.path, "title": p.title}
            for p in Page.query.filter(Page.table_id.is_(None)).order_by(Page.position, Page.id)]


@bp.route("/")
def index():
    return render_template(
        "admin/themes/index.html", themes=Theme.query.order_by(Theme.name).all(),
        global_partials=Partial.query.filter_by(theme_id=None).order_by(Partial.name).all(),
        global_stylesheets=Stylesheet.query.filter_by(theme_id=None).order_by(Stylesheet.position).all())


@bp.route("/new", methods=["POST"])
def create():
    name = request.form.get("name", "").strip() or "New theme"
    theme = create_default_theme(name=name, slug=unique_theme_slug(name), active=False)
    db.session.commit()
    flash("Theme created from the default starter.", "success")
    return redirect(url_for("themes.edit", theme_id=theme.id))


@bp.route("/<int:theme_id>")
def edit(theme_id):
    theme = get_theme(theme_id)
    return render_template("admin/themes/edit.html", theme=theme, pages=preview_pages(),
                           tab=request.args.get("tab", "tokens"), font_fallbacks=fonts.FALLBACKS)


@bp.route("/<int:theme_id>/tokens", methods=["POST"])
def save_tokens(theme_id):
    theme = get_theme(theme_id)
    theme.tokens = clean_tokens((request.get_json(silent=True) or {}).get("tokens"))
    db.session.commit()
    return jsonify(ok=True, tokens=theme.tokens)


@bp.route("/<int:theme_id>/settings", methods=["POST"])
def save_settings(theme_id):
    theme = get_theme(theme_id)
    theme.name = request.form.get("name", "").strip()[:120] or theme.name
    theme.description = request.form.get("description", "").strip()[:500]
    db.session.commit()
    flash("Theme details saved.", "success")
    return redirect(url_for("themes.edit", theme_id=theme.id, tab="settings"))


@bp.route("/<int:theme_id>/activate", methods=["POST"])
def activate(theme_id):
    theme = get_theme(theme_id)
    Theme.query.update({Theme.is_active: False})
    theme.is_active = True
    db.session.commit()
    flash(f"“{theme.name}” is now the active theme.", "success")
    return redirect(request.referrer or url_for("themes.index"))


def bundle(theme):
    return {
        "granitecms_theme": 1, "name": theme.name, "description": theme.description,
        "tokens": theme.tokens,
        "layouts": [{"name": l.name, "source": l.source, "is_default": l.is_default} for l in theme.layouts],
        "partials": [{"name": p.name, "source": p.source} for p in theme.partials],
        "stylesheets": [{"name": s.name, "css": s.css, "position": s.position, "enabled": s.enabled}
                        for s in theme.stylesheets],
    }


def theme_from_bundle(data, name=None):
    name = (name or str(data.get("name") or "Imported theme"))[:120]
    theme = Theme(name=name, slug=unique_theme_slug(name), description=str(data.get("description") or "")[:500],
                  tokens=clean_tokens(data.get("tokens")), is_active=False)
    names = set()
    for item in data.get("layouts") or []:
        layout_name = str(item.get("name") or "Layout")[:120]
        if layout_name in names:
            continue
        names.add(layout_name)
        theme.layouts.append(Layout(name=layout_name, source=str(item.get("source") or ""),
                                    is_default=bool(item.get("is_default"))))
    if not theme.layouts:
        theme.layouts.append(Layout(name="Default", source=defaults.DEFAULT_LAYOUT, is_default=True))
    names = set()
    for item in data.get("partials") or []:
        partial_name = identifier(item.get("name"), "partial")
        if partial_name in names:
            continue
        names.add(partial_name)
        theme.partials.append(Partial(name=partial_name, source=str(item.get("source") or "")))
    for index, item in enumerate(data.get("stylesheets") or []):
        theme.stylesheets.append(Stylesheet(
            name=str(item.get("name") or "Styles")[:120], css=str(item.get("css") or ""),
            position=int(item.get("position") or index), enabled=item.get("enabled", True) is not False))
    db.session.add(theme)
    return theme


@bp.route("/<int:theme_id>/duplicate", methods=["POST"])
def duplicate(theme_id):
    source = get_theme(theme_id)
    theme = theme_from_bundle(bundle(source), name=f"{source.name} copy")
    db.session.commit()
    flash("Theme duplicated.", "success")
    return redirect(url_for("themes.edit", theme_id=theme.id))


@bp.route("/<int:theme_id>/export.json")
def export(theme_id):
    theme = get_theme(theme_id)
    return Response(json.dumps(bundle(theme), indent=2), mimetype="application/json", headers={
        "Content-Disposition": f'attachment; filename="{theme.slug}.theme.json"'})


@bp.route("/import", methods=["POST"])
def import_theme():
    upload = request.files.get("file")
    try:
        data = json.loads(upload.read().decode("utf-8-sig")) if upload else None
    except (ValueError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict) or "granitecms_theme" not in data:
        flash("That file is not a GraniteCMS theme export (.theme.json).", "error")
        return redirect(url_for("themes.index"))
    theme = theme_from_bundle(data)
    db.session.commit()
    flash(f"Theme “{theme.name}” imported.", "success")
    return redirect(url_for("themes.edit", theme_id=theme.id))


@bp.route("/<int:theme_id>/delete", methods=["POST"])
def delete(theme_id):
    theme = get_theme(theme_id)
    if theme.is_active or Theme.query.count() <= 1:
        flash("The active theme cannot be deleted. Activate another theme first.", "error")
        return redirect(url_for("themes.edit", theme_id=theme.id, tab="settings"))
    layout_ids = [l.id for l in theme.layouts]
    if layout_ids:
        Page.query.filter(Page.layout_id.in_(layout_ids)).update(
            {Page.layout_id: None}, synchronize_session=False)
    for kind, items in (("layout", theme.layouts), ("partial", theme.partials), ("stylesheet", theme.stylesheets)):
        for item in items:
            revisions.forget(kind, item.id)
    db.session.delete(theme)
    db.session.commit()
    flash(f"Theme “{theme.name}” deleted.", "success")
    return redirect(url_for("themes.index"))


# ---- layouts, partials, stylesheets -----------------------------------------
def get_asset(kind, asset_id):
    if kind not in KINDS:
        abort(404)
    return db.session.get(KINDS[kind]["model"], asset_id) or abort(404)


def back_url(kind, asset):
    if asset.theme_id:
        return url_for("themes.edit", theme_id=asset.theme_id, tab=kind + "s")
    return url_for("themes.index")


def name_taken(kind, theme_id, name, ignore_id=None):
    if kind == "stylesheet":
        return False
    model = KINDS[kind]["model"]
    query = model.query.filter_by(theme_id=theme_id, name=name)
    if ignore_id:
        query = query.filter(model.id != ignore_id)
    return query.first() is not None


def clean_name(kind, name):
    name = str(name or "").strip()
    return identifier(name, "partial") if kind == "partial" else name[:120]


@bp.route("/assets/<kind>/new", methods=["POST"])
def asset_create(kind):
    if kind not in KINDS:
        abort(404)
    theme = db.session.get(Theme, request.form.get("theme_id", type=int) or 0)
    if kind == "layout" and theme is None:
        abort(400)
    theme_id = theme.id if theme else None
    name = clean_name(kind, request.form.get("name")) or KINDS[kind]["label"]
    base, n = name, 2
    while name_taken(kind, theme_id, name):
        name, n = (f"{base}_{n}" if kind == "partial" else f"{base} {n}"), n + 1
    if kind == "layout":
        asset = Layout(theme_id=theme_id, name=name, source=defaults.BLANK_LAYOUT)
    elif kind == "partial":
        asset = Partial(theme_id=theme_id, name=name, source=f"<!-- {name} -->\n")
    else:
        position = (db.session.query(db.func.max(Stylesheet.position)).scalar() or 0) + 1
        asset = Stylesheet(theme_id=theme_id, name=name, css=f"/* {name} */\n", position=position)
    db.session.add(asset)
    db.session.commit()
    return redirect(url_for("themes.asset_edit", kind=kind, asset_id=asset.id))


@bp.route("/assets/<kind>/<int:asset_id>")
def asset_edit(kind, asset_id):
    asset = get_asset(kind, asset_id)
    return render_template(
        "admin/code_asset.html", kind=kind, meta=KINDS[kind], asset=asset, theme=asset.theme,
        back=back_url(kind, asset), pages=preview_pages(), history=revisions.history(kind, asset.id),
        save_url=url_for("themes.asset_save", kind=kind, asset_id=asset.id),
        delete_url=url_for("themes.asset_delete", kind=kind, asset_id=asset.id),
        restore_url=url_for("themes.asset_restore", kind=kind, asset_id=asset.id, revision_id=0))


@bp.route("/assets/<kind>/<int:asset_id>", methods=["POST"])
def asset_save(kind, asset_id):
    asset = get_asset(kind, asset_id)
    data = request.get_json(silent=True) or {}
    name = clean_name(kind, data.get("name")) or asset.name
    if name_taken(kind, asset.theme_id, name, ignore_id=asset.id):
        return error(f"Another {kind} in this theme is already called “{name}”.")
    asset.name = name
    setattr(asset, KINDS[kind]["field"], str(data.get("source") or ""))
    if kind == "stylesheet":
        asset.enabled = bool(data.get("enabled", True))
    if kind == "layout" and data.get("is_default"):
        Layout.query.filter_by(theme_id=asset.theme_id).update({Layout.is_default: False})
        asset.is_default = True
    db.session.flush()
    revisions.record(kind, asset)
    db.session.commit()
    return jsonify(ok=True, name=asset.name)


@bp.route("/assets/<kind>/<int:asset_id>/delete", methods=["POST"])
def asset_delete(kind, asset_id):
    asset = get_asset(kind, asset_id)
    target = back_url(kind, asset)
    if kind == "layout":
        if len(asset.theme.layouts) <= 1:
            flash("A theme needs at least one layout.", "error")
            return redirect(target)
        Page.query.filter_by(layout_id=asset.id).update({Page.layout_id: None})
        if asset.is_default:
            replacement = next(l for l in asset.theme.layouts if l.id != asset.id)
            replacement.is_default = True
    revisions.forget(kind, asset.id)
    db.session.delete(asset)
    db.session.commit()
    flash(f"{KINDS[kind]['label']} “{asset.name}” deleted.", "success")
    return redirect(target)


@bp.route("/assets/<kind>/<int:asset_id>/restore/<int:revision_id>", methods=["POST"])
def asset_restore(kind, asset_id, revision_id):
    asset = get_asset(kind, asset_id)
    revision = next((r for r in revisions.history(kind, asset.id) if r.id == revision_id), None) or abort(404)
    asset.restore(revision.snapshot)
    db.session.flush()
    revisions.record(kind, asset, label=f"Restored from {revision.created_at:%d %b %H:%M}")
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/assets/stylesheets/reorder", methods=["POST"])
def stylesheet_reorder():
    ids = (request.get_json(silent=True) or {}).get("ids") or []
    for position, sheet_id in enumerate(ids):
        sheet = db.session.get(Stylesheet, sheet_id)
        if sheet is not None:
            sheet.position = position
    db.session.commit()
    return jsonify(ok=True)
