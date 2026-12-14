"""Live preview: mirrors the exported site tree under /preview/t/<pass>/.

Preview pages hold whatever HTML and JavaScript editors wrote, so they are served
sandboxed: the browser gives them an origin of their own, away from the admin.
"""
import json
import re

from flask import Blueprint, Response, abort, current_app, g, jsonify, redirect, request, send_from_directory

from ..models import Theme
from ..extensions import db
from ..services.preview_access import SANDBOX, preview_base, user_for_pass
from ..services.renderer import SiteRenderer, rewrite_urls
from .pages import clean_blocks

bp = Blueprint("preview", __name__, url_prefix="/preview")

NOT_FOUND = """<!doctype html><meta charset="utf-8"><title>Not found</title>
<body style="font:16px system-ui;padding:3rem;color:#444"><h1 style="font-size:1.4rem">No page at this address</h1>
<p>Nothing is published or drafted at <code>{path}</code>.</p></body>"""


def make_renderer():
    theme = db.session.get(Theme, request.args.get("theme", type=int) or 0)
    return SiteRenderer(preview=True, theme=theme)


EXPIRED = """<!doctype html><meta charset="utf-8"><title>Preview expired</title>
<body style="font:16px system-ui;padding:3rem;color:#444"><h1 style="font-size:1.4rem">This preview link has expired</h1>
<p>Reload the CMS page you opened it from, or open the preview again from the CMS.</p></body>"""


def html_response(html):
    response = Response(html, mimetype="text/html")
    response.headers["Cache-Control"] = "no-store"
    return response


def isolate(response):
    """Headers for everything served inside the preview tree."""
    headers = response.headers
    if response.mimetype == "text/html":
        headers["Content-Security-Policy"] = f"sandbox {SANDBOX}; frame-ancestors 'self'"
    # The sandboxed page counts as another site, so its fonts and data files need this to load.
    headers["Access-Control-Allow-Origin"] = "*"
    headers["Referrer-Policy"] = "no-referrer"  # the address holds the pass
    headers["Cache-Control"] = "no-store"
    return response


@bp.route("/site/", defaults={"path": ""})
@bp.route("/site/<path:path>")
def site(path):
    """Old address, and the one typed by hand: sends a signed-in user to their isolated preview."""
    query = request.query_string.decode()
    return redirect(preview_base() + "/" + path + ("?" + query if query else ""))


@bp.route("/t/<token>/", defaults={"path": ""})
@bp.route("/t/<token>/<path:path>")
def tree(token, path):
    """Reached without the sign-in cookie; the pass in the address is the permission."""
    if user_for_pass(token) is None:
        return isolate(html_response(EXPIRED)), 403
    g.preview_pass = token
    result = _tree(path)
    response, status = result if isinstance(result, tuple) else (result, None)
    isolate(response)
    return (response, status) if status else response


def _tree(path):
    renderer = make_renderer()
    target = "/" + path
    if target == "/assets/theme.css":
        css = rewrite_urls(renderer.theme_css(), renderer.preview_url)
        response = Response(css, mimetype="text/css")
        response.headers["Cache-Control"] = "no-store"
        return response
    if target.startswith("/media/"):
        return media_file(target[len("/media/"):])
    match = re.fullmatch(r"/data/([a-z0-9-]+)\.json", target)
    if match:
        rows = renderer.table_rows(match.group(1))
        if rows is None:
            abort(404)
        return Response(json.dumps([{k: v for k, v in r.items() if k != "_slug"} for r in rows],
                                   indent=2, default=str), mimetype="application/json")
    found = renderer.resolve(target)
    if found is None:
        return html_response(NOT_FOUND.format(path=target)), 404
    view, row = found
    return html_response(renderer.render_preview(view, row, target if target.endswith("/") else target + "/"))


def media_file(filename):
    response = send_from_directory(current_app.config["MEDIA_DIR"], filename)
    # Uploaded files are never allowed to run script in the admin's origin.
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _row_for(renderer, view, row_id):
    if not view.is_collection:
        return None
    table = renderer.table(view.table_id)
    rows = renderer.table_rows(table.slug) if table else []
    return next((r for r in rows if r["_id"] == row_id), rows[0] if rows else None)


@bp.route("/render", methods=["POST"])
def render():
    """Render a page with unsaved editor state. Body: {page_id, page: {...}, row_id}."""
    data = request.get_json(silent=True) or {}
    page_id = data.get("page_id")
    draft = data.get("page") or {}
    renderer = make_renderer()
    overrides = {}
    for field in ("title", "mode", "source", "css", "layout_id"):
        if field in draft:
            overrides[field] = draft[field]
    if "blocks" in draft:
        overrides["blocks"] = clean_blocks(draft["blocks"])
    if isinstance(draft.get("meta"), dict):
        overrides["meta"] = draft["meta"]
    renderer.override(page_id, **overrides)
    view = renderer.page(page_id)
    if view is None:
        abort(404)
    if isinstance(draft.get("meta"), dict):
        view.seo_title = draft["meta"].get("title") or view.title
        view.description = draft["meta"].get("description") or ""
    row = _row_for(renderer, view, data.get("row_id"))
    if view.is_collection and row is None:
        html = ("<!doctype html><body style='font:15px system-ui;padding:3rem;color:#555'>"
                "<p>This collection page has no rows to preview yet. Add a row to its data table.</p>")
        return jsonify(html=html, errors=[])
    html = renderer.render_preview(view, row)
    return jsonify(html=html, errors=[{"where": w, "message": m} for w, m in renderer.errors])


@bp.route("/block", methods=["POST"])
def block():
    """Render one block to plain HTML (used by “Convert to HTML”)."""
    data = request.get_json(silent=True) or {}
    renderer = make_renderer()
    view = renderer.page(data.get("page_id"))
    if view is None:
        abort(404)
    blocks = clean_blocks([data.get("block") or {}])
    ctx = renderer.context(view, _row_for(renderer, view, data.get("row_id")))
    html = str(renderer.render_blocks(blocks, ctx))
    html = re.sub(r'\s+data-block="[^"]*"', "", html)
    return jsonify(html=html)
