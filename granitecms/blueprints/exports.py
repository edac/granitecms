from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import ExportJob, Page, get_setting
from ..services.exporter import check_export_dir, export_root, start_export

bp = Blueprint("exports", __name__, url_prefix="/export")


@bp.route("/")
def index():
    jobs = ExportJob.query.order_by(ExportJob.id.desc()).limit(25).all()
    pages = Page.query.all()
    summary = {
        "published": sum(1 for p in pages if p.is_published),
        "changed": [p for p in pages if p.status == "changed"],
        "drafts": [p for p in pages if p.status == "draft"],
    }
    root = export_root()
    return render_template("admin/exports/index.html", jobs=jobs, summary=summary, root=str(root),
                           problem=check_export_dir(root), link_style=get_setting("link_style"),
                           base_url=get_setting("base_url"), live_id=request.args.get("job", type=int))


@bp.route("/run", methods=["POST"])
def run():
    job = start_export(current_user.id)
    return redirect(url_for("exports.index", job=job.id))


@bp.route("/<int:job_id>/status")
def status(job_id):
    job = db.session.get(ExportJob, job_id) or abort(404)
    return render_template("admin/exports/_job.html", job=job, live=True)


@bp.route("/<int:job_id>/status.json")
def status_json(job_id):
    job = db.session.get(ExportJob, job_id) or abort(404)
    errors = [line[6:] for line in job.log.splitlines() if line.startswith("ERROR ")]
    return jsonify(status=job.status, finished=job.is_finished, folder=job.output_dir, files=job.file_count,
                   warnings=job.warning_count, error=errors[0] if errors else "")
