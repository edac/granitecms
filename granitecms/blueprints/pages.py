import secrets

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import DataTable, Page, Partial, Theme
from ..services import revisions
from ..services.blocks import block_registry
from ..services.exporter import export_after_publish
from ..utils import slugify

from ..services.preview_access import preview_base

bp = Blueprint("pages", __name__, url_prefix="/pages")


def error(message, code=400):
    return jsonify(error=message), code


def get_page(page_id):
    return db.session.get(Page, page_id) or abort(404)


def ordered_tree():
    """All pages depth-first, each with its depth, for tree listings."""
    pages = Page.query.order_by(Page.position, Page.id).all()
    children = {}
    for page in pages:
        children.setdefault(page.parent_id, []).append(page)
    result = []

    def visit(parent_id, depth):
        for page in children.get(parent_id, []):
            result.append((page, depth))
            visit(page.id, depth + 1)
    visit(None, 0)
    return result


def clean_blocks(blocks):
    """Keep only the known shape of a block tree and guarantee ids."""
    cleaned = []
    for block in blocks if isinstance(blocks, list) else []:
        if not isinstance(block, dict) or not block.get("type"):
            continue
        item = {"id": str(block.get("id") or "b_" + secrets.token_hex(4)), "type": str(block["type"]),
                "props": block.get("props") if isinstance(block.get("props"), dict) else {}}
        if block.get("hidden"):
            item["hidden"] = True
        if isinstance(block.get("children"), list):
            item["children"] = clean_blocks(block["children"])
        cleaned.append(item)
    return cleaned


def path_conflict(page):
    return Page.query.filter(Page.path == page.path, Page.id != page.id).first()


def unique_slug(base, parent_id, ignore_id=None):
    slug, n = base, 2
    while True:
        query = Page.query.filter_by(parent_id=parent_id, slug=slug)
        if ignore_id:
            query = query.filter(Page.id != ignore_id)
        if query.first() is None:
            return slug
        slug, n = f"{base}-{n}", n + 1


@bp.route("/")
def index():
    return render_template("admin/pages/index.html", tree=ordered_tree())


@bp.route("/new", methods=["POST"])
def create():
    title = request.form.get("title", "").strip() or "Untitled page"
    parent = db.session.get(Page, request.form.get("parent_id", type=int) or 0)
    home = Page.query.filter_by(path="/").first()
    if parent is None and home is not None:
        parent = home  # new pages sit under the home page unless told otherwise
    theme = Theme.active()
    slug = "" if home is None else unique_slug(slugify(title, "page"), parent.id if parent else None)
    position = (db.session.query(db.func.max(Page.position)).scalar() or 0) + 1
    with db.session.no_autoflush:
        page = Page(title=title, slug=slug, parent=parent, mode=request.form.get("mode") or "blocks",
                    layout_id=theme.default_layout.id if theme and theme.default_layout else None,
                    position=position, updated_by_id=current_user.id)
        page.path = page.compute_path()
        clash = path_conflict(page)
    if clash is not None:
        db.session.rollback()
        flash(f"Another page already uses the address {page.path}.", "error")
        return redirect(url_for("pages.index"))
    db.session.add(page)
    db.session.commit()
    return redirect(url_for("pages.edit", page_id=page.id))


@bp.route("/<int:page_id>")
def edit(page_id):
    page = get_page(page_id)
    theme = Theme.active()
    tables = DataTable.query.order_by(DataTable.name).all()
    excluded = {page.id} | {d.id for d in page.descendants()}
    partial_names = sorted({p.name for p in Partial.query.all()
                            if p.theme_id is None or (theme and p.theme_id == theme.id)})
    state = {
        "page": {
            "id": page.id, "title": page.title, "slug": page.slug, "parent_id": page.parent_id,
            "layout_id": page.layout_id, "mode": page.mode, "blocks": page.blocks or [],
            "source": page.source or "", "css": page.css or "",
            "meta": {"title": "", "description": "", "head": "", **(page.meta or {})},
            "show_in_nav": page.show_in_nav, "nav_label": page.nav_label,
            "table_id": page.table_id, "slug_column": page.slug_column,
        },
        "status": page.status, "path": page.path, "is_home": page.is_home,
        "block_types": {k: v.to_dict() for k, v in block_registry().items()},
        "layouts": [{"id": l.id, "name": l.name} for l in (theme.layouts if theme else [])],
        "parents": [{"id": p.id, "label": "— " * depth + p.title, "path": p.path}
                    for p, depth in ordered_tree() if p.id not in excluded],
        "tables": [{"id": t.id, "slug": t.slug, "name": t.name,
                    "columns": [{"key": c["key"], "label": c["label"]} for c in t.columns],
                    "rows": [{"id": r.id, "label": _row_label(t, r)} for r in t.rows[:200]]}
                   for t in tables],
        "partials": partial_names,
        "links": [p.path for p, _ in ordered_tree() if not p.is_collection],
        "can_edit": current_user.can_edit,
        "urls": {
            "save": url_for("pages.save", page_id=page.id),
            "publish": url_for("pages.publish", page_id=page.id),
            "unpublish": url_for("pages.unpublish", page_id=page.id),
            "history": url_for("pages.history", page_id=page.id),
            "restore": url_for("pages.restore", page_id=page.id, revision_id=0),
            "render": url_for("preview.render"), "block": url_for("preview.block"),
            "view": preview_base(),
        },
    }
    return render_template("admin/pages/edit.html", page=page, state=state)


