import json
import os
import re
import secrets

from flask import (Blueprint, Response, abort, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)

from ..extensions import db
from ..models import COLUMN_TYPES, DataRow, DataTable, Page
from ..services import tables_io
from ..utils import slugify

bp = Blueprint("tables", __name__, url_prefix="/data")

_TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,60}$")


def error(message, code=400):
    return jsonify(error=message), code


def get_table(table_id):
    return db.session.get(DataTable, table_id) or abort(404)


def unique_slug(name, ignore_id=None):
    base = slugify(name, "table")
    slug, n = base, 2
    while True:
        query = DataTable.query.filter_by(slug=slug)
        if ignore_id:
            query = query.filter(DataTable.id != ignore_id)
        if query.first() is None:
            return slug
        slug, n = f"{base}-{n}", n + 1


def row_json(row):
    return {"id": row.id, "data": row.data or {}}


@bp.route("/")
def index():
    tables = DataTable.query.order_by(DataTable.name).all()
    bound = {}
    for page in Page.query.filter(Page.table_id.isnot(None)).all():
        bound.setdefault(page.table_id, []).append(page)
    return render_template("admin/tables/index.html", tables=tables, bound=bound)


@bp.route("/new", methods=["POST"])
def create():
    name = request.form.get("name", "").strip() or "New table"
    table = DataTable(name=name[:120], slug=unique_slug(name), columns=[
        {"key": "name", "label": "Name", "type": "text", "required": False, "options": []}])
    db.session.add(table)
    db.session.commit()
    return redirect(url_for("tables.view", table_id=table.id))


@bp.route("/<int:table_id>")
def view(table_id):
    table = get_table(table_id)
    state = {
        "table": {"id": table.id, "name": table.name, "slug": table.slug, "description": table.description},
        "columns": table.columns, "rows": [row_json(r) for r in table.rows],
        "column_types": [{"value": v, "label": l} for v, l in COLUMN_TYPES],
        "urls": {
            "rows": url_for("tables.row_create", table_id=table.id),
            "row": url_for("tables.row_update", table_id=table.id, row_id=0),
            "delete_rows": url_for("tables.rows_delete", table_id=table.id),
            "reorder": url_for("tables.rows_reorder", table_id=table.id),
            "schema": url_for("tables.schema", table_id=table.id),
        },
    }
    pages = Page.query.filter_by(table_id=table.id).all()
    return render_template("admin/tables/view.html", table=table, state=state, pages=pages)


@bp.route("/<int:table_id>/schema", methods=["POST"])
def schema(table_id):
    """Replace the column schema and table details; row data follows the new schema."""
    table = get_table(table_id)
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or table.name).strip()[:120]
    if not name:
        return error("Give the table a name.")
    columns = tables_io.normalise_columns(data.get("columns"))
    if not columns:
        return error("A table needs at least one column.")
    new_slug = slugify(data.get("slug") or table.slug, "table")
    if new_slug != table.slug and DataTable.query.filter_by(slug=new_slug).first():
        return error(f"Another table already uses the key “{new_slug}”.")
    table.name, table.slug = name, new_slug
    table.description = str(data.get("description") or "")[:500]
    cleared = 0
    old_types = {c["key"]: c["type"] for c in table.columns}
    retyped = [c for c in columns if c["key"] in old_types and old_types[c["key"]] != c["type"]]
    keys = {c["key"] for c in columns}
    for row in table.rows:
        current = {k: v for k, v in (row.data or {}).items() if k in keys}
        for column in retyped:
            try:
                current[column["key"]] = tables_io.coerce(dict(column, required=False), current.get(column["key"]))
            except ValueError:
                current[column["key"]] = None
                cleared += 1
        row.data = current
    table.columns = columns
    for page in Page.query.filter_by(table_id=table.id).all():
        if page.slug_column not in keys:
            page.slug_column = columns[0]["key"]
    db.session.commit()
    return jsonify(ok=True, columns=columns, cleared=cleared, rows=[row_json(r) for r in table.rows],
                   table={"id": table.id, "name": table.name, "slug": table.slug,
                          "description": table.description})


@bp.route("/<int:table_id>/rows", methods=["POST"])
def row_create(table_id):
    table = get_table(table_id)
    data = (request.get_json(silent=True) or {}).get("data") or {}
    # New rows start blank; required columns are enforced when a cell is edited.
    clean, _ = tables_io.clean_row([dict(c, required=False) for c in table.columns], data)
    position = (db.session.query(db.func.max(DataRow.position)).filter_by(table_id=table.id).scalar() or 0) + 1
    row = DataRow(table_id=table.id, position=position, data=clean)
    db.session.add(row)
    db.session.commit()
    return jsonify(row=row_json(row))


@bp.route("/<int:table_id>/rows/<int:row_id>", methods=["PATCH"])
def row_update(table_id, row_id):
    table = get_table(table_id)
    row = db.session.get(DataRow, row_id)
    if row is None or row.table_id != table.id:
        abort(404)
    changes = (request.get_json(silent=True) or {}).get("data") or {}
    columns = {c["key"]: c for c in table.columns}
    updated = dict(row.data or {})
    for key, value in changes.items():
        if key not in columns:
            continue
        try:
            updated[key] = tables_io.coerce(columns[key], value)
        except ValueError as exc:
            return error(str(exc))
    row.data = updated
    db.session.commit()
    return jsonify(row=row_json(row))


@bp.route("/<int:table_id>/rows/delete", methods=["POST"])
def rows_delete(table_id):
    table = get_table(table_id)
    ids = [int(i) for i in (request.get_json(silent=True) or {}).get("ids") or []]
    deleted = 0
    if ids:
        deleted = DataRow.query.filter(DataRow.table_id == table.id, DataRow.id.in_(ids)).delete(
            synchronize_session=False)
    db.session.commit()
    return jsonify(ok=True, deleted=deleted)


