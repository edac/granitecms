import mimetypes
import os
import secrets

from flask import Blueprint, abort, current_app, jsonify, render_template, request
from flask_login import current_user
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import Media
from ..services.svg import UnsafeSvg, sanitize_svg
from .preview import media_file

bp = Blueprint("media", __name__)

ALLOWED = {
    "png", "jpg", "jpeg", "gif", "webp", "avif", "svg", "ico",
    "pdf", "txt", "csv", "json", "xml", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "zip",
    "mp4", "webm", "mov", "mp3", "wav", "ogg", "woff", "woff2", "ttf", "otf",
}


def error(message, code=400):
    return jsonify(error=message), code


@bp.route("/media/<path:filename>")
def file(filename):
    return media_file(filename)


@bp.route("/media-library/")
def index():
    return render_template("admin/media/index.html", count=Media.query.count())


@bp.route("/media-library/list.json")
def list_json():
    query = Media.query
    term = request.args.get("q", "").strip()
    if term:
        query = query.filter(Media.original_name.ilike(f"%{term}%") | Media.alt.ilike(f"%{term}%"))
    kind = "image" if request.args.get("images") else request.args.get("kind", "")
    if kind in ("image", "video", "audio"):
        query = query.filter(Media.mime.like(kind + "/%"))
    return jsonify(items=[m.to_dict() for m in query.order_by(Media.id.desc()).limit(500)])


@bp.route("/media-library/upload", methods=["POST"])
def upload():
    saved, rejected, cleaned_names = [], [], []
    for upload in request.files.getlist("files"):
        original = upload.filename or ""
        name = secure_filename(original)
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if not name or extension not in ALLOWED:
            rejected.append(original or "(unnamed)")
            continue
        stem = name.rsplit(".", 1)[0][:80] or "file"
        filename = f"{stem}.{extension}".lower()
        directory = current_app.config["MEDIA_DIR"]
        while os.path.exists(os.path.join(directory, filename)) or Media.query.filter_by(filename=filename).first():
            filename = f"{stem}-{secrets.token_hex(3)}.{extension}".lower()
        path = os.path.join(directory, filename)
        if extension == "svg":
            try:
                cleaned, changed = sanitize_svg(upload.read())
            except UnsafeSvg as exc:
                rejected.append(f"{original} ({exc})")
                continue
            with open(path, "wb") as handle:
                handle.write(cleaned)
            if changed:
                cleaned_names.append(original)
        else:
            upload.save(path)
        item = Media(filename=filename, original_name=original[:255],
                     mime=mimetypes.guess_type(filename)[0] or "application/octet-stream",
                     size=os.path.getsize(path), uploaded_by_id=current_user.id)
        db.session.add(item)
        saved.append(item)
    db.session.commit()
    if not saved and rejected:
        return error("That file cannot be uploaded: " + ", ".join(rejected))
    return jsonify(items=[m.to_dict() for m in saved], rejected=rejected, cleaned=cleaned_names)


@bp.route("/media-library/<int:media_id>", methods=["PATCH"])
def update(media_id):
    item = db.session.get(Media, media_id) or abort(404)
    item.alt = str((request.get_json(silent=True) or {}).get("alt") or "")[:500]
    db.session.commit()
    return jsonify(item=item.to_dict())


@bp.route("/media-library/<int:media_id>", methods=["DELETE"])
def delete(media_id):
    item = db.session.get(Media, media_id) or abort(404)
    path = os.path.join(current_app.config["MEDIA_DIR"], item.filename)
    db.session.delete(item)
    db.session.commit()
    if os.path.isfile(path):
        os.remove(path)
    return jsonify(ok=True)