def _row_label(table, row):
    for column in table.columns:
        value = (row.data or {}).get(column["key"])
        if value not in (None, ""):
            return str(value)[:60]
    return f"Row {row.id}"


@bp.route("/<int:page_id>/save", methods=["POST"])
def save(page_id):
    page = get_page(page_id)
    data = request.get_json(silent=True) or {}
    title = str(data.get("title") or "").strip()
    if not title:
        return error("Give the page a title.")
    page.title = title[:255]
    page.mode = "code" if data.get("mode") == "code" else "blocks"
    page.blocks = clean_blocks(data.get("blocks"))
    page.source = str(data.get("source") or "")
    page.css = str(data.get("css") or "")
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    page.meta = {key: str(meta.get(key) or "") for key in ("title", "description", "head")}
    page.layout_id = data.get("layout_id") or None
    page.show_in_nav = bool(data.get("show_in_nav"))
    page.nav_label = str(data.get("nav_label") or "")[:120]

    table = db.session.get(DataTable, data.get("table_id") or 0)
    page.table_id = table.id if table else None
    page.slug_column = str(data.get("slug_column") or "") if table else ""
    if table and page.slug_column not in table.column_keys:
        page.slug_column = table.column_keys[0] if table.column_keys else ""
    if table and page.is_home:
        return error("The home page cannot be a collection page.")

    if not page.is_home:
        parent_id = data.get("parent_id") or None
        if parent_id != page.parent_id:
            parent = db.session.get(Page, parent_id) if parent_id else None
            if parent_id and (parent is None or parent.id == page.id
                              or parent.id in {d.id for d in page.descendants()}):
                return error("A page cannot be moved inside itself.")
            page.parent = parent
        slug = slugify(data.get("slug") or page.slug or title, "page")
        if page.parent_id is None and not slug:
            slug = "page"
        page.slug = slug[:255]
    with db.session.no_autoflush:
        page.refresh_paths()
        clash = path_conflict(page)
        if clash is None:
            for child in page.descendants():
                clash = clash or path_conflict(child)
    if clash is not None:
        db.session.rollback()
        return error(f"The address {clash.path} is already used by “{clash.title}”. Change the slug or parent.")
    page.updated_by_id = current_user.id
    db.session.flush()
    if not data.get("autosave"):
        revisions.record("page", page)
    db.session.commit()
    return jsonify(ok=True, status=page.status, path=page.path, slug=page.slug)


def _export_note(export):
    if not export:
        return ""
    if export.get("problem"):
        return " The site was not exported: " + export["problem"]
    return f" The site is being exported to {export['folder']}."


def _export_level(export):
    return "warning" if export and export.get("problem") else "success"


@bp.route("/<int:page_id>/publish", methods=["POST"])
def publish(page_id):
    page = get_page(page_id)
    page.publish()
    revisions.record("page", page, label="Published")
    db.session.commit()
    export = export_after_publish(current_user.id)
    if request.is_json:
        return jsonify(ok=True, status=page.status, export=export)
    flash(f"“{page.title}” published." + _export_note(export), _export_level(export))
    return redirect(request.referrer or url_for("pages.index"))


@bp.route("/<int:page_id>/unpublish", methods=["POST"])
def unpublish(page_id):
    page = get_page(page_id)
    was_live = page.published_data is not None
    page.unpublish()
    db.session.commit()
    export = export_after_publish(current_user.id) if was_live else None
    if request.is_json:
        return jsonify(ok=True, status=page.status, export=export)
    flash(f"“{page.title}” is now a draft and is left out of exports." + _export_note(export), _export_level(export))
    return redirect(request.referrer or url_for("pages.index"))


@bp.route("/<int:page_id>/discard", methods=["POST"])
def discard(page_id):
    """Throw away unpublished changes and return to the published version."""
    page = get_page(page_id)
    if page.published_data is None:
        abort(400)
    page.restore(page.published_data)
    revisions.record("page", page, label="Reverted to published")
    db.session.commit()
    flash("Unpublished changes discarded.", "success")
    return redirect(url_for("pages.edit", page_id=page.id))


