from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for

from ..extensions import db
from ..models import Component, Page
from ..services import revisions
from ..services.blocks import FIELD_TYPES, component_block, walk
from ..services.renderer import SiteRenderer, rewrite_urls
from ..utils import identifier, slugify

bp = Blueprint("components", __name__, url_prefix="/components")

STARTER = """<div class="my-component">
  <h3>{{ title }}</h3>
  <p>{{ text }}</p>
</div>
"""
VALID_TYPES = {t for t, _ in FIELD_TYPES}


def get_component(component_id):
    return db.session.get(Component, component_id) or abort(404)


def clean_fields(fields):
    cleaned, seen = [], set()
    for field in fields if isinstance(fields, list) else []:
        label = str(field.get("label") or "").strip()
        key = identifier(field.get("key") or label, "field")
        if key in seen or key in ("props", "children", "attrs", "block", "page", "site", "row"):
            continue
        seen.add(key)
        kind = field.get("type") if field.get("type") in VALID_TYPES else "text"
        item = {"key": key, "label": label or key.replace("_", " ").title(), "type": kind,
                "default": field.get("default", False if kind == "boolean" else "")}
        if kind == "select":
            options = field.get("options") or []
            if isinstance(options, str):
                options = [o.strip() for o in options.split(",") if o.strip()]
            item["options"] = [o if isinstance(o, dict) else {"value": str(o), "label": str(o)} for o in options]
        if kind == "code":
            item["mode"] = "jinja2"
        cleaned.append(item)
    return cleaned


def usage(component):
    """Pages whose working copy uses this component."""
    return [page for page in Page.query.all()
            if any(b.get("type") == component.block_type for b in walk(page.blocks))]


@bp.route("/")
def index():
    components = Component.query.order_by(Component.name).all()
    return render_template("admin/components/index.html", components=components,
                           counts={c.id: len(usage(c)) for c in components})


@bp.route("/new", methods=["POST"])
def create():
    name = request.form.get("name", "").strip() or "New component"
    base = slugify(name, "component")
    slug, n = base, 2
    while Component.query.filter_by(slug=slug).first():
        slug, n = f"{base}-{n}", n + 1
    component = Component(name=name[:120], slug=slug, template=STARTER, fields=[
        {"key": "title", "label": "Title", "type": "text", "default": "Title"},
        {"key": "text", "label": "Text", "type": "textarea", "default": "Some text."}])
    db.session.add(component)
    db.session.commit()
    return redirect(url_for("components.edit", component_id=component.id))


@bp.route("/<int:component_id>")
def edit(component_id):
    component = get_component(component_id)
    return render_template("admin/components/edit.html", component=component, field_types=FIELD_TYPES,
                           used_on=usage(component), history=revisions.history("component", component.id))


@bp.route("/<int:component_id>", methods=["POST"])
def save(component_id):
    component = get_component(component_id)
    data = request.get_json(silent=True) or {}
    component.name = str(data.get("name") or component.name).strip()[:120] or component.name
    component.description = str(data.get("description") or "")[:500]
    component.fields = clean_fields(data.get("fields"))
    component.template = str(data.get("template") or "")
    component.is_container = bool(data.get("is_container"))
    db.session.flush()
    revisions.record("component", component)
    db.session.commit()
    return jsonify(ok=True, fields=component.fields)


@bp.route("/preview", methods=["POST"])
def preview():
    """Render unsaved component source with its default field values."""
    data = request.get_json(silent=True) or {}
    draft = Component(name="Preview", slug="preview", template=str(data.get("template") or ""),
                      fields=clean_fields(data.get("fields")), is_container=bool(data.get("is_container")))
    renderer = SiteRenderer(preview=True)
    block_type = component_block(draft)
    renderer.block_types[block_type.type] = block_type
    home = next((p for p in renderer.pages if not p.is_collection), None)
    ctx = renderer.context(home) if home else {"site": renderer.site, "preview": True}
    block = {"id": "preview", "type": block_type.type, "props": {}, "children": [
        {"id": "child", "type": "richtext", "props": {"html": "<p>Child blocks appear here.</p>"}}]}
    body = renderer.render_block(block, ctx)
    html = ('<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" '
            f'href="/assets/theme.css"></head><body><div class="g-container" style="padding-block:2rem">{body}'
            "</div></body></html>")
    return jsonify(html=rewrite_urls(html, renderer.preview_url),
                   errors=[{"where": w, "message": m} for w, m in renderer.errors])


@bp.route("/<int:component_id>/delete", methods=["POST"])
def delete(component_id):
    component = get_component(component_id)
    revisions.forget("component", component.id)
    db.session.delete(component)
    db.session.commit()
    flash(f"Component “{component.name}” deleted.", "success")
    return redirect(url_for("components.index"))


@bp.route("/<int:component_id>/restore/<int:revision_id>", methods=["POST"])
def restore(component_id, revision_id):
    component = get_component(component_id)
    revision = next((r for r in revisions.history("component", component.id) if r.id == revision_id),
                    None) or abort(404)
    component.restore(revision.snapshot)
    db.session.flush()
    revisions.record("component", component, label=f"Restored from {revision.created_at:%d %b %H:%M}")
    db.session.commit()
    return jsonify(ok=True)
