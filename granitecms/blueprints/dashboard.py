from flask import Blueprint, jsonify, render_template, request, url_for

from ..models import Component, DataTable, ExportJob, Media, Page, Theme

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    pages = Page.query.all()
    stats = {
        "pages": len(pages),
        "published": sum(1 for p in pages if p.status == "published"),
        "changed": sum(1 for p in pages if p.status == "changed"),
        "drafts": sum(1 for p in pages if p.status == "draft"),
        "tables": DataTable.query.count(),
        "media": Media.query.count(),
        "components": Component.query.count(),
    }
    recent = sorted(pages, key=lambda p: p.updated_at, reverse=True)[:8]
    pending = [p for p in pages if p.status != "published"][:8]
    return render_template(
        "admin/dashboard.html", stats=stats, recent=recent, pending=pending,
        theme=Theme.active(), last_export=ExportJob.query.order_by(ExportJob.id.desc()).first(),
        tables=DataTable.query.order_by(DataTable.updated_at.desc()).limit(5).all())


@bp.route("/search.json")
def search():
    """Feeds the command palette."""
    query = request.args.get("q", "").strip().lower()
    results = []
    if query:
        like = f"%{query}%"
        for page in Page.query.filter(Page.title.ilike(like) | Page.path.ilike(like)).limit(8):
            results.append({"group": "Pages", "title": page.title, "hint": page.path, "icon": "file",
                            "url": url_for("pages.edit", page_id=page.id)})
        for table in DataTable.query.filter(DataTable.name.ilike(like)).limit(5):
            results.append({"group": "Data", "title": table.name, "hint": f"{len(table.rows)} rows",
                            "icon": "table", "url": url_for("tables.view", table_id=table.id)})
        for theme in Theme.query.filter(Theme.name.ilike(like)).limit(5):
            results.append({"group": "Themes", "title": theme.name, "hint": "Theme", "icon": "palette",
                            "url": url_for("themes.edit", theme_id=theme.id)})
        for component in Component.query.filter(Component.name.ilike(like)).limit(5):
            results.append({"group": "Components", "title": component.name, "hint": "Component",
                            "icon": "component", "url": url_for("components.edit", component_id=component.id)})
        for item in Media.query.filter(Media.original_name.ilike(like)).limit(5):
            results.append({"group": "Media", "title": item.original_name, "hint": item.mime, "icon": "image",
                            "url": url_for("media.index", q=item.original_name)})
    return jsonify(results=results)