@bp.route("/<int:page_id>/duplicate", methods=["POST"])
def duplicate(page_id):
    page = get_page(page_id)
    parent = page if page.is_home else page.parent
    slug = unique_slug(slugify(page.slug or page.title, "page") + "-copy", parent.id if parent else None)
    with db.session.no_autoflush:
        copy = Page(title=f"{page.title} (copy)", slug=slug, parent=parent, position=page.position + 1,
                    show_in_nav=False, nav_label=page.nav_label, layout_id=page.layout_id, mode=page.mode,
                    blocks=clean_blocks(_fresh_ids(page.blocks)), source=page.source, css=page.css,
                    meta=dict(page.meta or {}), updated_by_id=current_user.id)
        copy.path = copy.compute_path()
        clash = path_conflict(copy)
    if clash is not None:
        db.session.rollback()
        flash(f"Could not duplicate: the address {copy.path} is already in use.", "error")
        return redirect(url_for("pages.edit", page_id=page_id))
    db.session.add(copy)
    db.session.commit()
    flash("Page duplicated as a draft.", "success")
    return redirect(url_for("pages.edit", page_id=copy.id))


def _fresh_ids(blocks):
    result = []
    for block in blocks or []:
        item = dict(block, id="b_" + secrets.token_hex(4))
        if "children" in block:
            item["children"] = _fresh_ids(block["children"])
        result.append(item)
    return result


def _delete(page):
    """Delete one page; its children move up to the deleted page's parent."""
    if page.is_home and page.children:
        return "Move or delete the pages under the home page first."
    parent = page.parent
    for child in list(page.children):
        child.parent = parent
    revisions.forget("page", page.id)
    db.session.delete(page)
    db.session.flush()
    for child in (parent.children if parent else Page.query.filter_by(parent_id=None).all()):
        child.refresh_paths()
    return None


@bp.route("/<int:page_id>/delete", methods=["POST"])
def delete(page_id):
    page = get_page(page_id)
    title = page.title
    problem = _delete(page)
    if not problem:
        try:
            db.session.commit()
        except IntegrityError:
            problem = ("Deleting this page would give one of its child pages an address that is already in use. "
                       "Move or rename the child pages first.")
    if problem:
        db.session.rollback()
        flash(problem, "error")
    else:
        flash(f"“{title}” deleted.", "success")
    return redirect(url_for("pages.index"))


@bp.route("/bulk", methods=["POST"])
def bulk():
    action = request.form.get("action")
    ids = request.form.getlist("ids", type=int)
    pages = Page.query.filter(Page.id.in_(ids)).all() if ids else []
    done = 0
    for page in sorted(pages, key=lambda p: -p.depth):
        if action == "publish":
            page.publish()
            revisions.record("page", page, label="Published")
        elif action == "unpublish":
            page.unpublish()
        elif action == "delete":
            if _delete(page):
                continue
        else:
            abort(400)
        done += 1
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Nothing was changed: deleting those pages would leave two pages with the same address.", "error")
        return redirect(url_for("pages.index"))
    verb = {"publish": "published", "unpublish": "unpublished", "delete": "deleted"}[action]
    export = export_after_publish(current_user.id) if done and action in ("publish", "unpublish") else None
    flash(f"{done} page{'s' if done != 1 else ''} {verb}." + _export_note(export), _export_level(export))
    return redirect(url_for("pages.index"))


@bp.route("/reorder", methods=["POST"])
def reorder():
    """Body: {id, parent_id, order: [sibling ids in new order]}."""
    data = request.get_json(silent=True) or {}
    page = get_page(data.get("id") or 0)
    parent = db.session.get(Page, data.get("parent_id") or 0)
    if page.is_home:
        return error("The home page stays at the top level.")
    if parent is not None and (parent.id == page.id or parent.id in {d.id for d in page.descendants()}):
        return error("A page cannot be moved inside itself.")
    page.parent = parent
    order = [int(i) for i in data.get("order") or []]
    for position, sibling in enumerate(db.session.get(Page, i) for i in order):
        if sibling is not None:
            sibling.position = position
    with db.session.no_autoflush:
        page.refresh_paths()
        clash = path_conflict(page) or next(
            (c for c in map(path_conflict, page.descendants()) if c), None)
    if clash is not None:
        db.session.rollback()
        return error(f"Cannot move here: the address {clash.path} is already used by “{clash.title}”.")
    db.session.commit()
    return jsonify(ok=True, path=page.path)


@bp.route("/<int:page_id>/history.json")
def history(page_id):
    page = get_page(page_id)
    return jsonify(revisions=[{
        "id": r.id, "label": r.label, "user": r.user.username if r.user else "system",
        "at": r.created_at.isoformat() + "Z", "title": r.snapshot.get("title", ""),
    } for r in revisions.history("page", page.id)])


@bp.route("/<int:page_id>/restore/<int:revision_id>", methods=["POST"])
def restore(page_id, revision_id):
    page = get_page(page_id)
    revision = next((r for r in revisions.history("page", page.id) if r.id == revision_id), None) or abort(404)
    page.restore(revision.snapshot)
    page.updated_by_id = current_user.id
    revisions.record("page", page, label=f"Restored from {revision.created_at:%d %b %H:%M}")
    db.session.commit()
    return jsonify(ok=True)