@bp.route("/<int:table_id>/rows/reorder", methods=["POST"])
def rows_reorder(table_id):
    table = get_table(table_id)
    ids = [int(i) for i in (request.get_json(silent=True) or {}).get("ids") or []]
    rows = {r.id: r for r in table.rows}
    for position, row_id in enumerate(ids):
        if row_id in rows:
            rows[row_id].position = position
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/<int:table_id>/delete", methods=["POST"])
def delete(table_id):
    table = get_table(table_id)
    for page in Page.query.filter_by(table_id=table.id).all():
        page.table_id, page.slug_column = None, ""
        page.refresh_paths()
    db.session.delete(table)
    db.session.commit()
    flash(f"Table “{table.name}” deleted.", "success")
    return redirect(url_for("tables.index"))


@bp.route("/<int:table_id>/export.<fmt>")
def export(table_id, fmt):
    table = get_table(table_id)
    if fmt == "csv":
        body, mime = tables_io.export_csv(table), "text/csv"
    elif fmt == "json":
        body, mime = tables_io.export_json(table), "application/json"
    else:
        abort(404)
    return Response(body, mimetype=mime, headers={
        "Content-Disposition": f'attachment; filename="{table.slug}.{fmt}"'})


# ---- import -----------------------------------------------------------------
def _tmp_path(token):
    if not _TOKEN.match(token or ""):
        abort(400)
    return os.path.join(current_app.config["TMP_DIR"], f"import-{token}.json")


@bp.route("/import", methods=["POST"])
def import_upload():
    """Step 1: parse the upload and show a mapping/preview screen."""
    upload = request.files.get("file")
    table = db.session.get(DataTable, request.form.get("table_id", type=int) or 0)
    back = url_for("tables.view", table_id=table.id) if table else url_for("tables.index")
    if upload is None or not upload.filename:
        flash("Choose a CSV or JSON file to import.", "error")
        return redirect(back)
    try:
        headers, records = tables_io.parse_upload(upload.filename, upload.read())
    except tables_io.ImportError_ as exc:
        flash(str(exc), "error")
        return redirect(back)
    if not headers:
        flash("No columns were found in that file.", "error")
        return redirect(back)
    token = secrets.token_urlsafe(24)
    with open(_tmp_path(token), "w", encoding="utf-8") as handle:
        json.dump({"filename": upload.filename, "headers": headers, "records": records}, handle)
    inferred = tables_io.infer_columns(headers, records)
    existing = {c["key"]: c for c in table.columns} if table else {}
    by_label = {c["label"].lower(): c["key"] for c in table.columns} if table else {}
    mapping = []
    for header, column in zip(headers, inferred):
        target = column["key"] if column["key"] in existing else by_label.get(header.strip().lower())
        mapping.append({"header": header, "inferred": column,
                        "target": target or "__new__", "sample": [r.get(header) for r in records[:3]]})
    default_name = os.path.splitext(os.path.basename(upload.filename))[0].replace("_", " ").replace("-", " ").title()
    return render_template("admin/tables/import.html", table=table, token=token, mapping=mapping,
                           count=len(records), filename=upload.filename, default_name=default_name,
                           column_types=COLUMN_TYPES, back=back)


@bp.route("/import/apply", methods=["POST"])
def import_apply():
    """Step 2: apply the chosen mapping."""
    path = _tmp_path(request.form.get("token"))
    if not os.path.isfile(path):
        flash("That import expired. Upload the file again.", "error")
        return redirect(url_for("tables.index"))
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    headers, records = payload["headers"], payload["records"]
    table = db.session.get(DataTable, request.form.get("table_id", type=int) or 0)
    if table is None:
        name = request.form.get("name", "").strip() or "Imported table"
        table = DataTable(name=name[:120], slug=unique_slug(name), columns=[])
        db.session.add(table)
    columns = [dict(c) for c in table.columns]
    keys = {c["key"] for c in columns}
    plan = {}  # header -> column key
    new_columns = []
    for index, header in enumerate(headers):
        target = request.form.get(f"target_{index}", "__skip__")
        if target == "__skip__":
            continue
        if target == "__new__":
            new_columns.append((header, {"label": request.form.get(f"label_{index}") or header,
                                         "key": request.form.get(f"label_{index}") or header,
                                         "type": request.form.get(f"type_{index}") or "text"}))
        elif target in keys:
            plan[header] = target
    if new_columns:
        merged = tables_io.normalise_columns(columns + [c for _, c in new_columns])
        for (header, _), column in zip(new_columns, merged[len(columns):]):
            plan[header] = column["key"]
        columns = merged
    if not plan:
        flash("Every column was skipped, so nothing was imported.", "error")
        return redirect(url_for("tables.view", table_id=table.id) if table.id else url_for("tables.index"))
    table.columns = columns
    by_key = {c["key"]: c for c in columns}
    if request.form.get("mode") == "replace":
        table.rows.clear()
        db.session.flush()
    position = max((r.position for r in table.rows), default=-1) + 1
    problems = 0
    for record in records:
        data = {}
        for header, key in plan.items():
            try:
                data[key] = tables_io.coerce(dict(by_key[key], required=False), record.get(header))
            except ValueError:
                data[key] = None
                problems += 1
        table.rows.append(DataRow(position=position, data=data))
        position += 1
    db.session.commit()
    os.remove(path)
    message = f"Imported {len(records)} row{'s' if len(records) != 1 else ''} into “{table.name}”."
    if problems:
        message += f" {problems} value{'s' if problems != 1 else ''} did not fit the column type and were left blank."
    flash(message, "warning" if problems else "success")
    return redirect(url_for("tables.view", table_id=table.id))
